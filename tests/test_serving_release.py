"""Real-artifact promotion, serving parity, and authenticated end-to-end tests."""
import copy
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.utils import load_config, PROJECT_ROOT
from src.models.release import promote, load_active, qualify, predict_frame, predict_player
from src.models.evaluate import prepare_transfers, chronological_split
from api.main import app
from api.auth import hash_password
from db.session import Base, get_db
from db.models import Club, User, League, Player, TransferPrediction


@pytest.fixture(scope='module')
def promoted(tmp_path_factory):
    cfg = load_config()
    cfg['paths']['models'] = str(tmp_path_factory.mktemp('qualified-models'))
    report = promote(cfg)
    return cfg, report


def test_exact_serialized_model_qualified(promoted):
    cfg, report = promoted
    bundle = load_active(cfg)
    assert report['serialization_parity'] is True
    assert report['serving_adapter_parity_cases'] >= 100
    assert 'goals_p90' in report['supported_targets']
    assert 'xag_p90' not in report['supported_targets']
    assert report['player_overlap'] == 0
    assert report['latest_training_target_year'] < int(report['test_season'][:4])
    for target in report['supported_targets']:
        result = report['metrics'][target]
        assert result['candidate'] == report['serialized_artifact_metrics'][target]
        assert result['candidate']['mae'] < min(result['carry_forward']['mae'], result['league_adjusted']['mae'])
    assert bundle['release_id'] == report['release_id']


def test_serving_adapter_matches_heldout_evaluation(promoted):
    cfg, report = promoted
    bundle = load_active(cfg)
    df = prepare_transfers(pd.read_csv(PROJECT_ROOT / cfg['evaluation']['transfer_data']))
    _, test = chronological_split(df, int(report['test_season'][:4]))
    expected = predict_frame(bundle, test)
    matched = 0
    for index, (_, row) in enumerate(test.iterrows()):
        # Ambiguous/missing/low-minute source profiles must be rejected, not guessed.
        try:
            actual = predict_player(row.player, row.league_src, row.league_tgt, cfg=cfg, source_season=row.season_src)
        except ValueError:
            continue
        for target in report['supported_targets']:
            assert actual[f'projected_{target}'] == pytest.approx(expected[target][index], abs=1e-10)
        assert actual['source_season'] == row.season_src
        matched += 1
    assert matched >= 100, f'Only {matched} held-out source profiles exercised the serving adapter'


def test_promotion_failure_keeps_active_pointer(promoted, monkeypatch):
    cfg, _ = promoted
    active = Path(cfg['paths']['models']) / 'releases' / 'active.json'
    before = active.read_bytes()
    def reject(*args, **kwargs): raise ValueError('Promotion rejected')
    monkeypatch.setattr('src.models.release.qualify', reject)
    with pytest.raises(ValueError, match='Promotion rejected'): promote(cfg)
    assert active.read_bytes() == before


def test_primary_gate_cannot_be_bypassed():
    with pytest.raises(ValueError, match='Promotion rejected'): qualify({})
    result = {'n':137, 'candidate':{'mae':.2}, 'carry_forward':{'mae':.1}, 'league_adjusted':{'mae':.1}}
    with pytest.raises(ValueError): qualify({'goals_p90':result})
    result['candidate']['mae'] = .01
    result['n'] = 1
    with pytest.raises(ValueError): qualify({'goals_p90':result})


def test_no_release_or_corrupt_release_never_uses_legacy(promoted, tmp_path):
    cfg, _ = promoted
    bad = copy.deepcopy(cfg); bad['paths']['models'] = str(tmp_path)
    with pytest.raises(FileNotFoundError): predict_player('Florian Wirtz', 'Bundesliga', 'Premier League', cfg=bad)
    root = tmp_path / 'releases'; root.mkdir(exist_ok=True)
    (root / 'active.json').write_text(json.dumps({'release_id':'../../elsewhere', 'artifact_sha256':'x'}))
    with pytest.raises(FileNotFoundError): load_active(bad)
    pointer = json.loads((Path(cfg['paths']['models']) / 'releases' / 'active.json').read_text())
    (root / 'active.json').write_text(json.dumps(pointer))
    directory = root / pointer['release_id']; directory.mkdir()
    (directory / 'bundle.joblib').write_bytes(b'not a valid artifact')
    with pytest.raises(FileNotFoundError): load_active(bad)


