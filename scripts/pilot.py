"""Provision and operate the loopback-only local pilot without exposing secrets."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / '.pilot'


def private_directory(path):
    path.mkdir(parents=True, exist_ok=True)
    if os.name == 'nt':
        identity = subprocess.check_output(['whoami'], text=True).strip()
        subprocess.run(['icacls', str(path), '/inheritance:r', '/grant:r',
                        f'{identity}:(OI)(CI)F', '*S-1-5-18:(OI)(CI)F', '*S-1-5-32-544:(OI)(CI)F'],
                       check=True, capture_output=True)
    else:
        path.chmod(0o700)


def write_private(path, value):
    # Parent access is restricted before creating a file containing credentials.
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, indent=2)
    if os.name != 'nt':
        path.chmod(0o600)


def load_environment():
    env = json.loads((STATE / 'environment.json').read_text(encoding='utf-8'))
    os.environ.update(env)
    os.environ['OMP_NUM_THREADS'] = '1'
    os.chdir(ROOT)
    return env


def backup_database(source, destination):
    """Use SQLite's consistent backup API, including any committed WAL data."""
    if not source.is_file():
        raise FileNotFoundError('Source database does not exist; refusing to create an empty backup')
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError('Refusing to overwrite a database backup')
    with sqlite3.connect(source) as origin, sqlite3.connect(destination) as backup:
        origin.backup(backup)
        if backup.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('Backup integrity check failed')
    return destination


