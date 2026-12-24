import { useEffect, useRef, useState } from 'react';
import { ArrowRight, BookOpen, ChevronRight, History, X } from 'lucide-react';
import { fetchPredictionHistory, fetchSystemInfo } from './api/client';
import { Leaders, PlayerSearch } from './components/PlayerSearch';
import { seasonName } from './api/predictionUtils';
import { Projection, Comparison } from './components/Projection';
import { Shirt } from './components/Graphics';

function Dialog({ title, close, children }) {
  const ref = useRef(null);
  useEffect(() => {
    const modal = ref.current;
    modal.showModal();
    return () => modal.close();
  }, []);
  return <dialog ref={ref} aria-label={title} onCancel={close}
    onClick={e => { if (e.target === e.currentTarget) close(); }}>
    <div className="dialog-body">
      <div className="card-title"><h2>{title}</h2>
        <button className="icon no-print" aria-label="Close dialog" onClick={close}><X/></button>
      </div>{children}
    </div>
  </dialog>;
}

function Method() {
  const [report, setReport] = useState(null);
  useEffect(() => {
    let active = true;
    fetchSystemInfo().then(data => { if (active) setReport(data.serving_release); })
      .catch(() => { if (active) setReport({}); });
    return () => { active = false; };
  }, []);
  const goals = report?.serving_metrics?.goals_p90;
  return <div className="method">
    <h3>Which players can I find?</h3>
    <p>Search covers the Premier League, La Liga, Bundesliga, Serie A and Ligue 1. We show the latest eligible season in each league. Pick an earlier one from the source menu.</p>
    <p>Each season needs at least 600 minutes and a single team record in that league. We exclude ambiguous identities and incomplete profiles. The latest usable season in this dataset is 2024/25.</p>
    <h3>How do I read the results?</h3>
    <p>Each rate is per 90 minutes played. Expected goals measure the quality of shots. Progressive passes move the ball substantially closer to goal. A destination club is a label for your report.</p>
    <h3>How reliable are these estimates?</h3>
    {!report ? <p>Loading validation results…</p> : goals ?
      <p>Across {goals.n} eligible transfers in {seasonName(report.test_season)}, the average absolute error was <b>{goals.candidate.mae.toFixed(3)}</b> goals per 90, compared with {goals.carry_forward.mae.toFixed(3)} when carrying the original rate forward and {goals.league_adjusted.mae.toFixed(3)} with a league adjustment.</p> :
      <p>Model validation data is unavailable.</p>}
    <p>These historical tests do not establish accuracy for a particular player, position or league pair. The model does not forecast playing time, tactical fit or injury risk.</p>
  </div>;
}

function Recent({ revision }) {
  const [rows, setRows] = useState(null);
  const [saved, setSaved] = useState(null);
  const [more, setMore] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let current = true;
    fetchPredictionHistory(50).then(data => {
      if (current) { setRows(data); setFailed(false); }
    }).catch(() => { if (current) setFailed(true); });
    return () => { current = false; };
  }, [revision, attempt]);
  return <section className="recent">
    <div className="section-title"><h2>Recent projections</h2>
      {rows?.length > 4 && <button className="quiet" onClick={() => setMore(!more)}>{more ? 'Show fewer' : 'View all ('+rows.length+')'}</button>}
    </div>
    {failed && <p role="alert">History unavailable. <button className="quiet" onClick={() => setAttempt(attempt+1)}>Retry</button></p>}
    {!rows && !failed && <p role="status">Loading club history…</p>}
    {rows?.length === 0 && <div className="empty card"><History/>Your club’s saved projections will appear here.</div>}
    {!!rows?.length && <div className="card recent-list">
      {rows.slice(0, more ? rows.length : 4).map(row => {
        const result = row.forecast;
        return <button key={row.prediction_id} className="record" disabled={!result} onClick={() => setSaved(result)}>
          <span className="identity"><Shirt team={result?.source_team}/><span>
            <b>{row.player}</b><small>{result?.source_team || 'Archive'} · {seasonName(row.source_season)}</small>
          </span></span>
          <span className="route"><ArrowRight/><span>{result?.target_team || row.target_league}
            {result?.target_team && <small>{row.target_league}</small>}</span></span>
          <span className="rate"><b>{row.projected_goals_p90?.toFixed(2) ?? '—'}</b> goals / 90</span>
          <span className="date">{row.created_at && new Date(row.created_at+'Z').toLocaleDateString('en-GB',{day:'numeric', month:'short', year:'numeric'})}</span>
          {result ? <ChevronRight aria-label="View report"/> : <small>Legacy</small>}
        </button>;
      })}
    </div>}
    {saved && <Dialog title={saved.player} close={() => setSaved(null)}>
      <p>{saved.source_league} · {seasonName(saved.source_season)} → {saved.target_league}</p>
      <Comparison result={saved}/>
    </Dialog>}
  </section>;
}

export function App() {
  const [player, setPlayer] = useState(null);
  const [revision, setRevision] = useState(0);
  const [method, setMethod] = useState(false);
  const [busy, setBusy] = useState(false);
  return <main className="wrap workspace">
    <div inert={busy}><PlayerSearch choose={setPlayer}/></div>
    {player ? <Projection key={player.player+player.league} player={player}
      clear={() => setPlayer(null)} onSaved={() => setRevision(n => n+1)} onBusy={setBusy}/> :
      <Leaders choose={setPlayer}/>}
    <Recent revision={revision}/>
    <footer><button className="quiet" onClick={() => setMethod(true)}><BookOpen/>How projections work</button>
      <span>Historical data · 2017/18 – 2024/25</span>
    </footer>
    {method && <Dialog title="How projections work" close={() => setMethod(false)}><Method/></Dialog>}
  </main>;
}

export default App;
