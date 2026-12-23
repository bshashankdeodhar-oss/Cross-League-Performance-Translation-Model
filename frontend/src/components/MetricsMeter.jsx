import React, { useState, useEffect } from 'react';
import { fetchSystemInfo } from '../api/client';

export const MetricsMeter = () => {
  const [report, setReport] = useState(null);
  const [release, setRelease] = useState(null);
  useEffect(() => {
    let active = true;
    fetchSystemInfo().then((data) => { if (active) { setReport(data.metrics); setRelease(data.serving_release); } }).catch(() => {});
    return () => { active = false; };
  }, []);
  return (
    <section className="metrics-section">
      <h3 className="section-heading">Held-out transfer evaluation</h3>
      <div className="console-panel">
        <p>{release?.scope === 'retrospective_limited_pilot' ? `Active release ${release.release_id}: qualified on ${release.test_season}. Supported outputs: ${release.supported_targets.join(', ')}. Retrospective evidence only; other research outputs are not served.` : 'No qualified serving release available.'}</p>
        {report?.protocol === 'chronological_player_disjoint_v1' ? report.folds.map((fold) => (
          <div key={fold.test_season}>
            <h4>{fold.test_season} — {fold.train_pairs} training pairs / {fold.test_pairs} test pairs</h4>
            <p>No shared players between training and test sets. Lower MAE is better.</p>
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', textAlign: 'left' }}>
                <thead><tr><th>Metric</th><th>Test samples</th><th>Candidate MAE</th><th>Previous output MAE</th><th>League-adjusted MAE</th></tr></thead>
                <tbody>{Object.entries(fold.regression).filter(([, result]) => result.candidate).map(([target, result]) => (
                  <tr key={target}><th scope="row">{target}</th><td>{result.n}</td><td>{result.candidate.mae.toFixed(4)}</td><td>{result.carry_forward.mae.toFixed(4)}</td><td>{result.league_adjusted.mae.toFixed(4)}</td></tr>
                ))}</tbody>
              </table>
            </div>
          </div>
        )) : <p>No validated evaluation report available. Sign in and run the evaluation pipeline.</p>}
      </div>
    </section>
  );
};
