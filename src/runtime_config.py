"""Environment settings shared by managed deployment and local tools."""
import os
from pathlib import Path
from urllib.parse import urlparse, parse_qs


def secret(name, default=None):
    value, filename = os.getenv(name), os.getenv(name + '_FILE')
    if value and filename:
        raise RuntimeError(f'Set either {name} or {name}_FILE, not both')
    return Path(filename).read_text(encoding='utf-8').strip() if filename else (value or default)


def database_url():
    value = secret('DATABASE_URL')
    if value and value.startswith('postgres://'):
        value = 'postgresql://' + value[len('postgres://'):]
    if os.getenv('APP_ENV') == 'production' and (not value or not value.startswith(('postgresql://','postgresql+psycopg2://'))):
        raise RuntimeError('Production requires a PostgreSQL DATABASE_URL')
    return value


def production_origin():
    origin = os.getenv('PUBLIC_ORIGIN') or os.getenv('RENDER_EXTERNAL_URL', '')
    parsed = urlparse(origin)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ['', '/'] or parsed.query or parsed.fragment:
        raise RuntimeError('Set PUBLIC_ORIGIN to the public HTTPS origin (Render sets RENDER_EXTERNAL_URL automatically)')
    return origin.rstrip('/')


def validate_production():
    if os.getenv('APP_ENV') != 'production':
        return
    value = database_url()
    sslmode = parse_qs(urlparse(value).query).get('sslmode', [os.getenv('PGSSLMODE', '')])[0]
    if sslmode not in {'require', 'verify-ca', 'verify-full'}:
        raise RuntimeError('Production database connections must require TLS (PGSSLMODE=require or verified sslmode)')
    production_origin()
    for name in ['ENABLE_DEMO_ACCOUNTS', 'ENABLE_ADMIN_RETRAIN']:
        if os.getenv(name, 'false').lower() != 'false':
            raise RuntimeError(f'{name} must be false in production')
