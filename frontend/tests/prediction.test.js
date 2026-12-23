import test from 'node:test';
import assert from 'node:assert/strict';
import { formatApiError, getOfflineTeams } from '../src/api/predictionUtils.js';

test('offline clubs belong to the selected league and do not invent strength', () => {
  for (const league of ['Premier League', 'La Liga', 'Bundesliga', 'Serie A', 'Ligue 1']) {
    const teams = getOfflineTeams(league);
    assert.ok(teams.length > 0);
    assert.ok(teams.every((team) => team.league === league && team.team_strength_ratio === null));
  }
  assert.ok(getOfflineTeams('La Liga').some((team) => team.team === 'Real Madrid'));
  assert.ok(!getOfflineTeams('La Liga').some((team) => team.team === 'Arsenal'));
  assert.deepEqual(getOfflineTeams('Unknown'), []);
});

test('API errors render validation arrays as readable text', () => {
  assert.equal(formatApiError({ response: { status: 422, data: { detail: [
    { loc: ['body', 'player'], msg: 'Field required' },
    { loc: ['body', 'target_league'], msg: 'Invalid league' },
  ] } } }), 'player: Field required; target_league: Invalid league');
  assert.equal(formatApiError({ response: { status: 400, data: { detail: 'Unknown player' } } }), 'Unknown player');
  assert.equal(formatApiError({ response: { status: 401 } }), 'Request rejected (HTTP 401).');
});

const storage = new Map();
globalThis.localStorage = {
  getItem: (key) => storage.get(key) ?? null,
  setItem: (key, value) => storage.set(key, value),
  removeItem: (key) => storage.delete(key),
};
const { apiClient, setAccessToken, fetchLeagues, fetchTeams } = await import('../src/api/client.js');

apiClient.defaults.demoAutoLogin = true;

test('concurrent protected requests wait for one shared login', async () => {
  setAccessToken(null);
  let loginCount = 0;
  apiClient.defaults.adapter = async (config) => {
    if (config.url === '/auth/login') {
      loginCount++;
      await new Promise((resolve) => setTimeout(resolve, 10));
      return { data: { access_token: 'test-token' }, status: 200, headers: {}, config };
    }
    assert.equal(config.headers.Authorization, 'Bearer test-token');
    return { data: [], status: 200, headers: {}, config };
  };
  await Promise.all([fetchLeagues(), fetchTeams('La Liga'), fetchLeagues()]);
  assert.equal(loginCount, 1);
});

test('failed login blocks protected calls and permits a later retry', async () => {
  setAccessToken(null);
  let loginCount = 0;
  apiClient.defaults.adapter = async (config) => {
    assert.equal(config.url, '/auth/login');
    loginCount++;
    throw new Error('Backend unavailable');
  };
  await assert.rejects(fetchLeagues(), /Backend unavailable/);
  await assert.rejects(fetchTeams(), /Backend unavailable/);
  assert.equal(loginCount, 2);
});

test('existing sign-in is preserved without a demo login', async () => {
  setAccessToken('signed-in-token');
  apiClient.defaults.adapter = async (config) => {
    assert.equal(config.url, '/leagues');
    assert.equal(config.headers.Authorization, 'Bearer signed-in-token');
    return { data: {}, status: 200, headers: {}, config };
  };
  await fetchLeagues();
  assert.equal(storage.get('clptm_token'), 'signed-in-token');
  setAccessToken(null);
  assert.equal(storage.has('clptm_token'), false);
});

test('production requests do not silently authenticate as demo users', async () => {
  setAccessToken(null);
  apiClient.defaults.demoAutoLogin = false;
  apiClient.defaults.adapter = async (config) => {
    assert.equal(config.url, '/leagues');
    assert.equal(config.headers.Authorization, undefined);
    return { data: {}, status: 200, headers: {}, config };
  };
  await fetchLeagues();
});

test('prediction client forwards the selected historical source season', async () => {
  const { predictTransfer } = await import('../src/api/client.js');
  setAccessToken('named-account');
  apiClient.defaults.adapter = async (config) => {
    assert.equal(config.url, '/predict');
    const payload = JSON.parse(config.data);
    assert.equal(payload.source_season, '2023-2024');
    assert.equal(payload.target_team, 'Manchester City');
    return { data: { model_release_id: 'transfer-test', source_season: payload.source_season }, status: 200, headers: {}, config };
  };
  const result = await predictTransfer({ player: 'Florian Wirtz', source_league: 'Bundesliga',
    target_league: 'Premier League', target_team: 'Manchester City', source_season: '2023-2024' });
  assert.equal(result.source_season, '2023-2024');
});
