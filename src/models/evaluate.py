"""Chronological, player-disjoint transfer forecasting evaluation.

Fits fresh candidate models on source-season fields only. Never loads serving
artifacts or the seasonless feature dataset. Results do not certify serving models.
"""
import hashlib
import json
from importlib.metadata import version

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, roc_auc_score, brier_score_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.utils import PROJECT_ROOT, load_config, resolve_path

TARGETS = ['goals_p90', 'assists_p90', 'xg_p90', 'xag_p90',
           'prog_passes_p90', 'prog_carries_p90']
NUMERIC = ['age_src', 'minutes_src'] + [f'{target}_src' for target in TARGETS] + ['touches_p90_src']
CATEGORICAL = ['position', 'league_src', 'league_tgt']


def parse_ages(values):
    """FBref completed-years/days ages, shared with the serving adapter."""
    age = values.astype('string')
    parts = age.str.extract(r'^(\d{1,2})-(\d{3})$')
    mask = parts[0].notna()
    if (parts.loc[mask, 1].astype(int) > 365).any():
        raise ValueError('Invalid age day component')
    result = pd.to_numeric(age.where(~mask), errors='raise').astype('Float64')
    result.loc[mask] = parts.loc[mask, 0].astype(float) + parts.loc[mask, 1].astype(float) / 365.25
    return result


def prepare_transfers(df):
    df = df.copy()
    required = {'player_url', 'season_src', 'season_tgt', 'league_src', 'league_tgt', 'player'}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f'Missing transfer identifiers: {sorted(missing)}')
    if df[list(required)].isna().any().any():
        raise ValueError('Null transfer identifiers are not allowed')
    for side in ['src', 'tgt']:
        values = df[f'season_{side}'].astype(str)
        if not values.str.fullmatch(r'\d{4}-\d{4}').all():
            raise ValueError('Seasons must use YYYY-YYYY format')
        start = values.str[:4].astype(int)
        if not (values.str[-4:].astype(int) == start + 1).all():
            raise ValueError('Invalid season range')
        df[f'year_{side}'] = start
    if not (df.year_tgt == df.year_src + 1).all():
        raise ValueError('Only consecutive source/target seasons are supported')
    if (df.league_src == df.league_tgt).any():
        raise ValueError('Expected cross-league transfers')
    keys = ['player_url', 'season_src', 'season_tgt']
    if df.duplicated(keys).any():
        raise ValueError('Ambiguous duplicate player-season transfer pairs')
    for col in NUMERIC + ['minutes_tgt'] + [f'{target}_tgt' for target in TARGETS]:
        if col not in df:
            df[col] = np.nan
        if col == 'age_src':
            df[col] = parse_ages(df[col])
        df[col] = pd.to_numeric(df[col], errors='raise')
        if np.isinf(df[col].dropna()).any() or (df[col].dropna() < 0).any():
            raise ValueError(f'Invalid numeric values in {col}')
    for col in CATEGORICAL:
        if col not in df or df[col].isna().any():
            raise ValueError(f'Missing categorical feature: {col}')
    return df


def chronological_split(df, year):
    test = df[df.year_tgt == year].copy()
    # A source season must have finished before any training outcome is used.
    train = df[df.year_tgt < year].copy()
    train = train[~train.player_url.isin(test.player_url)]
    return train, test


def build_model(classification=False):
    preprocess = ColumnTransformer([
        ('numeric', make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True), StandardScaler()), NUMERIC),
        ('categorical', OneHotEncoder(handle_unknown='ignore', sparse_output=False), CATEGORICAL),
    ])
    estimator = (LogisticRegression(max_iter=1000, random_state=42) if classification else
                 HistGradientBoostingRegressor(max_iter=100, max_leaf_nodes=7, l2_regularization=5, random_state=42))
    return make_pipeline(preprocess, estimator)


def regression_metrics(y, prediction):
    return {'mae': float(mean_absolute_error(y, prediction)),
            'rmse': float(np.sqrt(mean_squared_error(y, prediction)))}


def predict_regressor(model, frame):
    """Shared production/evaluation output transformation."""
    return np.maximum(0, model.predict(frame))


