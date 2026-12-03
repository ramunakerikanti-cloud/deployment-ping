# Deploy Customer Access Portal to OpenShift with Helm

This chart deploys the supplied application as two Kubernetes Deployments (not legacy OpenShift DeploymentConfigs):
- React/Vite frontend (Nginx unprivileged, container port 8080)
- Express API (port 4000)
- Services and OpenShift Routes for both

## 0. Important application configuration

The frontend uses Vite variables that are compiled into static JavaScript **at image-build time**:
- `VITE_KEYCLOAK_URL`
- `VITE_KEYCLOAK_REALM`
- `VITE_KEYCLOAK_CLIENT_ID`
- `VITE_API_URL`

The API uses runtime environment variables:
- `KEYCLOAK_URL` (base URL, e.g. `https://keycloak.example.com`)
- `KEYCLOAK_REALM`
- `KEYCLOAK_AUDIENCE` (optional)
- `CORS_ORIGIN` (exact browser origin of the frontend route)

The chart cannot change the already-compiled Vite values at runtime. Build the frontend image with the actual route URLs.

## 1. Build and push images

Use image names in `values.yaml`, or change them to your own registry/repository names.

From the extracted project root:

```bash
# Build API image for common OpenShift amd64 worker nodes
docker buildx build --platform linux/amd64 \
  -t docker.io/ramunakeriknati/customer-portal-api:1.0 \
  --push ./backend
```

Get/choose stable route hostnames before building the frontend. For example:
- UI: `https://customer-portal.apps.<cluster-domain>`
- API: `https://customer-portal-api.apps.<cluster-domain>`

Then build frontend with those actual URLs:

```bash
docker buildx build --platform linux/amd64 \
  --build-arg VITE_KEYCLOAK_URL=https://keycloak.example.com \
  --build-arg VITE_KEYCLOAK_REALM=business-demo \
  --build-arg VITE_KEYCLOAK_CLIENT_ID=customer-portal \
  --build-arg VITE_API_URL=https://customer-portal-api.apps.<cluster-domain> \
  -t docker.io/ramunakeriknati/customer-portal-ui:1.0 \
  --push ./frontend
```

Replace `keycloak.example.com` and `<cluster-domain>` with real reachable hostnames. Do not include `/realms/business-demo` in `VITE_KEYCLOAK_URL`; the app's Keycloak adapter adds the realm path.

If your registry is private, create an image pull secret in the target namespace and add it to values:
```bash
oc create secret docker-registry dockerhub-secret \
  --docker-server=docker.io \
  --docker-username=YOUR_DOCKERHUB_USERNAME \
  --docker-password=YOUR_DOCKERHUB_ACCESS_TOKEN \
  --docker-email=YOUR_EMAIL
```
Then set:
```yaml
imagePullSecrets:
  - name: dockerhub-secret
```

## 2. Set values

Edit `values.yaml`:
- `frontend.image.repository` and `backend.image.repository` must match the images you pushed.
- `keycloak.url` must be the same public base URL used by the browser and present in the access token issuer (`iss`).
- `corsOrigin` must exactly match the UI route origin, including `https://` and no trailing slash.
- Set route `host` values if you want fixed hostnames. Empty host lets OpenShift assign one, but you must then rebuild the frontend with the generated API route URL and update `corsOrigin` before relying on the deployment.

## 3. Install

```bash
oc project <your-namespace>
helm lint .
helm template customer-portal .
helm upgrade --install customer-portal . -n <your-namespace>
```

Check:
```bash
oc get deploy, pods, svc, route
oc rollout status deployment/customer-portal-api
oc rollout status deployment/customer-portal-ui
oc get route customer-portal customer-portal-api
```

Logs:
```bash
oc logs deployment/customer-portal-api
oc logs deployment/customer-portal-ui
```

Health check:
```bash
oc port-forward service/customer-portal-api 4000:4000
curl http://localhost:4000/health
```

## 4. Configure the Keycloak client

In realm `business-demo`, client `customer-portal` must be a public OIDC client with Standard Flow enabled and PKCE S256. Update:
- Valid redirect URI: `https://<UI-route-host>/*`
- Valid post logout redirect URI: `https://<UI-route-host>/*`
- Web origins: `https://<UI-route-host>`

Create realm roles used by the app:
`CUSTOMER`, `SUPPORT_AGENT`, `BUSINESS_MANAGER`, `APPLICATION_ADMIN`.

## 5. Troubleshooting

- `ImagePullBackOff`: check image repository/tag and pull secret.
- `exec format error`: rebuild images for the node architecture (commonly `linux/amd64`) using `docker buildx`.
- API 401: check `KEYCLOAK_URL`, realm, token issuer and JWKS reachability.
- API 403: user is missing the required realm role.
- Browser CORS error: `corsOrigin` must exactly match UI route origin.
- Login redirect mismatch: update Keycloak client redirect URI and web origins.
- Browser cannot reach API: `VITE_API_URL` is compiled into frontend at build time and must be the public API route, not the in-cluster service DNS.

## Security notes

This is a demo baseline. Use HTTPS, non-demo credentials, least-privilege access, appropriate token/session lifetimes and security headers. Do not put a client secret in this public browser client. Consider a backend-for-frontend architecture for production session handling.
