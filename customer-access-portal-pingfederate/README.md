# Customer Access Portal — PingFederate OIDC

React + Vite frontend, Express API, and PingFederate OIDC authentication. The browser uses OIDC Authorization Code + PKCE (S256); the API independently validates signed access tokens using PingFederate's discovery document and JWKS.

## OIDC client prerequisites in PingFederate

Create an OAuth client with:
- Client ID: `customer-portal-pf`
- Client type: public / no client secret for this browser SPA
- Grant: Authorization Code
- PKCE: required, S256
- Scopes: `openid profile email`
- Token signing: asymmetric JWT signing with the public key exposed through the PF JWKS endpoint
- Add the callback and post-logout URLs printed by the Helm route-discovery Job to the client registration.
- Configure an access-token claim named `roles` containing the application roles (or change `pingFederate.rolesClaim` in Helm values).

The four expected role values are `CUSTOMER`, `SUPPORT_AGENT`, `BUSINESS_MANAGER`, and `APPLICATION_ADMIN`.

## Local development

For local Vite development, edit `frontend/public/runtime-config.js` with your local PF authority and callback URLs. For local API development, copy `backend/backend-config.example.json` to `backend/backend-config.json` and run with `RUNTIME_CONFIG_FILE=./backend-config.json`. For cluster deployment, Helm supplies both files automatically. The PF authority is the PF Engine public Base URL (not the Admin Route), and the discovery URL is `<authority>/.well-known/openid-configuration`.

## OpenShift deployment

Build and push images once; no environment-specific VITE build arguments are used:

```bash
docker build -t YOUR_REGISTRY/customer-portal-ui:2.0 ./frontend
docker build -t YOUR_REGISTRY/customer-portal-api:2.0 ./backend
docker push YOUR_REGISTRY/customer-portal-ui:2.0
docker push YOUR_REGISTRY/customer-portal-api:2.0
```

Update only image repository/tag and PF Engine Route name in Helm `values.yaml`, then:

```bash
helm upgrade --install customer-portal ./customer-access-portal-helm -n <namespace> --create-namespace
```

The post-install/post-upgrade Job reads the PF Engine, frontend, and API Route hostnames from the Kubernetes API, fetches PingFederate OIDC discovery metadata, and writes runtime-config.js and backend-config.json into a ConfigMap. Frontend and backend mount the ConfigMap as a projected volume; no rebuild is needed when Routes change.

Check:

```bash
oc get route
oc logs job/customer-portal-route-discovery
oc get configmap customer-portal-runtime -o yaml
```

If the PF Route is in another namespace, this starter chart's Role must be extended with cross-namespace permission (for example a narrowly scoped RoleBinding in the PF namespace). Leave `pingFederate.routeName` empty for unique name-based auto-discovery, or set the exact PF Engine Route resource name.

## Important PingFederate client registration step

The discovery Job generates the actual callback URL, but it does not change PingFederate's OAuth client registration. Add the printed callback and post-logout URLs to the `customer-portal-pf` client in PingFederate. A static OAuth client cannot safely accept an unknown redirect URI automatically without an explicit registration/update workflow.

## Roles and API validation

The API validates token signature, issuer and expiration using the JWKS URI from PingFederate discovery. If `pingFederate.audience` is set, it also validates `aud`. Role extraction defaults to the `roles` claim; configure that claim in the PingFederate access-token contract or change `pingFederate.rolesClaim` to the claim path your token actually contains (for example `groups`).

Never put a client secret in the browser bundle or runtime ConfigMap. For a confidential web application, use a Backend-for-Frontend pattern instead of exposing a client secret to React.
