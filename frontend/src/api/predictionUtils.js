import { TEAM_LEAGUE_MAP } from '../data/teamCrestMap.js';

export function seasonName(season) {
  return season ? season.slice(0, 4) + '/' + season.slice(-2) : '—';
}

// Offline club choices use the bundled dataset mapping; strength is unknown.
export const getOfflineTeams = (league) => Object.entries(TEAM_LEAGUE_MAP)
  .filter(([, teamLeague]) => teamLeague === league)
  .map(([team]) => ({ team, league, team_strength_ratio: null }));

export const formatApiError = (error) => {
  const detail = error?.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail.map((issue) => {
      const field = issue.loc?.filter((part) => part !== 'body').join('.') || 'Request';
      return `${field}: ${issue.msg || 'Invalid value'}`;
    }).join('; ');
  }
  return `Request rejected (HTTP ${error?.response?.status || 'unknown'}).`;
};
