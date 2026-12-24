"""Search the qualified snapshot, keeping minutes, team and metrics in one season."""
import unicodedata
from threading import Lock

from src.models.evaluate import parse_ages
from src.models.release import eligible_profiles, load_active

_lock = Lock()
_cached = (None, ())


def search_key(value):
    text = unicodedata.normalize('NFKD', value.casefold().translate(str.maketrans('øłđ', 'old')))
    return ''.join(c for c in text if c.isalnum())


def _catalog(cfg):
    global _cached
    # Check the active pointer and artifact integrity even when reusing a search index.
    bundle = load_active(cfg)
    with _lock:
        if _cached[0] == bundle['release_id']:
            return _cached[1]
        rows = eligible_profiles(bundle['profiles']).sort_values(['season', 'minutes'], ascending=False)
        rows['age'] = parse_ages(rows.age).round(2)
        columns = ['player', 'league', 'team', 'season', 'position', 'age', 'minutes',
                   'goals_p90', 'assists_p90', 'xg_p90', 'prog_passes_p90']
        profiles = rows[columns].astype(object)
        grouped = {}
        for row in profiles.where(profiles.notna(), None).to_dict('records'):
            player, league = row.pop('player'), row.pop('league')
            grouped.setdefault((player, league), []).append(row)
        index = [(search_key(name), name, league, seasons) for (name, league), seasons in grouped.items()]
        _cached = bundle['release_id'], index
        return index


def search_profiles(cfg, search, league, limit, leaders=False):
    key = search_key(search or '')
    if search and search.strip() and not key:
        return []
    hits = [entry for entry in _catalog(cfg)
            if (not league or entry[2] == league) and key in entry[0]]
    if leaders and hits:
        season = hits[0][3][0]['season']
        hits = [item for item in hits if item[3][0]['season'] == season
                and item[3][0]['minutes'] >= 1800 and item[3][0]['goals_p90'] is not None]
        hits.sort(key=lambda item: -item[3][0]['goals_p90'])
    elif key:
        # Prefer Saka over a substring in Wan-Bissaka.
        hits.sort(key=lambda item: (item[0] != key, key not in map(search_key, item[1].split()),
                                    not item[0].startswith(key)))
    return [dict(player=name, league=source, seasons=seasons, **seasons[0])
            for _, name, source, seasons in hits[:limit]]
