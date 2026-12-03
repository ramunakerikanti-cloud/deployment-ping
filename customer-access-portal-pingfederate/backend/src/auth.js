import { createRemoteJWKSet, jwtVerify } from 'jose';
import fs from 'node:fs/promises';

const CONFIG_FILE = process.env.RUNTIME_CONFIG_FILE || '/etc/customer-portal-runtime/backend-config.json';
let providerCache;

async function readRuntimeConfig() {
  const raw = await fs.readFile(CONFIG_FILE, 'utf8');
  return JSON.parse(raw);
}

async function getProvider(config) {
  const authority = String(config.oidcAuthority || '').replace(/\/$/, '');
  if (!authority) throw new Error('PingFederate authority is not configured yet');
  const discoveryUrl = `${authority}/.well-known/openid-configuration`;
  if (!providerCache || providerCache.discoveryUrl !== discoveryUrl || Date.now() > providerCache.expiresAt) {
    const response = await fetch(discoveryUrl, { headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(10000) });
    if (!response.ok) throw new Error(`OIDC discovery returned HTTP ${response.status}`);
    const metadata = await response.json();
    if (!metadata.issuer || !metadata.jwks_uri) throw new Error('PingFederate discovery document must contain issuer and jwks_uri');
    providerCache = {
      discoveryUrl,
      issuer: metadata.issuer,
      jwks: createRemoteJWKSet(new URL(metadata.jwks_uri)),
      expiresAt: Date.now() + 5 * 60 * 1000
    };
  }
  return providerCache;
}

function claimAtPath(payload, path) {
  return String(path || 'roles').split('.').reduce((value, key) => value?.[key], payload);
}

export async function authenticate(req, res, next) {
  try {
    const header = req.headers.authorization || '';
    const [scheme, token] = header.split(' ');
    if (scheme !== 'Bearer' || !token) return res.status(401).json({ error: 'Missing bearer access token' });
    const config = await readRuntimeConfig();
    const provider = await getProvider(config);
    const verifyOptions = { issuer: provider.issuer };
    if (config.audience) verifyOptions.audience = config.audience;
    const { payload } = await jwtVerify(token, provider.jwks, verifyOptions);
    const claim = claimAtPath(payload, config.rolesClaim || 'roles');
    const roles = Array.isArray(claim) ? claim : (typeof claim === 'string' ? [claim] : []);
    req.user = {
      sub: payload.sub,
      username: payload.preferred_username || payload.username || payload.sub,
      email: payload.email,
      roles
    };
    next();
  } catch (error) {
    const unavailable = /not configured|discovery returned|OIDC discovery|fetch failed|ENOTFOUND|ECONN/.test(error.message || '');
    return res.status(unavailable ? 503 : 401).json({
      error: unavailable ? 'PingFederate validation is not ready' : 'Invalid or expired access token',
      detail: process.env.NODE_ENV === 'development' ? error.message : undefined
    });
  }
}

export function requireRole(role) {
  return (req, res, next) => {
    if (!req.user?.roles?.includes(role)) return res.status(403).json({ error: 'Forbidden: required role not assigned', requiredRole: role });
    next();
  };
}

export async function getAllowedOrigin() {
  try { return (await readRuntimeConfig()).corsOrigin || ''; }
  catch { return ''; }
}