def setup():
    private_directory(STATE)
    config = STATE / 'environment.json'
    if not config.exists():
        write_private(config, {
            'DATABASE_URL': 'sqlite:///' + (STATE / 'pilot.db').as_posix(),
            'JWT_SECRET': secrets.token_urlsafe(48),
            'CORS_ORIGINS': 'http://127.0.0.1:5173,http://localhost:5173',
            'ENABLE_DEMO_ACCOUNTS': 'false', 'ENABLE_ADMIN_RETRAIN': 'false',
        })
    env = load_environment()
    expected = 'sqlite:///' + (STATE / 'pilot.db').as_posix()
    if env['DATABASE_URL'] != expected or env.get('ENABLE_DEMO_ACCOUNTS') != 'false' or env.get('ENABLE_ADMIN_RETRAIN') != 'false':
        raise RuntimeError('Local pilot settings differ from the safe configuration; refusing automatic changes')
    from src.models.release import load_active
    active = load_active()  # Never silently rebuild or promote a new release during setup.
    database = STATE / 'pilot.db'
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')
    if database.exists():
        backup_database(database, STATE / 'backups' / f'before-migration-{stamp}.db')
    subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], cwd=ROOT, check=True)
    from db.session import SessionLocal, engine
    from db.models import Club, User, Player
    from api.auth import hash_password, verify_password
    with SessionLocal() as session:
        empty = session.query(Player).count() == 0
    if empty:
        from scripts.load_to_postgres import load_dataset_to_db
        load_dataset_to_db()
    credentials_path = STATE / 'credentials.json'
    if not credentials_path.exists():
        with SessionLocal() as session:
            if session.query(User).filter_by(username='pilot-analyst').first():
                raise RuntimeError('Existing account has no local credential record; refusing password reset')
        write_private(credentials_path, {'club': 'Pilot Club', 'username': 'pilot-analyst',
                                         'password': secrets.token_urlsafe(24), 'role': 'viewer'})
    credentials = json.loads(credentials_path.read_text(encoding='utf-8'))
    with SessionLocal() as session:
        club = session.query(Club).filter_by(name=credentials['club']).first()
        if club is None:
            club = Club(name=credentials['club']); session.add(club); session.flush()
        account = session.query(User).filter_by(username=credentials['username']).first()
        if account is None:
            account = User(username=credentials['username'], club_id=club.club_id,
                           hashed_password=hash_password(credentials['password']), role='viewer')
            session.add(account)
        elif account.club_id != club.club_id or account.role != 'viewer' or not verify_password(credentials['password'], account.hashed_password):
            raise RuntimeError('Existing pilot account differs; refusing to overwrite identity or membership')
        if session.query(User).filter(User.username.in_(['admin', 'viewer'])).count():
            raise RuntimeError('Demo accounts found in local pilot database')
        session.commit()
        player_count = session.query(Player).count()
    # Frontend configuration is public and contains no account password or API signing secret.
    frontend_config = ROOT / 'frontend' / '.env.local'
    frontend_text = 'VITE_API_BASE_URL=http://127.0.0.1:8000\nVITE_ENABLE_DEMO_LOGIN=false\n'
    if frontend_config.exists() and frontend_config.read_text(encoding='utf-8').replace('\r\n','\n') != frontend_text:
        raise RuntimeError('Existing frontend/.env.local differs; refusing to overwrite it')
    frontend_config.write_text(frontend_text, encoding='utf-8')
    backup = backup_database(database, STATE / 'backups' / f'configured-{stamp}.db')
    drill = STATE / 'backups' / f'restore-drill-{stamp}.db'
    backup_database(backup, drill)
    with sqlite3.connect(database) as original:
        expected_counts = {name: original.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
                           for name in ['Club', 'User', 'Player', 'TransferPrediction']}
    with sqlite3.connect(drill) as restored:
        restored_count = restored.execute('SELECT count(*) FROM "Player"').fetchone()[0]
        revision = restored.execute('SELECT version_num FROM alembic_version').fetchone()[0]
        actual_counts = {name: restored.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0] for name in expected_counts}
        if restored_count != player_count or actual_counts != expected_counts or revision != '003_prediction_provenance':
            raise RuntimeError('Backup restore verification failed')
    report = {'configured_at': datetime.now(timezone.utc).isoformat(), 'mode': 'local_sqlite_loopback_only',
              'release_id': active['release_id'], 'players': player_count, 'schema_revision': revision,
              'backup_restore_verified': True, 'demo_accounts_enabled': False,
              'api_url': 'http://127.0.0.1:8000', 'frontend_url': 'http://127.0.0.1:5173'}
    (STATE / 'setup-result.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    engine.dispose()
    print(json.dumps(report, indent=2))
    print('Credentials saved privately in .pilot/credentials.json; no password was printed.')


def smoke():
    from urllib.parse import urlencode
    credentials = json.loads((STATE / 'credentials.json').read_text(encoding='utf-8'))
    base = 'http://127.0.0.1:8000'
    def request(path, body=None, token=None, form=False):
        headers = {}
        if token: headers['Authorization'] = 'Bearer ' + token
        if body is not None:
            headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
            body = (urlencode(body) if form else json.dumps(body)).encode()
        try:
            with urlopen(Request(base + path, data=body, headers=headers), timeout=30) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            return error.code, None
    def check(condition, message='Local pilot smoke check failed'):
        if not condition:
            raise RuntimeError(message)
    check(request('/health')[0] == 200)
    check(request('/predictions/history')[0] == 401)
    check(request('/auth/login', {'username':'admin','password':'admin123'}, form=True)[0] == 401)
    status, login = request('/auth/login', {'username':credentials['username'], 'password':credentials['password']}, form=True)
    check(status == 200, 'Named pilot login failed')
    token = login['access_token']
    check(request('/players?search=Wirtz&league=Bundesliga', token=token)[0] == 200)
    status, prediction = request('/predict', {'player':'Florian Wirtz', 'source_league':'Bundesliga',
        'target_league':'Premier League', 'target_team':'Manchester City', 'source_season':'2023-2024'}, token)
    check(status == 200, 'Live model prediction failed')
    check(prediction['model_release_id'] and prediction['source_season'] == '2023-2024')
    check(prediction['adaptation_score_pct'] is None)
    status, history = request('/predictions/history', token=token)
    check(status == 200 and any(record['model_release_id'] == prediction['model_release_id'] for record in history))
    check(request('/admin/retrain', {}, token)[0] == 403)
    with urlopen('http://127.0.0.1:5173', timeout=10) as response:
        check(response.status == 200 and b'<div id="root">' in response.read())
    result = {'checked_at': datetime.now(timezone.utc).isoformat(), 'live_http_smoke': 'passed',
              'release_id': prediction['model_release_id'], 'login': 'passed', 'prediction_audit_history': 'passed',
              'anonymous_and_demo_denied': True, 'retraining_denied': True, 'frontend_http': 'passed'}
    (STATE / 'smoke-result.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['setup', 'serve', 'smoke'])
    args = parser.parse_args()
    if args.action == 'setup': setup()
    elif args.action == 'smoke': smoke()
    else:
        load_environment()
        import uvicorn
        uvicorn.run('api.main:app', host='127.0.0.1', port=8000, access_log=False)


if __name__ == '__main__':
    main()
