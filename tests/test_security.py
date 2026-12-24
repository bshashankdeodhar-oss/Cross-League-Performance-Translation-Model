from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from api.main import app
from api.auth import SECRET_KEY, ALGORITHM, create_access_token, hash_password
from db.session import Base, get_db
from db.models import Club, User, League, Player, TransferPrediction


@pytest.fixture()
def security_client():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    a, b = Club(name='A'), Club(name='B'); session.add_all([a,b]); session.flush()
    for name, club, role in [('alice',a,'viewer'), ('bob',b,'viewer'), ('boss',a,'admin')]:
        session.add(User(username=name, club_id=club.club_id, role=role, hashed_password=hash_password('private-pass-123')))
    league = League(league_name='Premier League'); session.add(league); session.flush()
    player = Player(player_name='Test', league_id=league.league_id); session.add(player); session.flush()
    for club in [a,b]:
        session.add(TransferPrediction(club_id=club.club_id, player_id=player.player_id,
                    source_league_id=league.league_id, target_league_id=league.league_id, projected_goals_p90=float(club.club_id)))
    session.commit()
    def override(): yield session
    app.dependency_overrides[get_db] = override
    with TestClient(app) as client: yield client, session
    app.dependency_overrides.clear(); session.close(); engine.dispose()


def headers(name='alice', role='viewer'):
    return {'Authorization': 'Bearer ' + create_access_token(name, role)}


@pytest.mark.parametrize('endpoint', ['/leagues', '/players', '/teams', '/predictions/history', '/system/info', '/benchmarks', '/transfers/test-set'])
def test_private_endpoints_reject_missing_and_malformed_tokens(security_client, endpoint):
    client, _ = security_client
    assert client.get(endpoint).status_code == 401
    assert client.get(endpoint, headers={'Authorization': 'Bearer garbage'}).status_code == 401


def test_expired_deleted_and_missing_claim_sessions(security_client):
    client, _ = security_client
    for claims in [{'sub':'alice', 'exp': datetime.now(timezone.utc)-timedelta(seconds=1)}, {'sub':'alice'},
                   {'exp': datetime.now(timezone.utc)+timedelta(hours=1)}]:
        token = jwt.encode(claims, SECRET_KEY, algorithm=ALGORITHM)
        assert client.get('/leagues', headers={'Authorization':f'Bearer {token}'}).status_code == 401
    assert client.get('/leagues', headers=headers('deleted')).status_code == 401


def test_history_and_telemetry_are_club_scoped(security_client):
    client, _ = security_client
    a = client.get('/predictions/history', headers=headers()).json()
    b = client.get('/predictions/history', headers=headers('bob')).json()
    assert len(a) == len(b) == 1
    assert a[0]['prediction_id'] != b[0]['prediction_id']
    assert client.get('/system/info', headers=headers()).json()['prediction_count'] == 1
    assert client.get('/predictions/history?limit=-1', headers=headers()).status_code == 422


def test_role_and_membership_are_rechecked(security_client):
    client, session = security_client
    assert client.post('/admin/retrain', headers=headers('alice','admin')).status_code == 403
    token = headers()
    account = session.query(User).filter_by(username='alice').one()
    account.club_id = None; session.commit()
    assert client.get('/predictions/history', headers=token).status_code == 401


def test_no_default_account_fallback(security_client):
    client, _ = security_client
    assert client.post('/auth/login', data={'username':'admin','password':'admin123'}).status_code == 401
    assert client.post('/auth/login', data={'username':'alice','password':'wrong'}).status_code == 401
    assert client.post('/auth/login', data={'username':'alice','password':'private-pass-123'}).status_code == 200


def test_retraining_disabled_by_default(security_client, monkeypatch):
    client, _ = security_client
    monkeypatch.delenv('ENABLE_ADMIN_RETRAIN', raising=False)
    with patch('subprocess.run') as run:
        assert client.post('/admin/retrain', headers=headers('boss','admin')).status_code == 403
        run.assert_not_called()

def test_prediction_audit_is_stamped_with_authenticated_club(security_client):
    client, session = security_client
    result = {'player':'Test', 'source_league':'Premier League', 'target_league':'Premier League',
              'source_lsc':1.0, 'target_lsc':1.0, 'projected_goals_p90':.2, 'projected_assists_p90':.1,
              'projected_xg_p90':.2, 'projected_xag_p90':.1, 'ci_low_goals':.1, 'ci_high_goals':.3,
              'minutes_expectation':1200, 'adaptation_score_pct':50, 'risk_score_pct':20, 'top_5_factors':[]}
    with patch('api.main.predict_player', return_value=result):
        response = client.post('/predict', headers=headers(), json={
            'player':'Test', 'source_league':'Premier League', 'target_league':'Premier League'})
    assert response.status_code == 200
    account = session.query(User).filter_by(username='alice').one()
    record = session.query(TransferPrediction).order_by(TransferPrediction.prediction_id.desc()).first()
    assert record.club_id == account.club_id and record.user_id == account.user_id
    assert len(client.get('/predictions/history', headers=headers('bob')).json()) == 1


def test_validation_cannot_assign_a_different_club(security_client):
    client, _ = security_client
    for body in [{'player':'   ', 'target_league':'Premier League'},
                 {'player':'Test', 'target_league':'Premier League', 'club_id':2}]:
        assert client.post('/predict', headers=headers(), json=body).status_code == 422


def test_audit_failure_is_not_reported_as_success(security_client):
    client, _ = security_client
    with patch('api.main.predict_player', return_value={'projected_goals_p90':.2}):
        response = client.post('/predict', headers=headers(), json={
            'player':'Not in reference database', 'source_league':'Premier League', 'target_league':'Premier League'})
    assert response.status_code == 503