def test_unsupported_outputs_are_null_and_source_is_explicit(promoted):
    cfg, _ = promoted
    result = predict_player('florian wirtz', 'bundesliga', 'premier league', 'Manchester City', cfg, '2023-2024')
    assert result['source_season'] == '2023-2024'
    for key in ['projected_xag_p90','projected_prog_carries_p90','ci_low_goals','ci_high_goals',
                'adaptation_score_pct','risk_score_pct','minutes_expectation']:
        assert result[key] is None
    assert result['tactical_fit'] is None
    with pytest.raises(ValueError): predict_player('Florian Wirtz', 'Bundesliga', 'Bundesliga', cfg=cfg)
    with pytest.raises(ValueError): predict_player('Florian Wirtz', 'Bundesliga', 'Premier League', 'Real Madrid', cfg)
    with pytest.raises(ValueError): predict_player('Unknown Person', 'Bundesliga', 'Premier League', cfg=cfg)
    with pytest.raises(ValueError): predict_player('Florian Wirtz', 'Bundesliga', 'Premier League', cfg=cfg, source_season='1900-1901')


def test_full_login_predict_audit_history_flow(promoted, monkeypatch):
    cfg, report = promoted
    monkeypatch.setattr('api.main._cfg', cfg)
    engine = create_engine('sqlite://', connect_args={'check_same_thread':False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    club, other = Club(name='Pilot'), Club(name='Other'); db.add_all([club,other]); db.flush()
    for name, customer in [('analyst',club), ('outsider',other)]:
        db.add(User(username=name, club_id=customer.club_id, hashed_password=hash_password('private-pilot-password'), role='viewer'))
    for name in ['Bundesliga','Premier League']: db.add(League(league_name=name))
    db.flush()
    league = db.query(League).filter_by(league_name='Bundesliga').one()
    db.add(Player(player_name='Florian Wirtz', league_id=league.league_id, league='Bundesliga', team='Leverkusen'))
    db.commit()
    def override(): yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            def login(name):
                response = client.post('/auth/login', data={'username':name, 'password':'private-pilot-password'})
                assert response.status_code == 200
                return {'Authorization':'Bearer '+response.json()['access_token']}
            headers, other_headers = login('analyst'), login('outsider')
            payload = {'player':'Florian Wirtz', 'source_league':'Bundesliga', 'target_league':'Premier League',
                       'target_team':'Manchester City', 'source_season':'2023-2024'}
            response = client.post('/predict', headers=headers, json=payload)
            assert response.status_code == 200, response.text
            output = response.json()
            direct = predict_player('Florian Wirtz','Bundesliga','Premier League','Manchester City',cfg,'2023-2024')
            assert output['projected_goals_p90'] == direct['projected_goals_p90']
            assert output['model_release_id'] == report['release_id']
            record = db.query(TransferPrediction).one()
            assert record.club_id == club.club_id
            assert record.model_release_id == output['model_release_id']
            assert json.loads(record.prediction_payload)['projected_goals_p90'] == output['projected_goals_p90']
            assert client.get('/predictions/history', headers=other_headers).json() == []
            history = client.get('/predictions/history', headers=headers).json()
            assert history[0]['source_season'] == '2023-2024'
            assert history[0]['model_release_id'] == report['release_id']
            assert client.get('/system/info', headers=headers).json()['serving_release']['release_id'] == report['release_id']
            # Omitted source resolves from dated profiles, never arbitrary CSV ordering.
            payload.pop('source_league')
            assert client.post('/predict', headers=headers, json=payload).status_code == 200
            before = db.query(TransferPrediction).count()
            payload['target_team'] = 'Real Madrid'
            assert client.post('/predict', headers=headers, json=payload).status_code == 400
            assert db.query(TransferPrediction).count() == before
            assert client.post('/predict', json=payload).status_code == 401
            bad = copy.deepcopy(cfg)
            bad['paths']['models'] = str(Path(cfg['paths']['models']) / 'missing-release')
            monkeypatch.setattr('api.main._cfg', bad)
            payload['target_team'] = 'Manchester City'
            assert client.post('/predict', headers=headers, json=payload).status_code == 503
            assert db.query(TransferPrediction).count() == before
    finally:
        app.dependency_overrides.clear(); db.close(); engine.dispose()