def evaluate_regression_fold(train, test, cfg, minimum):
    models, metrics, rows = {}, {}, []
    for target in TARGETS:
        tr = train.dropna(subset=[f'{target}_tgt'])
        te = test.dropna(subset=[f'{target}_tgt', f'{target}_src'])
        if len(tr) < minimum or te.empty:
            metrics[target] = {'status': 'insufficient_data'}
            continue
        model = build_model().fit(tr, tr[f'{target}_tgt'])
        models[target] = model
        pred = predict_regressor(model, te)
        carry = te[f'{target}_src'].to_numpy()
        ratio = te.league_src.map(cfg['league_strength']) / te.league_tgt.map(cfg['league_strength'])
        if not np.isfinite(ratio.to_numpy()).all():
            raise ValueError('Unknown league strength in baseline')
        adjusted = carry * ratio.to_numpy()
        actual = te[f'{target}_tgt'].to_numpy()
        metrics[target] = {'n': len(te), 'candidate': regression_metrics(actual, pred),
            'carry_forward': regression_metrics(actual, carry), 'league_adjusted': regression_metrics(actual, adjusted)}
        for idx, (_, row) in enumerate(te.iterrows()):
            rows.append({'player': row.player, 'player_url': row.player_url, 'season': row.season_tgt,
                'target': target, 'actual': actual[idx], 'predicted': pred[idx], 'error': abs(actual[idx]-pred[idx]),
                'carry_forward': carry[idx], 'league_adjusted': adjusted[idx], 'model': 'transfer_candidate'})
    return models, metrics, rows


def evaluate(cfg=None):
    cfg = cfg or load_config()
    options = cfg.get('evaluation', {})
    data_path = PROJECT_ROOT / options.get('transfer_data', 'data_T5/cross_league_transfers_2018_2024.csv')
    raw = data_path.read_bytes()
    df = prepare_transfers(pd.read_csv(data_path))
    years = sorted(df.year_tgt.unique())
    holdout_count = int(options.get('holdout_seasons', 2))
    if not 1 <= holdout_count < len(years):
        raise ValueError('Holdout seasons must leave at least one training season')
    holdout_years = years[-holdout_count:]
    if len(years) < 3:
        raise ValueError('At least three target seasons are required')
    minimum = int(options.get('min_train_pairs', 50))
    report = {'protocol': 'chronological_player_disjoint_v1', 'serving_model_validated': False,
              'data_sha256': hashlib.sha256(raw).hexdigest(),
              'random_state': 42, 'configuration': options,
              'package_versions': {name: version(name) for name in ['scikit-learn', 'pandas', 'numpy']},
              'features': NUMERIC + CATEGORICAL,
              'limitations': ['Annual season boundaries approximate decision dates; exact transfer timestamps unavailable.',
                             'Evaluation is conditional on inclusion in the transfer-pair dataset; low-minute failures may be missing.',
                             'Candidate models differ from current serving models; do not use these metrics to certify serving predictions.'],
              'folds': []}
    predictions = []
    strengths = cfg['league_strength']
    for year in holdout_years:
        train, test = chronological_split(df, year)
        if len(train) < minimum or test.empty:
            raise ValueError(f'Insufficient chronological data for {year}: train={len(train)}, test={len(test)}')
        fold = {'test_season': f'{year}-{year + 1}', 'train_pairs': len(train), 'test_pairs': len(test),
                'latest_training_target_year': int(train.year_tgt.max()), 'player_overlap': 0,
                'regression': {}, 'classification': {}}
        if len(test) < int(options.get('min_test_pairs', 30)):
            fold['status'] = 'insufficient_test_pairs'
            report['folds'].append(fold)
            continue
        _, fold['regression'], rows = evaluate_regression_fold(train, test, cfg, minimum)
        predictions.extend(rows)
        def labeled(frame):
            frame = frame.dropna(subset=['xg_p90_src', 'xg_p90_tgt', 'goals_p90_src', 'goals_p90_tgt', 'minutes_src', 'minutes_tgt']).copy()
            xg_ratio = frame.xg_p90_tgt / (frame.xg_p90_src + .05)
            minutes_ratio = frame.minutes_tgt / (frame.minutes_src + 100)
            frame['adaptation'] = (((xg_ratio >= .7) | (frame.goals_p90_tgt >= .7 * frame.goals_p90_src)) & (minutes_ratio >= .5)).astype(int)
            frame['risk'] = ((xg_ratio < .45) & (minutes_ratio < .65)).astype(int)
            return frame
        tr, te = labeled(train), labeled(test)
        for label in ['adaptation', 'risk']:
            if len(tr) < minimum or te.empty or tr[label].nunique() < 2:
                fold['classification'][label] = {'status': 'insufficient_data'}
                continue
            model = build_model(True).fit(tr, tr[label])
            probability = model.predict_proba(te)[:, 1]
            fold['classification'][label] = {
                'n': len(te), 'positive_count': int(te[label].sum()),
                'roc_auc': float(roc_auc_score(te[label], probability)) if te[label].nunique() == 2 else None,
                'brier': float(brier_score_loss(te[label], probability)),
                'prevalence_baseline_brier': float(brier_score_loss(te[label], np.full(len(te), tr[label].mean())))}
        report['folds'].append(fold)
    out = resolve_path(cfg, 'evaluation')
    (out / 'metrics.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    pd.DataFrame(predictions).to_csv(out / 'backtest_report.csv', index=False)
    return report


if __name__ == '__main__':
    print(json.dumps(evaluate(), indent=2))
