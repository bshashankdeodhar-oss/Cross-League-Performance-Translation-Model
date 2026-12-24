import numpy as np
import pandas as pd
import pytest
from src.models.evaluate import prepare_transfers, chronological_split, build_model, NUMERIC, CATEGORICAL, evaluate
from src.utils import load_config


def pair(player, year):
    row = {'player': player, 'player_url': f'player/{player}', 'season_src': f'{year-1}-{year}',
           'season_tgt': f'{year}-{year+1}', 'league_src': 'Bundesliga', 'league_tgt': 'Premier League',
           'position': 'FW'}
    row.update({col: .2 for col in NUMERIC})
    row.update({'goals_p90_tgt': .1, 'xg_p90_tgt': .1, 'minutes_tgt': 1200})
    return row


def test_chronology_and_player_purge():
    df = prepare_transfers(pd.DataFrame([pair('repeat', 2020), pair('other', 2021), pair('repeat', 2022), pair('future', 2023)]))
    train, test = chronological_split(df, 2022)
    assert set(train.player) == {'other'}
    assert set(test.player) == {'repeat'}
    assert train.year_tgt.max() < test.year_tgt.min()
    assert set(train.player_url).isdisjoint(test.player_url)


@pytest.mark.parametrize('mutation', ['duplicate', 'season', 'same_league', 'negative', 'missing_id'])
def test_rejects_ambiguous_or_invalid_pairs(mutation):
    rows = [pair('a', 2020)]
    if mutation == 'duplicate': rows.append(rows[0].copy())
    if mutation == 'season': rows[0]['season_src'] = '2022-2023'
    if mutation == 'same_league': rows[0]['league_tgt'] = rows[0]['league_src']
    if mutation == 'negative': rows[0]['goals_p90_src'] = -1
    if mutation == 'missing_id': rows[0]['player_url'] = None
    with pytest.raises(ValueError): prepare_transfers(pd.DataFrame(rows))


def test_target_values_never_enter_features():
    df = prepare_transfers(pd.DataFrame([pair(str(i), 2020) for i in range(25)]))
    model = build_model().fit(df, np.linspace(0, 1, len(df)))
    before = model.predict(df)
    df['goals_p90_tgt'] = 10000
    df['minutes_tgt'] = 0
    np.testing.assert_array_equal(before, model.predict(df))
    assert not any(col.endswith('_tgt') and col != 'league_tgt' for col in NUMERIC + CATEGORICAL)


def test_evaluation_writes_candidate_protocol_and_baselines(tmp_path):
    df = pd.DataFrame([pair(f'{year}-{i}', year) for year in [2020, 2021, 2022] for i in range(8)])
    path = tmp_path / 'pairs.csv'; df.to_csv(path, index=False)
    cfg = load_config(); cfg['paths']['evaluation'] = str(tmp_path / 'evaluation')
    cfg['evaluation'] = {'transfer_data': str(path), 'holdout_seasons': 1, 'min_train_pairs': 5, 'min_test_pairs': 5}
    report = evaluate(cfg)
    assert report['serving_model_validated'] is False
    result = report['folds'][0]['regression']['goals_p90']
    assert set(result) == {'n', 'candidate', 'carry_forward', 'league_adjusted'}
    assert (tmp_path / 'evaluation' / 'metrics.json').exists()


def test_fbref_age_years_days():
    row = pair('age', 2020)
    row['age_src'] = '28-083'
    df = prepare_transfers(pd.DataFrame([row]))
    assert df.iloc[0].age_src == pytest.approx(28 + 83 / 365.25)


def test_sparse_holdout_is_not_reported_as_performance(tmp_path):
    rows = [pair(f'old-{i}', 2020) for i in range(8)] + [pair('middle', 2021), pair('new', 2022)]
    path = tmp_path / 'pairs.csv'; pd.DataFrame(rows).to_csv(path, index=False)
    cfg = load_config(); cfg['paths']['evaluation'] = str(tmp_path / 'out')
    cfg['evaluation'] = {'transfer_data': str(path), 'holdout_seasons': 1, 'min_train_pairs': 5}
    result = evaluate(cfg)['folds'][0]
    assert result['status'] == 'insufficient_test_pairs'
    assert result['regression'] == {}


def test_missing_source_age_can_be_imputed():
    row = pair('missing-age', 2020)
    row['age_src'] = None
    assert pd.isna(prepare_transfers(pd.DataFrame([row])).iloc[0].age_src)


def test_mixed_fbref_age_formats():
    rows = [pair('a', 2020), pair('b', 2020), pair('c', 2020)]
    for row, age in zip(rows, ['28-083', '22', None]): row['age_src'] = age
    df = prepare_transfers(pd.DataFrame(rows))
    assert df.iloc[0].age_src == pytest.approx(28 + 83 / 365.25)
    assert df.iloc[1].age_src == 22
    assert pd.isna(df.iloc[2].age_src)
