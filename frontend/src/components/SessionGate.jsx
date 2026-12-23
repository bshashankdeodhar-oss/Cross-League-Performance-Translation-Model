import React, { useState, useEffect } from 'react';
import { getAccessToken, loginApi, setAccessToken } from '../api/client';

export function SessionGate({ children }) {
  const [signedIn, setSignedIn] = useState(Boolean(getAccessToken()));
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const expire = () => { setSignedIn(false); setError('Session expired. Please sign in again.'); };
    window.addEventListener('clptm-session-expired', expire);
    return () => window.removeEventListener('clptm-session-expired', expire);
  }, []);
  const demo = import.meta.env.VITE_ENABLE_DEMO_LOGIN === 'true';
  const signIn = async (event) => {
    event.preventDefault(); setBusy(true); setError('');
    try { await loginApi(username, password); setPassword(''); setSignedIn(true); }
    catch { setError('Sign-in failed. Check your credentials and API connection.'); }
    finally { setBusy(false); }
  };
  if (!signedIn && !demo) return (
    <main className="auth-container"><form className="auth-card" onSubmit={signIn}>
      <h1>TransferWorth club workspace</h1>
      <p>Sign in with the account issued for your club.</p>
      <label htmlFor="club-user">Username</label>
      <input className="form-input" id="club-user" autoComplete="username" required value={username} onChange={(e) => setUsername(e.target.value)} />
      <label htmlFor="club-password">Password</label>
      <input className="form-input" id="club-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      {error && <p role="alert">{error}</p>}
      <button className="btn-command-solid" disabled={busy}>{busy ? 'Signing in...' : 'Sign in'}</button>
    </form></main>
  );
  return <><button className="btn-command-ghost" onClick={() => { setAccessToken(null); window.location.reload(); }}>Sign out / switch account</button>{children}</>;
}
