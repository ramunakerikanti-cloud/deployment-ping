# Deploy Customer Access Portal with PingFederate OIDC

1. Build/push frontend and API images once. The frontend Dockerfile has no VITE build args.
2. Ensure the PingFederate Engine Route exists in the same namespace as the application (default) and that its OIDC Provider role is enabled.
3. Configure a public OAuth client `customer-portal-pf` in PingFederate with Authorization Code + PKCE S256 and scopes `openid profile email`.
4. Leave `pingFederate.routeName` empty to auto-discover a unique Route whose resource name contains `ping` or `pf` and `engine`, or set the exact Route resource name. Do not enter a generated hostname.
5. Install:

```bash
helm upgrade --install customer-portal . -n <namespace> --create-namespace
```

The post-install/post-upgrade discovery Job waits for the three Routes, calls `https://<pf-engine-route>/.well-known/openid-configuration`, and writes the actual frontend callback, logout, API URL, issuer and JWKS information into `customer-portal-runtime`.

Check the Job log for the callback URI, then add that exact URI and the post-logout URI to the PingFederate OAuth client. Also ensure the PF access token contains the configured roles claim (default `roles`).

```bash
oc logs job/customer-portal-route-discovery -n <namespace>
oc get cm customer-portal-runtime -n <namespace> -o yaml
```
