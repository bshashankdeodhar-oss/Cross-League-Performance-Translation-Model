"""Versioned, fail-closed serving of retrospectively qualified transfer models."""
import hashlib
import json
import os
from importlib.metadata import version
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from src.models.evaluate import (TARGETS, NUMERIC, CATEGORICAL, build_model,
                                 prepare_transfers, chronological_split, regression_metrics, evaluate_regression_fold, predict_regressor, parse_ages)
from src.utils import PROJECT_ROOT, load_config, resolve_path

PRIMARY = 'goals_p90'
MIN_SOURCE_MINUTES = 600
POLICY = {'min_test_pairs': 100, 'min_train_pairs': 50,
          'primary_min_mae_improvement': .05, 'target_min_mae_improvement': 0.0}


def implementation_fingerprint():
    paths = [Path(__file__), Path(__file__).with_name('evaluate.py')]
    # Git can check these sources out with CRLF on Windows and LF on Linux.
    return {path.name: hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest() for path in paths}


def eligible_profiles(profiles):
    """Use whole seasons only. Resolve ambiguity before discarding short spells."""
    names = profiles.player.str.strip().str.casefold()
    unique_identity = profiles.groupby(names).player_url.transform('nunique') == 1
    unique_team = profiles.groupby([names, 'league', 'season']).player.transform('size') == 1
    return profiles[unique_identity & unique_team & profiles.minutes.ge(MIN_SOURCE_MINUTES)]


def predict_frame(bundle, frame):
    """Identical transformations and clipping for qualification and API serving."""
    return {target: predict_regressor(model, frame) for target, model in bundle['models'].items()}


def qualify(metrics, policy=POLICY):
    supported = []
    for target, value in metrics.items():
        if value.get('n', 0) < policy['min_test_pairs']:
            continue
        threshold = policy['primary_min_mae_improvement'] if target == PRIMARY else policy['target_min_mae_improvement']
        best_baseline = min(value['carry_forward']['mae'], value['league_adjusted']['mae'])
        if best_baseline > 0 and value['candidate']['mae'] < best_baseline * (1 - threshold):
            supported.append(target)
    if PRIMARY not in supported:
        raise ValueError('Promotion rejected: primary goals forecast did not pass the baseline/sample gate')
    return supported


