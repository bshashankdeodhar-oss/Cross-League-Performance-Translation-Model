"""Managed-host initialization and serving with optional one-time provisioning."""
import argparse
import os
import subprocess
import sys
from pathlib import Path
from contextlib import contextmanager
from src.runtime_config import validate_production, secret

ROOT = Path(__file__).resolve().parents[1]


def bootstrap_account():
    username = os.getenv('BOOTSTRAP_USERNAME', '')
    password = secret('BOOTSTRAP_PASSWORD', '')
    if not username and not password:
        return
    if not username or len(username) > 100 or not password or not 16 <= len(password.encode('utf-8')) <= 72:
        raise RuntimeError('Bootstrap needs a username and a private 16–72 byte password')
    from db.session import SessionLocal
    from db.models import User, Club
    from api.auth import hash_password
    club_name = os.getenv('BOOTSTRAP_CLUB', 'Internal Demo')
    if not club_name or len(club_name) > 255:
        raise RuntimeError('Invalid bootstrap workspace name')
    with SessionLocal() as db:
        account = db.query(User).filter_by(username=username).first()
        if account:
            club = db.query(Club).filter_by(club_id=account.club_id).first()
            if not club or club.name != club_name or account.role != 'viewer':
                raise RuntimeError('Existing bootstrap account has different ownership or role')
            # Restarts and deployment secret regeneration must never reset a password.
            return
        club = db.query(Club).filter_by(name=club_name).first()
        if club is None:
            club = Club(name=club_name); db.add(club); db.flush()
        db.add(User(username=username, club_id=club.club_id, role='viewer', hashed_password=hash_password(password)))
        db.commit()


@contextmanager
def initialization_lock():
    from db.session import engine
    from sqlalchemy import text
    if engine.dialect.name != 'postgresql':
        yield
        return
    # Two overlapping deploys may start briefly even with a single web instance.
    with engine.connect() as connection:
        connection.execute(text("SELECT pg_advisory_lock(hashtext('transferworth-initialize'))"))
        try:
            yield
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(hashtext('transferworth-initialize'))"))


def initialize():
    validate_production()
    from src.models.release import load_active
    release = load_active()
    with initialization_lock():
        subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], cwd=ROOT, check=True)
        from db.session import SessionLocal
        from db.models import Player
        with SessionLocal() as db:
            needs_seed = db.query(Player).count() == 0
        if needs_seed:
            from scripts.load_to_postgres import load_dataset_to_db
            load_dataset_to_db()
        bootstrap_account()
    print(f"Initialized database for qualified release {release['release_id']}; account secrets were not printed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['init', 'serve'])
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.action == 'init':
        initialize()
    else:
        validate_production()
        if os.getenv('RUN_STARTUP_INIT') == 'true':
            initialize()
        import uvicorn
        # One worker/one instance is required by the bounded in-memory throttle.
        uvicorn.run('api.deployment:create_app', factory=True, host='0.0.0.0',
                    port=int(os.getenv('PORT', '10000')), workers=1, proxy_headers=False,
                    limit_concurrency=8, access_log=False)


if __name__ == '__main__':
    main()
