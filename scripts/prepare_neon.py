"""Provision the dedicated TransferWorth Neon DB once. Never print connection details."""
import json
import os
import secrets
from urllib.parse import urlsplit

import certifi
import psycopg2

from scripts.pilot import STATE, private_directory, write_private

CLOUD = STATE / 'azure'
ROLE = 'transferworth_app'


def prepare():
    owner = (STATE / 'neon-owner.url').read_text(encoding='utf-8').strip()
    url = urlsplit(owner)
    if (url.scheme != 'postgresql' or url.path != '/transferworth' or not url.hostname
            or not url.hostname.endswith('.neon.tech') or '-pooler.' in url.hostname
            or url.username != 'transferworth_owner'):
        raise RuntimeError('Expected a direct URL for the dedicated transferworth database')
    private_directory(CLOUD)
    settings = CLOUD / 'runtime.json'
    authority = url.netloc.split('@')[-1]
    tls = '?sslmode=verify-full&channel_binding=require&connect_timeout=15'
    direct = owner.split('?')[0] + tls
    if not settings.exists():
        write_private(settings, {
            'DATABASE_URL': f'postgresql://{ROLE}:{secrets.token_urlsafe(36)}@{authority}/transferworth{tls}&sslrootcert=system',
            'JWT_SECRET': secrets.token_urlsafe(48),
        })
    runtime = json.loads(settings.read_text(encoding='utf-8'))
    role_url = urlsplit(runtime['DATABASE_URL'])
    if role_url.hostname != url.hostname or role_url.username != ROLE:
        raise RuntimeError('Saved runtime credentials target another project')
    credentials = CLOUD / 'credentials.json'
    if not credentials.exists():
        write_private(credentials, {'username': 'pilot-analyst', 'password': secrets.token_urlsafe(24)})
    account = json.loads(credentials.read_text(encoding='utf-8'))
    os.environ.update(APP_ENV='production', ENABLE_ADMIN_RETRAIN='false', ENABLE_DEMO_ACCOUNTS='false',
                      DATABASE_URL=direct, PGSSLROOTCERT=certifi.where(), JWT_SECRET=runtime['JWT_SECRET'],
                      BOOTSTRAP_USERNAME=account['username'], BOOTSTRAP_PASSWORD=account['password'],
                      BOOTSTRAP_CLUB='Internal Demo', PUBLIC_ORIGIN='https://setup.invalid')
    from scripts.production import initialize
    initialize()
    from db.session import engine
    engine.dispose()
    with psycopg2.connect(direct) as db, db.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (ROLE,))
        if not cur.fetchone():
            # Neon requires the password over the verified TLS session to provision the role.
            cur.execute("CREATE ROLE transferworth_app LOGIN PASSWORD %s", (role_url.password,))
        cur.execute("""
            GRANT CONNECT ON DATABASE transferworth TO transferworth_app;
            GRANT USAGE ON SCHEMA public TO transferworth_app;
            GRANT SELECT ON public.alembic_version, public."User", public."Player", public."Team",
                public."League", public."TransferPrediction" TO transferworth_app;
            GRANT INSERT ON public."TransferPrediction" TO transferworth_app;
            GRANT USAGE ON SEQUENCE public."TransferPrediction_prediction_id_seq" TO transferworth_app;
        """)
    with psycopg2.connect(runtime['DATABASE_URL'].split('&sslrootcert=')[0]) as db, db.cursor() as cur:
        cur.execute("""SELECT COUNT(*), has_table_privilege('"User"', 'UPDATE'),
                    has_table_privilege('"TransferPrediction"', 'INSERT'),
                    has_schema_privilege('public', 'CREATE') FROM "Player" """)
        count, update_user, audit, create_table = cur.fetchone()
        if not (count and audit and not update_user and not create_table and db.info.ssl_in_use):
            raise RuntimeError('Check runtime grants before deploying')
        print('Verified limited runtime role, TLS and', count, 'player records.')


if __name__ == '__main__':
    prepare()
