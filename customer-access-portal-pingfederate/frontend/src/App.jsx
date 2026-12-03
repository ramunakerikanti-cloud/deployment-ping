import { useEffect, useMemo, useState } from 'react';
import userManager from './oidc';
import config from './config';

const API_URL = config.API_URL.replace(/\/$/, '');
const sections = [
  { role: 'CUSTOMER', path: '/api/customer', label: 'My customer area' },
  { role: 'SUPPORT_AGENT', path: '/api/support', label: 'Support workspace' },
  { role: 'BUSINESS_MANAGER', path: '/api/reports', label: 'Business reports' },
  { role: 'APPLICATION_ADMIN', path: '/api/admin', label: 'Administration' }
];

export default function App() {
  const [authReady, setAuthReady] = useState(false);
  const [user, setUser] = useState(null);
  const [profile, setProfile] = useState(null);
  const [selected, setSelected] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        if (window.location.pathname === '/callback') {
          await userManager.signinRedirectCallback();
          window.history.replaceState({}, document.title, '/');
        }
        const currentUser = await userManager.getUser();
        if (!active) return;
        setUser(currentUser && !currentUser.expired ? currentUser : null);
        if (currentUser && !currentUser.expired) {
          const response = await fetch(`${API_URL}/api/me`, {
            headers: { Authorization: `Bearer ${currentUser.access_token}` }
          });
          if (!response.ok) throw new Error(`Profile API returned ${response.status}`);
          const data = await response.json();
          if (active) setProfile(data.user);
        }
      } catch (e) {
        if (active) setError(`PingFederate OIDC error: ${e.message}`);
      } finally {
        if (active) setAuthReady(true);
      }
    })();
    return () => { active = false; };
  }, []);

  const roles = useMemo(() => profile?.roles || [], [profile]);
  const visibleSections = sections.filter((item) => roles.includes(item.role));

  async function callResource(item) {
    setSelected(item); setResult(null); setError('');
    try {
      const currentUser = await userManager.getUser();
      if (!currentUser || currentUser.expired) throw new Error('Your login session expired. Sign in again.');
      const response = await fetch(`${API_URL}${item.path}`, {
        headers: { Authorization: `Bearer ${currentUser.access_token}` }
      });
      const body = await response.json();
      if (!response.ok) throw new Error(`${response.status}: ${body.error || 'Request failed'}`);
      setResult(body);
    } catch (e) { setError(e.message); }
  }

  if (!authReady) return <main className="center"><div className="panel">Connecting to PingFederate…</div></main>;

  if (!user) {
    return <main className="center"><section className="login-card">
      <div className="brand-mark">CP</div><p className="eyebrow">CUSTOMER EXPERIENCE</p>
      <h1>Customer Access Portal</h1>
      <p className="muted">Sign in securely using PingFederate OpenID Connect.</p>
      {error && <div className="error">{error}</div>}
      <button className="primary full" onClick={() => userManager.signinRedirect()}>Sign in</button>
      <p className="tiny">OIDC Authorization Code Flow with PKCE (S256).</p>
    </section></main>;
  }

  return <main className="app-shell">
    <header className="topbar">
      <div className="brand"><span className="brand-mark small">CP</span><span>Customer Portal</span></div>
      <div className="user-area"><div><strong>{profile?.username || user.profile?.preferred_username || user.profile?.sub}</strong><small>{roles.join(' · ') || 'No application roles assigned'}</small></div>
        <button className="secondary" onClick={() => userManager.signoutRedirect()}>Logout</button></div>
    </header>
    <section className="content">
      <div className="welcome"><div><p className="eyebrow">OVERVIEW</p><h1>Welcome back, {profile?.username || 'user'}</h1><p className="muted">Your access is determined by roles in the PingFederate access token.</p></div><span className="status"><i /> Authenticated</span></div>
      <div className="summary-grid">
        <article className="summary-card"><span>Identity</span><strong>{profile?.username || '—'}</strong><small>PingFederate authenticated</small></article>
        <article className="summary-card"><span>Assigned roles</span><strong>{roles.length}</strong><small>Roles from access token</small></article>
        <article className="summary-card"><span>Available services</span><strong>{visibleSections.length}</strong><small>Based on your permissions</small></article>
      </div>
      <section className="panel"><div className="section-heading"><div><h2>Business services</h2><p className="muted">Select a service to call its protected API.</p></div></div>
        {visibleSections.length ? <div className="service-grid">{visibleSections.map((item) => <button className="service" key={item.role} onClick={() => callResource(item)}><span className="service-icon">▣</span><strong>{item.label}</strong><small>Required role: {item.role}</small><span className="service-arrow">Open →</span></button>)}</div> : <div className="notice">No business services are assigned to this account. Ask an administrator to assign an application role.</div>}
      </section>
      {selected && <section className="panel result-panel"><h2>{selected.label}</h2>{result ? <><p>{result.message}</p><pre>{JSON.stringify(result.sampleData, null, 2)}</pre></> : <p className="muted">Loading service…</p>}</section>}
      {error && <div className="error">{error}</div>}
      <p className="footnote">The Express API independently validates the PingFederate JWT and enforces every role.</p>
    </section>
  </main>;
}
