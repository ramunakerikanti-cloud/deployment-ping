import { createRemoteJWKSet, jwtVerify } from 'jose';

const keycloakUrl = (process.env.KEYCLOAK_URL || 'http://localhost:8080').replace(/\/$/, '');
const realm = process.env.KEYCLOAK_REALM || 'business-demo';
const issuer = `${keycloakUrl}/realms/${realm}`;
const jwks = createRemoteJWKSet(new URL(`${issuer}/protocol/openid-connect/certs`));

export async function authenticate(req, res, next) {
  try {
    const header = req.headers.authorization || '';
    const [scheme, token] = header.split(' ');
    if (scheme !== 'Bearer' || !token) {
      return res.status(401).json({ error: 'Missing bearer access token' });
    }

    const verifyOptions = { issuer };
    if (process.env.KEYCLOAK_AUDIENCE) {
      verifyOptions.audience = process.env.KEYCLOAK_AUDIENCE;
    }

    const { payload } = await jwtVerify(token, jwks, verifyOptions);
    req.user = {
      sub: payload.sub,
      username: payload.preferred_username || payload.username || payload.sub,
      email: payload.email,
      roles: payload.realm_access?.roles || []
    };
    next();
  } catch (error) {
    return res.status(401).json({
      error: 'Invalid or expired access token',
      detail: process.env.NODE_ENV === 'development' ? error.message : undefined
    });
  }
}

export function requireRole(role) {
  return (req, res, next) => {
    if (!req.user?.roles?.includes(role)) {
      return res.status(403).json({ error: 'Forbidden: required role not assigned', requiredRole: role });
    }
    next();
  };
}
