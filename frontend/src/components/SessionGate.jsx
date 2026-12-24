import { useState, useEffect } from 'react';
import { ArrowRight, Eye, EyeOff, LockKeyhole, LogOut } from 'lucide-react';
import { getAccessToken, loginApi, setAccessToken } from '../api/client';
import { Brand, Pitch } from './Graphics';

export function SessionGate({ children }) {
  const [signedIn, setSignedIn] = useState(Boolean(getAccessToken()));
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [reveal, setReveal] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const demo = import.meta.env.VITE_ENABLE_DEMO_LOGIN === 'true';
  useEffect(() => {
    const expire = () => { setSignedIn(false); setError('Session expired. Please sign in again.'); };
    window.addEventListener('clptm-session-expired', expire);
    return () => window.removeEventListener('clptm-session-expired', expire);
  }, []);
  function signOut() {
    setAccessToken(null);
    setSignedIn(false);
    setUsername('');
    setError('');
  }
  async function signIn(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      await loginApi(username.trim(), password);
      setPassword('');
      setReveal(false);
      setSignedIn(true);
    } catch (e) {
      const status = e.response?.status;
      setError(status === 401 ? 'Check your username and password.' :
        status === 429 ? 'Too many attempts. Please wait a minute.' :
        'Unable to reach the sign-in service. Please try again.');
    } finally { setBusy(false); }
  }
  if (!signedIn && !demo) return (
    <main className="login">
      <section className="art"><Pitch/><div className="fade"/>
        <Brand/>
        <div className="intro">
          <p className="eyebrow">Football scouting</p>
          <h1>One player.<br/><em>Five leagues.</em></h1>
          <p>See how a player’s performance could change with a move across Europe’s top leagues.</p>
        </div>
      </section>
      <section className="entry">
        <form onSubmit={signIn}>
          <h2>Welcome back</h2>
          <p>Sign in to your club workspace.</p>
          <label htmlFor="club-user">Username</label>
          <input id="club-user" autoComplete="username" placeholder="Enter your username" required maxLength={100} value={username} onChange={e => setUsername(e.target.value)}/>
          <label htmlFor="club-password">Password</label>
          <div className="secret">
            <input id="club-password" type={reveal ? 'text' : 'password'} placeholder="Enter your password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)}/>
            <button type="button" className="icon" onClick={() => setReveal(!reveal)} aria-label={reveal ? 'Hide password' : 'Show password'}>{reveal ? <EyeOff/> : <Eye/>}</button>
          </div>
          {error && <p role="alert">{error}</p>}
          <button className="primary" disabled={busy || !username.trim() || !password}>{busy ? 'Signing in…' : 'Sign in'}<ArrowRight/></button>
          <small><LockKeyhole size={15}/>Need access? Contact your club administrator.</small>
        </form>
      </section>
    </main>
  );
  return <>
    <header><div className="wrap nav"><Brand/>
      {demo ? <span>Demo mode</span> : <button className="quiet" onClick={signOut}><LogOut/>Sign out</button>}
    </div></header>
    {children}
  </>;
}
