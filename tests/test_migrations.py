"""Exercise schema upgrades on both fresh and existing relational databases."""
from pathlib import Path
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def upgrade(monkeypatch, path):
    url = 'sqlite:///' + path.as_posix()
    monkeypatch.setenv('DATABASE_URL', url)
    cfg = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    command.upgrade(cfg, 'head')
    return create_engine(url)


def test_fresh_upgrade(monkeypatch, tmp_path):
    engine = upgrade(monkeypatch, tmp_path / 'fresh.sqlite')
    assert {'Club', 'User', 'TransferPrediction'} <= set(inspect(engine).get_table_names())
    assert 'club_id' in {c['name'] for c in inspect(engine).get_columns('TransferPrediction')}
    engine.dispose()


def test_existing_accounts_remain_unassigned(monkeypatch, tmp_path):
    path = tmp_path / 'existing.sqlite'
    engine = create_engine('sqlite:///' + path.as_posix())
    with engine.begin() as connection:
        connection.execute(text('CREATE TABLE "User" (user_id INTEGER PRIMARY KEY, username VARCHAR(100) NOT NULL UNIQUE, hashed_password VARCHAR(255) NOT NULL, role VARCHAR(50) NOT NULL)'))
        connection.execute(text("INSERT INTO \"User\" VALUES (1, 'legacy', 'preserved-hash', 'viewer')"))
    engine.dispose()
    engine = upgrade(monkeypatch, path)
    with engine.connect() as connection:
        row = connection.execute(text('SELECT username, hashed_password, club_id FROM "User"')).one()
        assert tuple(row) == ('legacy', 'preserved-hash', None)
    engine.dispose()

def test_provenance_upgrade_preserves_existing_prediction(monkeypatch, tmp_path):
    from sqlalchemy.orm import Session
    from db.session import Base
    from db.models import Club, User, League, Player, TransferPrediction
    path = tmp_path / 'revision2.sqlite'
    url = 'sqlite:///' + path.as_posix()
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        club = Club(name='Existing'); league = League(league_name='Premier League')
        db.add_all([club, league]); db.flush()
        player = Player(player_name='Existing player', league_id=league.league_id)
        db.add(player); db.flush()
        db.add(TransferPrediction(club_id=club.club_id, player_id=player.player_id,
               source_league_id=league.league_id, target_league_id=league.league_id, projected_goals_p90=.25))
        db.commit()
    with engine.begin() as connection:
        for name in ['model_release_id','source_season','prediction_payload']:
            connection.execute(text(f'ALTER TABLE "TransferPrediction" DROP COLUMN {name}'))
    engine.dispose()
    monkeypatch.setenv('DATABASE_URL', url)
    config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    command.stamp(config, '002_club_isolation')
    command.upgrade(config, 'head')
    engine = create_engine(url)
    with engine.connect() as connection:
        row = connection.execute(text('SELECT projected_goals_p90, model_release_id, source_season FROM "TransferPrediction"')).one()
        assert tuple(row) == (.25, None, None)
    engine.dispose()
