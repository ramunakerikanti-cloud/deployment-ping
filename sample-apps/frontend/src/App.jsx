import { useEffect, useMemo, useState } from 'react';
import keycloak from './keycloak';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:4000';
const sections = [
  { role: 'CUSTOMER', path: '/api/customer', label: 'My customer area' },
  { role: 'SUPPORT_AGENT', path: '/api/support', label: 'Support workspace' },
  { role: 'BUSINESS_MANAGER', path: '/api/reports', label: 'Business reports' },
  { role: 'APPLICATION_ADMIN', path: '/api/admin', label: 'Administration' }
];

export default function App() {
  const [authReady, setAuthReady] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [profile, setProfile] = useState(null);
  const [selected, setSelected] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    keycloak.init({ onLoad: 'check-sso', pkceMethod: 'S256', checkLoginIframe: false })
      .then(async (loggedIn) => {
        if (!active) return;
        setAuthenticated(loggedIn);
        if (loggedIn) {
          try {
            const response = await fetch(`${API_URL}/api/me`, {
              headers: { Authorization: `Bearer ${keycloak.token}` }
            });
            if (!response.ok) throw new Error(`Profile API returned ${response.status}`);
            const data = await response.json();
            if (active) setProfile(data.user);
          } catch (e) {
            if (active) setError(e.message);
          }
        }
      })
      .catch((e) => active && setError(`Keycloak initialization failed: ${e.message}`))
      .finally(() => active && setAuthReady(true));

    const refresh = setInterval(() => {
      if (keycloak.authenticated) {
        keycloak.updateToken(30).catch(() => keycloak.logout());
      }
    }, 10000);

    return () => { active = false; clearInterval(refresh); };
  }, []);

  const roles = useMemo(() => profile?.roles || [], [profile]);
  const visibleSections = sections.filter((item) => roles.includes(item.role));

  async function callResource(item) {
    setSelected(item);
    setResult(null);
    setError('');
    try {
      const response = await fetch(`${API_URL}${item.path}`, {
        headers: { Authorization: `Bearer ${keycloak.token}` }
      });
      const body = await response.json();
      if (!response.ok) throw new Error(`${response.status}: ${body.error || 'Request failed'}`);
      setResult(body);
    } catch (e) {
      setError(e.message);
    }
  }

  if (!authReady) return <main className="center"><div className="panel">Connecting to identity service…</div></main>;

  if (!authenticated) {
    return (
      <main className="center">
        <section className="login-card">
          <div className="brand-mark">CP</div>
          <p className="eyebrow">CUSTOMER EXPERIENCE</p>
          <h1>Customer Access Portal</h1>
          <p className="muted">Sign in securely to access the services assigned to your role.</p>
          {error && <div className="error">{error}</div>}
          <button className="primary full" onClick={() => keycloak.login()}>Sign in</button>
          <p className="tiny">Authentication is provided by Keycloak using OpenID Connect.</p>
        </section>
      </main>
    );
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand"><span className="brand-mark small">CP</span><span>Customer Portal</span></div>
        <div className="user-area">
          <div><strong>{profile?.username || keycloak.tokenParsed?.preferred_username}</strong><small>{roles.join(' · ') || 'No realm roles assigned'}</small></div>
          <button className="secondary" onClick={() => keycloak.logout({ redirectUri: window.location.origin })}>Logout</button>
        </div>
      </header>

      <section className="content">
        <div className="welcome">
          <div><p className="eyebrow">OVERVIEW</p><h1>Welcome back, {profile?.username || 'user'}</h1><p className="muted">Your access is determined by the roles assigned to your identity.</p></div>
          <span className="status"><i /> Authenticated</span>
        </div>

        <div className="summary-grid">
          <article className="summary-card"><span>Identity</span><strong>{profile?.username || '—'}</strong><small>Keycloak authenticated</small></article>
          <article className="summary-card"><span>Assigned roles</span><strong>{roles.length}</strong><small>Realm roles in access token</small></article>
          <article className="summary-card"><span>Available services</span><strong>{visibleSections.length}</strong><small>Based on your permissions</small></article>
        </div>

        <section className="panel">
          <div className="section-heading"><div><h2>Business services</h2><p className="muted">Select a service to call its protected API.</p></div></div>
          {visibleSections.length ? (
            <div className="service-grid">
              {visibleSections.map((item) => <button className="service" key={item.role} onClick={() => callResource(item)}>
                <span className="service-icon">▣</span><strong>{item.label}</strong><small>Required role: {item.role}</small><span className="service-arrow">Open →</span>
              </button>)}
            </div>
          ) : <div className="notice">No business services are assigned to this account. Ask an administrator to assign a realm role.</div>}
        </section>

        {selected && <section className="panel result-panel"><h2>{selected.label}</h2>{result ? <><p>{result.message}</p><pre>{JSON.stringify(result.sampleData, null, 2)}</pre></> : <p className="muted">Loading service…</p>}</section>}
        {error && <div className="error">{error}</div>}
        <p className="footnote">Demo note: UI visibility improves usability; the Express API independently enforces every role.</p>
      </section>
    </main>
  );
}
