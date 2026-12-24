import sqlite3
import pytest
from scripts.pilot import backup_database


def test_backup_preserves_committed_data_and_restores(tmp_path):
    source = tmp_path / 'source.db'
    with sqlite3.connect(source) as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('CREATE TABLE audit (id INTEGER PRIMARY KEY, payload TEXT)')
        db.execute("INSERT INTO audit (payload) VALUES ('preserve-me')")
        db.commit()
        backup = backup_database(source, tmp_path / 'backup.db')
    restored = backup_database(backup, tmp_path / 'restored.db')
    with sqlite3.connect(restored) as db:
        assert db.execute('SELECT payload FROM audit').fetchall() == [('preserve-me',)]
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    with pytest.raises(FileExistsError): backup_database(source, backup)


def test_missing_source_does_not_create_an_empty_backup(tmp_path):
    source, target = tmp_path / 'missing.db', tmp_path / 'backup.db'
    with pytest.raises(FileNotFoundError): backup_database(source, target)
    assert not source.exists() and not target.exists()
