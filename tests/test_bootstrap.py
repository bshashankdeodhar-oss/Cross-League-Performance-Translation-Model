import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from db.session import Base
from db.models import User, Club
from api.auth import verify_password
from scripts.production import bootstrap_account


@pytest.fixture()
def bootstrap_db(monkeypatch):
    engine=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine)
    monkeypatch.setattr('db.session.SessionLocal',factory)
    monkeypatch.setenv('BOOTSTRAP_USERNAME','owner-test')
    monkeypatch.setenv('BOOTSTRAP_CLUB','Internal Demo')
    monkeypatch.setenv('BOOTSTRAP_PASSWORD','test-only-private-password-123')
    monkeypatch.delenv('BOOTSTRAP_PASSWORD_FILE',raising=False)
    yield factory
    engine.dispose()


def test_generated_owner_is_private_viewer_and_restart_preserves_password(bootstrap_db,monkeypatch):
    bootstrap_account()
    with bootstrap_db() as db:
        account=db.query(User).one()
        saved=account.hashed_password
        assert account.role == 'viewer' and account.club_id is not None
        assert verify_password('test-only-private-password-123',saved)
    monkeypatch.setenv('BOOTSTRAP_PASSWORD','a-different-secret-on-restart-123')
    bootstrap_account()
    with bootstrap_db() as db:
        assert db.query(User).count() == 1
        assert db.query(User).one().hashed_password == saved


def test_bootstrap_refuses_reassigning_existing_account(bootstrap_db):
    bootstrap_account()
    with bootstrap_db() as db:
        other=Club(name='Different workspace'); db.add(other); db.flush()
        db.query(User).one().club_id=other.club_id
        db.commit()
    with pytest.raises(RuntimeError,match='different ownership'): bootstrap_account()


def test_bootstrap_rejects_weak_or_missing_secret(bootstrap_db,monkeypatch):
    for value in ['', 'short', 'x'*73]:
        monkeypatch.setenv('BOOTSTRAP_PASSWORD',value)
        with pytest.raises(RuntimeError): bootstrap_account()
    with bootstrap_db() as db:
        assert db.query(User).count() == 0
