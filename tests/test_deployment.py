import os
from pathlib import Path
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse
from api.deployment import SecurityBoundary, create_app
from api.throttle import LoginThrottle
from src.runtime_config import secret, database_url, validate_production, production_origin


def test_secret_file_and_ambiguous_setting(tmp_path, monkeypatch):
    key = tmp_path / 'secret'; key.write_text('private-test-value\n')
    monkeypatch.delenv('DEPLOY_TEST_SECRET',raising=False)
    monkeypatch.setenv('DEPLOY_TEST_SECRET_FILE',str(key))
    assert secret('DEPLOY_TEST_SECRET') == 'private-test-value'
    monkeypatch.setenv('DEPLOY_TEST_SECRET','another')
    with pytest.raises(RuntimeError): secret('DEPLOY_TEST_SECRET')


def production_env(monkeypatch):
    monkeypatch.setenv('APP_ENV','production')
    monkeypatch.setenv('DATABASE_URL','postgresql://user:password@private-db/db')
    monkeypatch.delenv('DATABASE_URL_FILE',raising=False)
    monkeypatch.setenv('PUBLIC_ORIGIN','https://pilot.example.test')
    monkeypatch.setenv('PGSSLMODE','require')
    monkeypatch.setenv('ENABLE_DEMO_ACCOUNTS','false')
    monkeypatch.setenv('ENABLE_ADMIN_RETRAIN','false')


def test_production_requires_postgres_tls_and_no_demo(monkeypatch):
    production_env(monkeypatch)
    validate_production()
    monkeypatch.setenv('DATABASE_URL','postgres://user:password@private-db/db')
    assert database_url().startswith('postgresql://')
    monkeypatch.setenv('ENABLE_DEMO_ACCOUNTS','true')
    with pytest.raises(RuntimeError): validate_production()
    monkeypatch.setenv('ENABLE_DEMO_ACCOUNTS','false')
    monkeypatch.setenv('PGSSLMODE','disable')
    with pytest.raises(RuntimeError): validate_production()
    monkeypatch.setenv('PGSSLMODE','require')
    monkeypatch.setenv('DATABASE_URL','postgresql://user:password@private-db/db?sslmode=disable')
    with pytest.raises(RuntimeError): validate_production()
    monkeypatch.setenv('DATABASE_URL','sqlite:///local.db')
    with pytest.raises(RuntimeError): validate_production()


@pytest.mark.parametrize('origin',['http://pilot.example.test','https://user:pass@pilot.example.test','https://pilot.example.test/path','https://pilot.example.test?x=y'])
def test_invalid_public_origins_are_rejected(monkeypatch,origin):
    monkeypatch.setenv('PUBLIC_ORIGIN',origin)
    with pytest.raises(RuntimeError): production_origin()


def test_render_hostname_requires_no_custom_domain(monkeypatch):
    monkeypatch.delenv('PUBLIC_ORIGIN',raising=False)
    monkeypatch.setenv('RENDER_EXTERNAL_URL','https://transferworth-example.onrender.com')
    assert production_origin() == 'https://transferworth-example.onrender.com'


def test_throttle_is_bounded_and_recovers_after_window():
    now = [0]
    throttle = LoginThrottle(per_account=2,total=4,window=60,clock=lambda:now[0])
    throttle.check('account'); throttle.check('account')
    with pytest.raises(HTTPException) as error: throttle.check('account')
    assert error.value.status_code == 429
    throttle.check('other')
    with pytest.raises(HTTPException): throttle.check('rotated-name')
    now[0]=61
    throttle.check('account')
    assert len(throttle.accounts) == 1


def test_security_headers_host_guard_and_body_limit():
    app = FastAPI()
    @app.post('/echo')
    async def echo(): return {'status':'ok'}
    @app.get('/ready')
    async def ready(): return {'status':'ready'}
    app.add_middleware(SecurityBoundary,production=True,hostname='pilot.example.test',max_body=16)
    with TestClient(app,base_url='https://pilot.example.test') as client:
        response=client.post('/echo',content='small')
        assert response.status_code == 200
        assert response.headers['Strict-Transport-Security'] == 'max-age=86400'
        assert response.headers['Cache-Control'] == 'no-store'
        assert "script-src 'self'" in response.headers['Content-Security-Policy']
        assert client.post('/echo',content='x'*17).status_code == 413
        assert client.post('/echo',content=iter([b'x'*10,b'y'*10])).status_code == 413
        assert client.get('/echo',headers={'host':'evil.example'}).status_code == 400
        assert client.get('/ready',headers={'host':'internal-healthcheck'}).status_code == 200


def test_managed_spa_and_api_route_boundaries(tmp_path,monkeypatch):
    monkeypatch.setenv('APP_ENV','test')
    (tmp_path/'index.html').write_text('<div id="root">pilot</div>')
    with TestClient(create_app(tmp_path)) as client:
        assert client.get('/').status_code == 200
        assert client.get('/some-ui-route').status_code == 200
        assert client.get('/missing.js').status_code == 404
        assert client.get('/.env').status_code == 404
        missing=client.get('/api/not-a-real-api-route')
        assert missing.status_code == 404 and missing.headers['content-type'].startswith('application/json')
        assert client.get('/api/leagues').status_code == 401


def test_readiness_fails_without_database(monkeypatch):
    from api.deployment import readiness
    def broken(): raise RuntimeError('private-database-detail')
    monkeypatch.setattr('db.session.SessionLocal',broken)
    with pytest.raises(HTTPException) as error: readiness()
    assert error.value.status_code == 503
    assert 'private-database-detail' not in error.value.detail


def test_blueprint_has_private_database_and_safe_environment():
    import yaml
    config=yaml.safe_load((Path(__file__).resolve().parents[1]/'render.yaml').read_text())
    service=config['services'][0]
    values={item['key']:item for item in service['envVars']}
    assert service['healthCheckPath'] == '/ready'
    assert service['numInstances'] == 1 and service['autoDeployTrigger'] == 'off'
    assert values['ENABLE_DEMO_ACCOUNTS']['value'] == 'false'
    assert values['JWT_SECRET']['generateValue'] is True
    assert values['PGSSLMODE']['value'] == 'require'
    assert config['databases'][0]['ipAllowList'] == []
    assert service['plan'] == 'free' and config['databases'][0]['plan'] == 'free'
    assert 'preDeployCommand' not in service
    assert values['BOOTSTRAP_PASSWORD']['generateValue'] is True
    assert values['RUN_STARTUP_INIT']['value'] == 'true'


def test_smoke_tool_refuses_credential_redirects_before_following():
    from scripts.check_deployment import SameOriginRedirect
    from urllib.request import Request
    handler=SameOriginRedirect()
    original=Request('https://pilot.example.test/api/players', headers={'Authorization':'Bearer test-only'})
    for target in ['http://pilot.example.test/api/players','https://other.example/api/players']:
        with pytest.raises(RuntimeError):
            handler.redirect_request(original,None,302,'Found',{},target)
