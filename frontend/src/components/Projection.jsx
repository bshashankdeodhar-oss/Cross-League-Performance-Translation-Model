import { useEffect, useState } from 'react';
import { ArrowRight, Check, Printer, X } from 'lucide-react';
import { fetchTeams, predictTransfer } from '../api/client';
import { formatApiError, seasonName } from '../api/predictionUtils';
import { Shirt } from './Graphics';

const metrics = [
  ['goals_p90', 'Goals'],
  ['assists_p90', 'Assists'],
  ['xg_p90', 'Expected goals'],
  ['prog_passes_p90', 'Progressive passes'],
];
const leagues = ['Premier League', 'La Liga', 'Bundesliga', 'Serie A', 'Ligue 1'];
const number = value => Number.isFinite(value) ? value.toFixed(2) : '—';

export function Comparison({ result, profile }) {
  const source = result?.source_metrics || profile || {};
  return <div className="comparison">
    <div className="card-title"><h2>{result ? 'Performance projection' : 'Source performance'}</h2>
      {result && <button className="quiet no-print" onClick={() => window.print()}><Printer/> Print</button>}
    </div>
    <p className="route">{result ? <>{result.source_team} <ArrowRight/> {result.target_team || result.target_league}</> :
      <>{profile.team} · {seasonName(profile.season)}</>}</p>
    <table>
      <thead><tr><th>Per 90 min</th><th>Source</th>{result && <th>Projected</th>}</tr></thead>
      <tbody>{metrics.map(([key, label]) => {
        const observed = source[key];
        const projection = result?.['projected_'+key];
        const scale = Math.max(observed || 0, projection || 0, .001);
        return <tr key={key}><th scope="row">{label}
          {result && <div className="bars" aria-hidden="true">
            <div style={{ width: ((observed || 0)/scale*100)+'%' }}/>
            <div style={{ width: ((projection || 0)/scale*100)+'%' }}/>
          </div>}
        </th><td>{number(observed)}</td>{result && <td>{number(projection)}</td>}</tr>;
      })}</tbody>
    </table>
    {result ? <>
      <small className="saved"><Check/> Saved to club history</small>
      <small>Each bar compares one metric. A dash means the source value is missing. Estimates use historical transfers and exclude club-specific effects.</small>
      <details><summary>Model details</summary>
        <p>Source season {seasonName(result.source_season)}{result.source_minutes ? ' · '+result.source_minutes.toLocaleString('en-US')+' min' : ''}</p>
        <p>Release {result.model_release_id}</p>
        <ul>{result.warnings?.map(text => <li key={text}>{text}</li>)}</ul>
      </details>
    </> : <small>Choose another league to compare projected rates with this season. A dash means the source value is missing.</small>}
  </div>;
}

export function Projection({ player, clear, onSaved, onBusy }) {
  const [season, setSeason] = useState(player.season);
  const [league, setLeague] = useState('');
  const [club, setClub] = useState('');
  const [teams, setTeams] = useState([]);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const profile = player.seasons.find(row => row.season === season);
  useEffect(() => {
    if (!league) return;
    let current = true;
    fetchTeams(league).then(rows => {
      if (current) setTeams(rows.map(r => r.team).sort((a,b) => a.localeCompare(b)));
    }).catch(() => { if (current) setTeams([]); });
    return () => { current = false; };
  }, [league]);
  function reset() { setResult(null); setError(''); }
  async function project(e) {
    e.preventDefault();
    if (!league || busy) return;
    reset();
    setBusy(true);
    onBusy(true);
    try {
      const response = await predictTransfer({ player: player.player, source_league: player.league,
        source_season: season, target_league: league, target_team: club || undefined });
      setResult(response);
      onSaved();
      if (window.matchMedia('(max-width: 760px)').matches) {
        requestAnimationFrame(() => document.getElementById('output')?.scrollIntoView({block: 'start'}));
      }
    } catch (err) {
      setError(err.response ? formatApiError(err) : 'Connection lost. Check club history before trying again.');
    } finally { setBusy(false); onBusy(false); }
  }
  return <section className="planner">
    <form className="card config" onSubmit={project}>
      <div className="card-title">
        <div className="identity"><Shirt team={profile.team}/><div><h2>{player.player}</h2>
          <small>{profile.position} · {player.league}</small></div></div>
        <button className="icon no-print" aria-label="Close player" type="button" onClick={clear} disabled={busy}><X/></button>
      </div>
      <fieldset disabled={busy}>
        <label htmlFor="season">Source season <span>{profile.minutes.toLocaleString('en-US')} minutes</span></label>
        <select id="season" value={season} onChange={e => {reset();setSeason(e.target.value);}}>
          {player.seasons.map(row => <option key={row.season} value={row.season}>
            {seasonName(row.season)} · {row.team}
          </option>)}
        </select>
        <label htmlFor="destination">Destination league</label>
        <select id="destination" value={league} required onChange={e => {
          reset();setLeague(e.target.value);setClub('');setTeams(null);
        }}>
          <option disabled value="">Select a league</option>
          {leagues.filter(name => name !== player.league).map(name => <option key={name}>{name}</option>)}
        </select>
        {league && <><label htmlFor="club">Destination club <span>Optional</span></label>
          <select id="club" value={club} disabled={!teams?.length} onChange={e => {reset();setClub(e.target.value);}}>
            <option value="">{!teams ? 'Loading clubs…' : teams.length ? 'League only' : 'Club list unavailable'}</option>
            {teams?.map(team => <option key={team}>{team}</option>)}
          </select>
          <small>Club names label the report. Only the league affects the estimate.</small></>}
        {error && <p role="alert">{error}</p>}
        <button className="primary no-print" disabled={!league || Boolean(result)}>{busy ? 'Calculating…' :
          result ? 'Projection saved' : 'Run projection'}{result ? <Check/> : <ArrowRight/>}</button>
      </fieldset>
    </form>
    <div id="output" className="card" aria-live="polite" aria-busy={busy}><Comparison profile={profile} result={result}/></div>
  </section>;
}