def promote(cfg=None):
    cfg = cfg or load_config()
    source = PROJECT_ROOT / cfg['evaluation']['transfer_data']
    raw = source.read_bytes()
    transfers = prepare_transfers(pd.read_csv(source))
    # Latest adequately populated season; sparse later seasons are disclosed, never pooled.
    counts = transfers.groupby('year_tgt').size()
    eligible = counts[counts >= POLICY['min_test_pairs']]
    if eligible.empty:
        raise ValueError('No sufficiently populated holdout season')
    year = int(eligible.index.max())
    train, test = chronological_split(transfers, year)
    models, metrics, _ = evaluate_regression_fold(train, test, cfg, POLICY['min_train_pairs'])
    supported = qualify(metrics)
    bundle = {'models': {key: models[key] for key in supported}}
    profiles_path = PROJECT_ROOT / cfg.get('serving', {}).get('profile_data', 'data_T5/big5_player_master_2018_2024.csv')
    profile_raw = profiles_path.read_bytes()
    profiles = pd.read_csv(profiles_path, low_memory=False)
    required = ['player', 'player_url', 'team', 'league', 'season', 'position', 'age', 'minutes']
    required += [key.removesuffix('_src') for key in NUMERIC if key not in ['age_src', 'minutes_src']]
    if set(required) - set(profiles):
        raise ValueError('Dated source profiles are missing required columns')
    bundle['profiles'] = profiles[required].copy()
    bundle['league_strength'] = cfg['league_strength']
    report = {'protocol': 'frozen_transfer_release_v1', 'scope': 'retrospective_limited_pilot',
              'policy': POLICY, 'test_season': f'{year}-{year+1}', 'test_pairs': len(test),
              'train_pairs': len(train), 'latest_training_target_year': int(train.year_tgt.max()),
              'player_overlap': len(set(train.player_url) & set(test.player_url)),
              'supported_targets': supported, 'metrics': metrics,
              'later_seasons': {str(y): int(n) for y, n in counts.items() if y > year},
              'data_sha256': hashlib.sha256(raw).hexdigest(),
              'profiles_sha256': hashlib.sha256(profile_raw).hexdigest(),
              'package_versions': {name: version(name) for name in ['scikit-learn', 'pandas', 'numpy']},
              'implementation_sha256': implementation_fingerprint(),
              'limitations': ['Previously inspected evaluation window; not prospective validation.',
                             'No calibrated risk probabilities, playing-time forecast, tactical effects, or prediction intervals.',
                             'Source dataset may omit low-minute failures; season dates approximate information availability.',
                             'Aggregate qualification does not establish reliability for individual roles or league pairs.']}
    report['created_at'] = datetime.now(timezone.utc).isoformat()
    bundle['report'] = report
    # A new release directory never overwrites an existing release. Pointer changes last.
    root = resolve_path(cfg, 'models') / 'releases'
    root.mkdir(parents=True, exist_ok=True)
    import uuid
    release_id = 'transfer-' + uuid.uuid4().hex
    directory = root / release_id
    directory.mkdir()
    bundle['release_id'] = release_id
    artifact = directory / 'bundle.joblib'
    joblib.dump(bundle, artifact)
    restored = joblib.load(artifact)  # Only locally produced trusted artifacts are loaded.
    before, after = predict_frame(bundle, test), predict_frame(restored, test)
    for key in supported:
        np.testing.assert_array_equal(before[key], after[key])
    # Re-measure the actual serialized artifact and reject any serialization drift.
    report['serialized_artifact_metrics'] = {}
    for key in supported:
        te = test.dropna(subset=[f'{key}_tgt', f'{key}_src'])
        measured = regression_metrics(te[f'{key}_tgt'], predict_frame(restored, te)[key])
        if measured != metrics[key]['candidate']:
            raise ValueError('Serialized artifact qualification changed')
        report['serialized_artifact_metrics'][key] = measured
    adapter_matches, adapter_skips = 0, 0
    accepted_positions = []
    rejection_reasons = {}
    for index, (_, row) in enumerate(test.iterrows()):
        try:
            forecast = predict_from_bundle(restored, row.player, row.league_src, row.league_tgt,
                                           source_season=row.season_src)
        except ValueError as error:
            reason = str(error)
            rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1
            adapter_skips += 1
            continue
        for key in supported:
            if not np.isclose(forecast[f'projected_{key}'], after[key][index], rtol=0, atol=1e-10):
                raise ValueError('Serving source adapter differs from held-out evaluation features')
        adapter_matches += 1
        accepted_positions.append(index)
    if adapter_matches < POLICY['min_test_pairs']:
        raise ValueError('Not enough held-out cases passed the serving source adapter')
    serving_test = test.iloc[accepted_positions]
    serving_metrics = {}
    for key in supported:
        valid = serving_test[f'{key}_tgt'].notna() & serving_test[f'{key}_src'].notna()
        frame = serving_test[valid]
        predictions = after[key][np.array(accepted_positions)][valid.to_numpy()]
        carry = frame[f'{key}_src']
        ratio = frame.league_src.map(cfg['league_strength']) / frame.league_tgt.map(cfg['league_strength'])
        serving_metrics[key] = {'n': len(frame), 'candidate': regression_metrics(frame[f'{key}_tgt'], predictions),
                                'carry_forward': regression_metrics(frame[f'{key}_tgt'], carry),
                                'league_adjusted': regression_metrics(frame[f'{key}_tgt'], carry * ratio)}
    if set(qualify(serving_metrics)) != set(supported):
        raise ValueError('Serving-supported subset did not pass every promoted target gate')
    report['serving_metrics'] = serving_metrics
    report['source_profile_rejection_reasons'] = rejection_reasons
    report['serving_adapter_parity_cases'] = adapter_matches
    report['serving_adapter_rejected_cases'] = adapter_skips
    report['serialization_parity'] = True
    report['artifact_sha256'] = hashlib.sha256(artifact.read_bytes()).hexdigest()
    report['release_id'] = release_id
    validation_path = directory / 'validation.json'
    validation_path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    pointer = {'release_id': release_id, 'artifact_sha256': report['artifact_sha256'],
               'validation_sha256': hashlib.sha256(validation_path.read_bytes()).hexdigest()}
    pending = root / f'{release_id}.pending'
    pending.write_text(json.dumps(pointer), encoding='utf-8')
    os.replace(pending, root / 'active.json')
    return report


def load_active(cfg=None):
    cfg = cfg or load_config()
    root = resolve_path(cfg, 'models') / 'releases'
    try:
        pointer = json.loads((root / 'active.json').read_text(encoding='utf-8'))
        release = pointer['release_id']
        if not isinstance(release, str) or not release.startswith('transfer-') or not release[9:].isalnum():
            raise ValueError('Invalid release identifier')
        artifact = root / release / 'bundle.joblib'
        if hashlib.sha256(artifact.read_bytes()).hexdigest() != pointer['artifact_sha256']:
            raise ValueError('Active release integrity check failed')
        validation = root / release / 'validation.json'
        if hashlib.sha256(validation.read_bytes()).hexdigest() != pointer['validation_sha256']:
            raise ValueError('Release validation manifest integrity check failed')
        report = json.loads(validation.read_text(encoding='utf-8'))
        if report['artifact_sha256'] != pointer['artifact_sha256'] or report['release_id'] != release:
            raise ValueError('Release manifest does not match the artifact')
        bundle = joblib.load(artifact)
        if set(bundle['models']) != set(report['supported_targets']):
            raise ValueError('Release output contract differs from validation')
        bundle['report'] = report
        if bundle['report'].get('implementation_sha256') != implementation_fingerprint():
            raise ValueError('Serving implementation differs from the qualified release')
        if bundle['report']['package_versions'] != {name: version(name) for name in ['scikit-learn', 'pandas', 'numpy']}:
            raise ValueError('Serving package versions differ from the qualified release')
        if bundle['release_id'] != release:
            raise ValueError('Release identifier mismatch')
        return bundle
    except (OSError, KeyError, ValueError) as error:
        raise FileNotFoundError('No usable qualified serving release; run python -m src.models.release') from error


