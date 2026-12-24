import { useEffect, useRef, useState } from 'react';
import { ArrowUpRight, Search, X } from 'lucide-react';
import { searchPlayers } from '../api/client';
import { Pitch, Shirt } from './Graphics';

import { seasonName } from '../api/predictionUtils';

export function PlayerSearch({ choose }) {
  const [term, setTerm] = useState('');
  const [open, setOpen] = useState(false);
  const [matches, setMatches] = useState(null);
  const [active, setActive] = useState(0);
  const [failed, setFailed] = useState(false);
  const input = useRef(null);
  const box = useRef(null);
  const query = term.trim();
  const visible = open && query.length > 0;
  useEffect(() => {
    if (!visible) return;
    let alive = true;
    const timer = setTimeout(() => {
      searchPlayers(query).then(data => { if (alive) setMatches(data); })
        .catch(() => { if (alive) setFailed(true); });
    }, 180);
    return () => { alive = false; clearTimeout(timer); };
  }, [query, visible]);

  function update(value) {
    if (value.trim() !== query) {
      setMatches(null);
      setActive(0);
      setFailed(false);
    }
    setTerm(value);
    setOpen(true);
  }
  function select(player) {
    setTerm('');
    setOpen(false);
    setMatches(null);
    setActive(0);
    input.current.blur();
    choose(player);
  }
  function keys(e) {
    if (e.key === 'Escape') { setOpen(false); return; }
    if (!visible) { if (e.key === 'ArrowDown') setOpen(true); return; }
    if (!matches?.length) return;
    if (e.key === 'Enter') { e.preventDefault(); select(matches[active]); }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const index = (active + (e.key === 'ArrowUp' ? -1 : 1) + matches.length) % matches.length;
      setActive(index);
      box.current.children[index].scrollIntoView({ block: 'nearest' });
    }
  }
  return <section className="hero">
    <div className="scene"><Pitch/><div className="fade"/></div>
    <div className="hero-inner">
      <h1>Transfer projections</h1>
      <p>Compare a player’s output across Europe’s top five leagues.</p>
      <div className="search" onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false); }}>
        <Search/>
        <input ref={input} role="combobox" placeholder="Search for a player…" aria-label="Search for a player"
          aria-autocomplete="list" aria-expanded={visible} aria-controls={visible ? 'matches' : undefined}
          aria-activedescendant={visible && matches?.[active] ? 'match-'+active : undefined}
          autoComplete="off" maxLength={255} onFocus={() => {setOpen(true); setFailed(false);}}
          onClick={() => setOpen(true)} onKeyDown={keys} value={term} onChange={e => update(e.target.value)}/>
        {term && <button className="icon" aria-label="Clear search" onClick={() => {update(''); input.current.focus();}}><X/></button>}
        {visible && <div className="matches" id="matches" ref={box} role="listbox" aria-label="Eligible source seasons">
          {failed ? <p role="alert">Search unavailable. Try again in a moment.</p> :
            !matches ? <p role="status">Finding eligible seasons…</p> :
            !matches.length ? <p role="status">No eligible player found. Check the spelling or try someone with a single-club season of at least 600 minutes.</p> :
              matches.map((row, i) =>
                <button key={row.player+row.league} role="option" id={'match-'+i} aria-selected={active === i}
                  tabIndex={-1} onMouseDown={e => e.preventDefault()} onClick={() => select(row)}>
                  <Shirt team={row.team}/><span><b>{row.player}</b><small>{row.team} · {row.league}</small></span>
                  <span className="right">{seasonName(row.season)}<small>{row.minutes.toLocaleString('en-US')} min</small></span>
                </button>)}
        </div>}
      </div>
    </div>
  </section>;
}

export function Leaders({ choose }) {
  const [players, setPlayers] = useState([]);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let alive = true;
    searchPlayers('', '', 4, true).then(rows => { if (alive) setPlayers(rows); })
      .catch(() => { if (alive) setFailed(true); });
    return () => { alive = false; };
  }, [attempt]);
  return <section>
    <div className="section-title"><h2>Scoring leaders</h2>
      {players.length > 0 && <span>{seasonName(players[0].season)} · 1,800+ minutes</span>}</div>
    {failed ? <button className="quiet" onClick={() => {setFailed(false);setAttempt(attempt+1);}}>Retry player list</button> :
      !players.length ? <p role="status">Loading player profiles…</p> :
      <div className="leaders">
        {players.map(row => <button key={row.player+row.league} className="card leader" onClick={() => choose(row)}>
          <span className="identity"><Shirt team={row.team}/><span><strong>{row.player}</strong><small>{row.team}</small></span></span>
          <span className="score"><b>{row.goals_p90.toFixed(2)}</b> goals / 90 <ArrowUpRight/></span>
        </button>)}
      </div>}
  </section>;
}
