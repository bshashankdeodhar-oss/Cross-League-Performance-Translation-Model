"""Never run API tests against a workspace or production database."""
import os
import tempfile
from pathlib import Path

_test_dir = tempfile.TemporaryDirectory(prefix='transferworth-tests-')
os.environ['DATABASE_URL'] = 'sqlite:///' + (Path(_test_dir.name) / 'api.sqlite').as_posix()
os.environ['JWT_SECRET'] = 'test-only-secret-for-isolated-suite-32-plus'
os.environ['ENABLE_DEMO_ACCOUNTS'] = 'true'
os.environ['ENABLE_ADMIN_RETRAIN'] = 'true'


def pytest_sessionfinish(session, exitstatus):
    from db.session import engine
    engine.dispose()
    _test_dir.cleanup()