def predict_player(player_name, source_league, target_league, target_team=None, cfg=None, source_season=None):
    bundle = load_active(cfg)
    return predict_from_bundle(bundle, player_name, source_league, target_league, target_team, source_season)


def predict_from_bundle(bundle, player_name, source_league, target_league, target_team=None, source_season=None):
    strengths = bundle['league_strength']
    def canonical(value):
        matches = [key for key in strengths if key.casefold() == value.strip().casefold()]
        if not matches:
            raise ValueError(f'Unsupported league: {value}')
        return matches[0]
    target = canonical(target_league)
    profiles = bundle['profiles']
    rows = profiles[profiles.player.str.casefold() == player_name.strip().casefold()]
    if rows.empty:
        raise ValueError(f"Player '{player_name}' was not found in the dated source dataset")
    if rows.player_url.nunique() != 1:
        raise ValueError('Ambiguous player identity; cannot select a profile safely')
    if source_league:
        source = canonical(source_league)
        rows = rows[rows.league == source]
    if source_season:
        rows = rows[rows.season == source_season]
    if rows.empty:
        raise ValueError('No player profile matches the requested source league/season')
    # Never substitute another year for an explicit request, including in evaluation.
    eligible = eligible_profiles(rows)
    if eligible.empty:
        if rows.duplicated(['league', 'season']).any():
            raise ValueError('Ambiguous player-season profile; multiple team records require review')
        raise ValueError(f'No matching season has at least {MIN_SOURCE_MINUTES} minutes. Choose another season or league.')
    latest = eligible.season.max()
    rows = eligible[eligible.season == latest]
    if len(rows) != 1:
        raise ValueError('Multiple source leagues match this season. Select a source league.')
    row = rows.iloc[0]
    source = row.league
    if source == target:
        raise ValueError('This release supports cross-league forecasts only')
    team = None
    if target_team:
        teams = profiles[profiles.league == target].team.dropna().unique()
        matches = [name for name in teams if name.casefold() == target_team.strip().casefold()]
        if len(matches) != 1:
            raise ValueError('Destination club does not match the requested league in the source snapshot')
        team = matches[0]
    frame = pd.DataFrame([{**{col: row.get(col.removesuffix('_src'), np.nan) for col in NUMERIC},
                           'position': row.position, 'league_src': source, 'league_tgt': target}])
    # Reuse exactly the same age parsing/numeric validation as the evaluation loader.
    frame['age_src'] = parse_ages(frame['age_src'])
    for col in NUMERIC:
        frame[col] = pd.to_numeric(frame[col], errors='raise')
        if np.isinf(frame[col].dropna()).any() or (frame[col].dropna() < 0).any():
            raise ValueError(f'Invalid source metric: {col}')
    forecast = predict_frame(bundle, frame)
    result = {f'projected_{key}': None for key in TARGETS}
    result.update({f'projected_{key}': float(value[0]) for key, value in forecast.items()})
    observed = {key: float(row[key]) if pd.notna(row[key]) else None for key in forecast}
    return {**result, 'player': row.player, 'player_url': row.player_url, 'source_league': source,
            'source_minutes': int(row.minutes), 'source_metrics': observed,
            'source_team': row.team, 'source_season': row.season, 'target_league': target, 'target_team': team,
            'source_lsc': strengths[source], 'target_lsc': strengths[target],
            'target_team_strength_ratio': None, 'position': row.position,
            'ci_low_goals': None, 'ci_high_goals': None, 'minutes_expectation': None,
            'adaptation_score_pct': None, 'risk_score_pct': None, 'top_5_factors': [], 'tactical_fit': None,
            'model_release_id': bundle['release_id'], 'validation_scope': bundle['report']['scope'],
            'supported_targets': list(forecast),
            'warnings': bundle['report']['limitations'] + ['Destination club is descriptive only; no validated club-specific effect.']}


if __name__ == '__main__':
    print(json.dumps(promote(), indent=2))
