"""Single-origin managed-host app: static UI, /api backend, and real readiness."""
import os
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse
from src.runtime_config import validate_production, production_origin

ROOT = Path(__file__).resolve().parents[1]


class SecurityBoundary:
    def __init__(self, app, production=False, hostname=None, max_body=65536):
        self.app, self.production, self.hostname, self.max_body = app, production, hostname, max_body

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        if self.production:
            # Public TLS is terminated by the managed host. Generate HTTPS redirects
            # without trusting arbitrary client-supplied X-Forwarded-* values.
            scope = {**scope, 'scheme':'https'}
        headers = dict(scope.get('headers', []))
        if self.production and scope['path'] != '/ready':
            host = headers.get(b'host', b'').decode('latin1').split(':')[0]
            if host != self.hostname:
                return await JSONResponse({'detail':'Unrecognized host'}, status_code=400)(scope, receive, send)
        if scope['method'] in ['POST','PUT','PATCH']:
            chunks, total = [], 0
            while True:
                message = await receive()
                if message['type'] == 'http.disconnect':
                    return
                body = message.get('body', b'')
                total += len(body)
                if total > self.max_body:
                    return await JSONResponse({'detail':'Request body too large'}, status_code=413)(scope, receive, send)
                chunks.append(body)
                if not message.get('more_body',False):
                    break
            original_receive, pending = receive, True
            async def replay():
                nonlocal pending
                if pending:
                    pending = False
                    return {'type':'http.request','body':b''.join(chunks),'more_body':False}
                return await original_receive()
            receive = replay
        async def secured(message):
            if message['type'] == 'http.response.start':
                values = list(message.get('headers',[]))
                values += [(b'x-content-type-options',b'nosniff'), (b'x-frame-options',b'DENY'),
                           (b'referrer-policy',b'no-referrer'),
                           (b'permissions-policy',b'camera=(), microphone=(), geolocation=()'),
                           (b'cache-control',b'no-store'),
                           (b'content-security-policy', b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data: https://a.espncdn.com; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")]
                if self.production:
                    values.append((b'strict-transport-security',b'max-age=86400'))
                message = {**message, 'headers':values}
            await send(message)
        await self.app(scope, receive, secured)


class SPAFiles(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as error:
            # Missing API routes and asset files must never turn into a successful HTML page.
            if error.status_code == 404 and '.' not in path and not path.startswith('assets/'):
                return await super().get_response('index.html', scope)
            raise


def readiness():
    from db.session import SessionLocal
    from src.models.release import load_active
    try:
        with SessionLocal() as db:
            if db.execute(text('SELECT version_num FROM alembic_version')).scalar() != '003_prediction_provenance':
                raise ValueError('Schema mismatch')
            db.execute(text('SELECT 1'))
        load_active()
    except Exception:
        raise HTTPException(status_code=503, detail='Service is not ready')
    return {'status':'ready'}


def create_app(frontend_directory=None):
    validate_production()
    from api.main import app as api
    production = os.getenv('APP_ENV') == 'production'
    outer = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    outer.add_api_route('/ready', readiness, methods=['GET'])
    outer.mount('/api', api)
    directory = Path(frontend_directory) if frontend_directory else ROOT / 'frontend' / 'dist'
    if not (directory / 'index.html').is_file():
        raise RuntimeError('Built frontend is missing; build the Docker image or run npm run build')
    outer.mount('/', SPAFiles(directory=directory, html=True))
    outer.add_middleware(SecurityBoundary, production=production,
                         hostname=urlparse(production_origin()).hostname if production else None)
    return outer
