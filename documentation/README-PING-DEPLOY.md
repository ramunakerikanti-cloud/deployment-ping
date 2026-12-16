# Customer Access Portal – OpenShift Deployment Guide

## 1. Overview

This repository automates the deployment of Ping Identity products, Keycloak, and the Customer Access Portal sample application on a Red Hat OpenShift Sandbox environment.

The deployment process includes:

1. Provisioning Ping Identity products using Ping Identity DevOps assets and Helm charts.
2. Deploying a custom Keycloak environment.
3. Deploying the Customer Access Portal frontend and backend.
4. Configuring identity federation between Keycloak and PingFederate.
5. Validating customer authentication and role-based authorization.

### Solution Architecture

```text
                       Customer Browser
                              |
                              v
                    Customer Access Portal
                         (Frontend)
                              |
                              v
                       PingFederate
                    (Identity Broker / OIDC)
                              |
                              v
                          Keycloak
                       (Upstream IdP)
                              |
                    Authentication Success
                              |
                              v
                       PingFederate
                     (Issues OIDC Token)
                              |
                              v
                    Customer Access Portal
                              |
                       Bearer Access Token
                              |
                              v
                       Customer Portal API
                              |
                   JWT Validation + RBAC
                              |
                              v
                    Protected Application APIs
```

---

# 2. Prerequisites

Before starting the deployment, the administrator must complete the following prerequisites.

## 2.1 Register for Red Hat OpenShift Sandbox

1. Register for a Red Hat Developer Sandbox / OpenShift Sandbox account.
2. Complete account activation.
3. Log in to the OpenShift web console.
4. Verify that the Sandbox environment is available.
5. Identify the OpenShift project/namespace assigned to the account.

**Important:** Retrieve and record the namespace from the OpenShift console. This namespace will be used during deployment.

Example:

```bash
NAMESPACE=letter4john13-dev
```

Replace this value with the namespace assigned to your Sandbox account.

## 2.2 Register for Ping Identity

1. Register for a Ping Identity account.
2. Complete account activation.
3. Verify Ping Identity account access.
4. Access PingOne if it is provisioned as part of your account.
5. Confirm that the account has the required access to Ping Identity DevOps resources and product images.

> Note: PingOne account access and Ping Identity DevOps deployment entitlement are separate considerations. Verify that the required DevOps access is available.

## 2.3 Generate Ping Identity DevOps Credentials

Generate or retrieve the DevOps credentials required for downloading Ping Identity product images and deployment assets.

The administrator must obtain:

- Ping Identity DevOps username
- Ping Identity DevOps key

Configure the environment variables:

```bash
export PING_IDENTITY_DEVOPS_USER="<devops-user>"
export PING_IDENTITY_DEVOPS_KEY="<devops-key>"
```

**Security considerations:**

- Treat the DevOps key as a secret.
- Do not commit credentials to GitHub.
- Do not expose credentials in terminal logs or screenshots.
- Use an approved secret-management mechanism wherever possible.

## 2.4 Verify Required Utilities

Ensure the workstation has the following utilities installed.

| Utility | Purpose |
|---|---|
| Git | Clone the deployment repository |
| Helm | Deploy and manage Helm charts |
| OpenShift CLI (`oc`) | Connect to and manage OpenShift resources |
| Python 3 | Execute deployment and migration helper scripts |
| curl | Validate HTTP endpoints |
| jq | Parse JSON responses |

Verify the installations:

```bash
git --version
helm version
oc version --client
python3 --version
curl --version
jq --version
```

## 2.5 Initiate OpenShift CLI Session

Log in to the OpenShift environment using the CLI command available in the OpenShift web console.

```bash
oc login <api-server-url> --token=<openshift-token>
```

Verify the CLI session:

```bash
oc whoami
oc project
oc get projects
```

Set the target deployment namespace:

```bash
export NAMESPACE="<namespace-from-openshift-console>"

oc project "$NAMESPACE"
```

Verify namespace access:

```bash
oc get pods -n "$NAMESPACE"

oc auth can-i get pods -n "$NAMESPACE"
oc auth can-i create deployments -n "$NAMESPACE"
oc auth can-i create routes -n "$NAMESPACE"
```

**Prerequisite completion criteria:**

- Red Hat Sandbox console access is verified.
- OpenShift namespace is identified.
- Ping Identity account and DevOps access are verified.
- DevOps username and key are available.
- Required workstation utilities are installed.
- OpenShift CLI authentication is successful.

---

# 3. Deployment Execution

## 3.1 Clone the Deployment Repository

Clone the GitHub repository:

```bash
git clone https://github.com/ramunakerikanti-cloud/deployment-ping.git

cd deployment-ping
```

If the repository already exists locally:

```bash
cd deployment-ping

git status
git pull
```

## 3.2 Configure Deployment Variables

Set the required Ping Identity DevOps credentials:

```bash
export PING_IDENTITY_DEVOPS_USER="<devops-user>"
export PING_IDENTITY_DEVOPS_KEY="<devops-key>"
```

Set the OpenShift namespace and deployment release:

```bash
export NAMESPACE="letter4john13-dev"
export RELEASE="authentication-ciam"
```

Replace the example values with the values obtained during prerequisite preparation.

## 3.3 Execute Deployment Script

Run the deployment script:

```bash
NAMESPACE="$NAMESPACE" RELEASE="$RELEASE" ./deployment.sh
```

The deployment workflow is designed to perform the following stages:

| Stage | Deployment activity |
|---|---|
| 1 | Prepare the Ping Identity DevOps deployment assets |
| 2 | Deploy configured Ping Identity products using Helm |
| 3 | Deploy the custom Keycloak environment |
| 4 | Deploy the Customer Access Portal sample application |

The exact products, Helm chart versions, release names, and deployment parameters are controlled by the current deployment script and its configuration.

## 3.4 Verify Deployment Execution

Check the script exit status:

```bash
echo $?
```

A zero exit status indicates that the script completed successfully. It does not replace individual workload health checks.

Verify Helm releases:

```bash
helm list -n "$NAMESPACE"
```

Verify deployments:

```bash
oc get deployments -n "$NAMESPACE"
```

Verify pods:

```bash
oc get pods -n "$NAMESPACE" -o wide
```

Verify services:

```bash
oc get services -n "$NAMESPACE"
```

Verify routes:

```bash
oc get routes -n "$NAMESPACE" -o wide
```

Verify Jobs:

```bash
oc get jobs -n "$NAMESPACE"
```

---

# 4. Sample Deployment Outcomes

The following examples illustrate the expected OpenShift resources. Actual names, replica counts, route hostnames, and statuses may vary between Sandbox environments.

## 4.1 Environment Information

| Parameter | Example |
|---|---|
| Platform | Red Hat OpenShift Sandbox |
| Namespace | `letter4john13-dev` |
| Deployment release input | `authentication-ciam` |
| Keycloak realm | `pingidentity-ciam` |
| Portal OAuth client | `customer-portal-pf` |
| API audience | `customer-portal-api` |

## 4.2 Helm Release Status

```bash
helm list -n "$NAMESPACE"
```

Example:

```text
NAME                 NAMESPACE          REVISION  STATUS
authentication-ciam  letter4john13-dev  1         deployed
<portal-release>     letter4john13-dev  1         deployed
```

Expected status:

```text
STATUS: deployed
```

The portal may use a separate Helm release from the main Ping Identity deployment.

## 4.3 Deployment Status

```bash
oc get deployments -n "$NAMESPACE"
```

Example:

```text
NAME                    READY   UP-TO-DATE   AVAILABLE
<pf-admin-deployment>   1/1     1            1
<pf-engine-deployment>  1/1     1            1
<keycloak-deployment>   1/1     1            1
customer-portal-ui      1/1     1            1
customer-portal-api     1/1     1            1
```

## 4.4 Pod Status

```bash
oc get pods -n "$NAMESPACE" -o wide
```

Example:

```text
NAME                         READY   STATUS    RESTARTS
<pf-admin-pod>                1/1     Running   0
<pf-engine-pod>               1/1     Running   0
<keycloak-pod>                1/1     Running   0
<customer-portal-ui-pod>      1/1     Running   0
<customer-portal-api-pod>     1/1     Running   0
```

Expected status:

- `Running` for application pods.
- `Ready` replicas matching the expected deployment replica count.
- `Complete` for successfully completed Jobs.

## 4.5 OpenShift Routes

Retrieve routes dynamically:

```bash
oc get routes -n "$NAMESPACE" -o wide
```

The administrator should identify and record the following routes:

| Component | Route |
|---|---|
| PingFederate Admin | `https://<pf-admin-route>` |
| PingFederate Engine | `https://<pf-engine-route>` |
| Keycloak | `https://<keycloak-route>` |
| Customer Portal UI | `https://<portal-ui-route>` |
| Customer Portal API | `https://<portal-api-route>` |

**Important:** Use the PingFederate Engine route for application authentication. Do not configure the portal to use the PingFederate Admin route.

## 4.6 Endpoint Verification

Set the actual route values:

```bash
export PF_ENGINE="https://<pf-engine-route>"
export KEYCLOAK="https://<keycloak-route>"
export PORTAL_UI="https://<portal-ui-route>"
export PORTAL_API="https://<portal-api-route>"
```

### PingFederate OIDC Discovery

```bash
curl -sS \
  "$PF_ENGINE/.well-known/openid-configuration" | jq .
```

### PingFederate JWKS

```bash
curl -sS \
  "$PF_ENGINE/pf/JWKS" | jq .
```

### Keycloak Realm Discovery

```bash
curl -sS \
  "$KEYCLOAK/realms/pingidentity-ciam/.well-known/openid-configuration" | jq .
```

### Customer Portal API Health

```bash
curl -i "$PORTAL_API/health"
```

### Customer Portal UI

```bash
curl -I "$PORTAL_UI"
```

Expected outcomes:

- OIDC discovery returns valid JSON metadata.
- JWKS returns the public signing keys.
- Keycloak discovery returns metadata for the intended realm.
- API health endpoint responds according to the application health-check contract.
- Portal UI route is reachable.

---

# 5. Post-Deployment Configuration

After successful deployment, complete the following configuration activities.

## 5.1 Verify Runtime Configuration

The Customer Portal frontend uses runtime configuration to identify the PingFederate authority and backend API.

Example:

```javascript
window.__APP_CONFIG__ = {
  "OIDC_AUTHORITY": "https://<pf-engine-route>",
  "OIDC_CLIENT_ID": "customer-portal-pf",
  "OIDC_REDIRECT_URI": "https://<portal-ui-route>/callback",
  "OIDC_POST_LOGOUT_REDIRECT_URI": "https://<portal-ui-route>/",
  "API_URL": "https://<portal-api-route>",
  "OIDC_SCOPE": "openid profile email"
};
```

Verify the runtime ConfigMap:

```bash
oc get configmap customer-portal-runtime -n "$NAMESPACE" -o yaml
```

Confirm that the values match the current OpenShift routes.

## 5.2 Configure Backend Token Validation

The API must validate tokens issued by PingFederate.

Example configuration:

```json
{
  "issuer": "https://<pf-engine-route>",
  "jwksUri": "https://<pf-engine-route>/pf/JWKS",
  "audience": "customer-portal-api",
  "rolesClaim": "roles",
  "corsOrigin": "https://<portal-ui-route>"
}
```

Validate the following:

- Issuer matches the PingFederate Engine issuer.
- JWKS URI points to the correct public signing keys.
- Audience matches `customer-portal-api`.
- Roles claim is configured as `roles`.
- CORS origin matches the Customer Portal UI route.

## 5.3 Configure Keycloak Realm and Users

Keycloak realm:

```text
pingidentity-ciam
```

Create or verify the following application roles:

| Role | Description |
|---|---|
| `CUSTOMER` | Customer access |
| `SUPPORT_AGENT` | Customer support access |
| `BUSINESS_MANAGER` | Business reporting access |
| `APPLICATION_ADMIN` | Application administration |

Create test users and assign the appropriate realm roles.

## 5.4 Configure PingFederate Identity Provider Connection

Verify the Keycloak IdP connection in PingFederate.

Example connection:

```text
Keycloak-IdP
```

Verify:

1. Keycloak realm issuer URL.
2. OIDC client configuration.
3. Authorization endpoint.
4. Token endpoint.
5. JWKS endpoint.
6. Authentication policy connection.
7. Attribute contract mapping.

Map the required user attributes:

| Keycloak attribute | PingFederate contract attribute |
|---|---|
| `sub` | `subject` |
| `email` | `email` |
| `email_verified` | `email_verified` |
| `given_name` | `given_name` |
| `family_name` | `family_name` |
| `name` | `name` |
| `preferred_username` | `preferred_username` |
| Realm roles | `roles` |

## 5.5 Configure PingFederate OAuth Client

Example OAuth client:

```text
Client ID: customer-portal-pf
Grant Type: Authorization Code
Scope: openid profile email
Audience: customer-portal-api
```

Verify:

- Redirect URI exactly matches the frontend callback URL.
- Post-logout redirect URI is registered where applicable.
- Correct OIDC policy is associated.
- Correct Access Token Manager is associated.
- Token issuer and audience are configured correctly.
- Token signing configuration and JWKS are consistent.
- Roles are included in the access token.

Expected token claims:

| Claim | Expected value |
|---|---|
| `iss` | PingFederate Engine issuer |
| `aud` | `customer-portal-api` |
| `sub` | Stable user identifier |
| `preferred_username` | Keycloak username |
| `email` | User email |
| `roles` | Application realm roles |

Infrastructure roles such as `default-roles-pingidentity-ciam`, `offline_access`, and `uma_authorization` should not be treated as application permissions.

## 5.6 TLS Certificate Trust

Ensure the Customer Portal API trusts the certificate chain used by PingFederate.

For a private development CA:

- Obtain the correct CA certificate chain.
- Mount the CA bundle into the API container.
- Configure `NODE_EXTRA_CA_CERTS` to point to the mounted CA bundle.
- Restart the API deployment and verify OIDC discovery and JWKS connectivity.

Do not disable TLS certificate verification in production.

---

# 6. Administrator Verification – Customer Login

The administrator must validate the complete authentication and authorization process using multiple accounts.

## 6.1 Test Account Matrix

Create the following test accounts in the Keycloak realm `pingidentity-ciam`.

| Username | Realm Role | Expected Access |
|---|---|---|
| `alice` | `CUSTOMER` | Customer APIs |
| `support1` | `SUPPORT_AGENT` | Support APIs |
| `manager1` | `BUSINESS_MANAGER` | Reporting APIs |
| `appadmin1` | `APPLICATION_ADMIN` | Administration APIs |
| `negative-test` | No application role | No protected APIs |

Use secure, unique passwords for each account. Do not store test passwords in this repository.

## 6.2 Customer Login Verification Procedure

Repeat the following procedure for each test account.

1. Open a new private/incognito browser window.
2. Access the Customer Portal UI route.
3. Select **Login**.
4. Verify that the browser redirects to PingFederate.
5. Verify that PingFederate redirects authentication to Keycloak.
6. Enter the current test account credentials.
7. Complete MFA or consent if configured.
8. Verify successful redirection to the Customer Portal callback URL.
9. Verify that the portal displays the correct authenticated user.
10. Verify that the user's application role is retrieved.
11. Access the API or portal feature permitted for the user's role.
12. Attempt to access an API or feature not permitted for that role.
13. Sign out and close the private window before testing the next account.

Use a separate private browser session for each account to prevent an existing Keycloak SSO session from authenticating the next test user.

## 6.3 Verify Authenticated User Information

The Customer Portal API exposes the identity endpoint:

```text
GET /api/me
```

Example request:

```bash
curl -i "$PORTAL_API/api/me" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Do not print or publish the access token.

Expected response example:

```json
{
  "sub": "<stable-user-subject>",
  "username": "alice",
  "email": "alice.customer1@example.com",
  "name": "Alice Customer1",
  "roles": [
    "CUSTOMER"
  ]
}
```

The API should return the authenticated user's identity and normalized application roles.

## 6.4 Role-Based Access Control Verification

Example API authorization matrix:

| User Role | Customer API | Support API | Reports API | Admin API |
|---|---:|---:|---:|---:|
| CUSTOMER | 200 | 403 | 403 | 403 |
| SUPPORT_AGENT | 403 | 200 | 403 | 403 |
| BUSINESS_MANAGER | 403 | 403 | 200 | 403 |
| APPLICATION_ADMIN | 403* | 403* | 403* | 200 |
| No application role | 403 | 403 | 403 | 403 |

`200` indicates authorized access.

`403` indicates that the API correctly denied access.

The matrix represents a least-privilege example. Adjust it only when the application's approved authorization policy explicitly grants additional permissions.

## 6.5 Administrator Acceptance Criteria

The deployment is considered functionally validated when:

- Each test account can authenticate through PingFederate and Keycloak.
- The portal displays the correct authenticated identity.
- The API returns the expected user information through `/api/me`.
- The expected application roles appear in the API response.
- Users can access only the resources permitted by their roles.
- Unauthorized API requests return HTTP 403.
- Invalid or expired tokens are rejected by the API.

---

# 7. Troubleshooting

| Issue | Recommended checks |
|---|---|
| Pod stuck in Pending | Namespace quota, node capacity, PVC and scheduling events |
| ImagePullBackOff | Image name, registry access and image pull secrets |
| CrashLoopBackOff | Pod logs, environment variables and mounted configuration |
| Route returns 503 | Route target, Service selector, port and pod readiness |
| OIDC redirect URI error | Exact callback URI in frontend and PingFederate client |
| Missing roles in token | Keycloak role assignment, protocol mapper and PingFederate contract mapping |
| API returns 401 | Token expiry, issuer, signature, audience and JWKS |
| API returns 403 | User roles and API authorization policy |
| TLS certificate error | Correct CA chain and API trust configuration |

Useful commands:

```bash
oc get pods -n "$NAMESPACE" -o wide

oc get events -n "$NAMESPACE" \
  --sort-by=.lastTimestamp

oc describe pod <pod-name> -n "$NAMESPACE"

oc logs deployment/customer-portal-api -n "$NAMESPACE"

oc logs deployment/customer-portal-ui -n "$NAMESPACE"

helm list -n "$NAMESPACE"

helm status "$RELEASE" -n "$NAMESPACE"
```

---

# 8. Deployment Completion Checklist

| Activity | Status |
|---|---|
| Red Hat Sandbox registration and console login | [ ] |
| OpenShift namespace retrieved | [ ] |
| Ping Identity account registration | [ ] |
| Ping Identity DevOps credentials generated | [ ] |
| Git, Helm, oc and Python 3 verified | [ ] |
| OpenShift CLI login successful | [ ] |
| Deployment repository cloned | [ ] |
| Deployment script executed successfully | [ ] |
| Ping Identity products deployed | [ ] |
| Keycloak deployed | [ ] |
| Customer Portal UI and API deployed | [ ] |
| Helm releases verified | [ ] |
| Pods and deployments healthy | [ ] |
| Services and Routes verified | [ ] |
| PingFederate OIDC discovery and JWKS verified | [ ] |
| Keycloak realm and roles configured | [ ] |
| PingFederate OAuth client configured | [ ] |
| Frontend and backend runtime configuration verified | [ ] |
| TLS trust verified | [ ] |
| Multiple customer accounts tested | [ ] |
| RBAC positive and negative tests completed | [ ] |

---

# 9. Environment Handover

Record the actual environment details after deployment.

| Parameter | Deployed value |
|---|---|
| OpenShift cluster | `<cluster-api-url>` |
| Namespace | `<namespace>` |
| Git revision | `<commit-id>` |
| Deployment release input | `<release>` |
| PingFederate Admin route | `<pf-admin-route>` |
| PingFederate Engine route | `<pf-engine-route>` |
| Keycloak route | `<keycloak-route>` |
| Keycloak realm | `pingidentity-ciam` |
| Customer Portal UI route | `<portal-ui-route>` |
| Customer Portal API route | `<portal-api-route>` |
| Deployment status | `<status>` |
| Login validation | `<pass/fail>` |
| RBAC validation | `<pass/fail>` |

---

# 10. Security and Documentation Guidelines

- Never commit Ping Identity DevOps keys, OpenShift tokens or application secrets.
- Never publish access tokens, refresh tokens, cookies or authorization codes.
- Use HTTPS for all externally exposed application and identity endpoints.
- Keep PingFederate Admin access restricted to authorized administrators.
- Use the PingFederate Engine route for application OIDC traffic.
- Enforce authorization at the backend API.
- Use separate test accounts to validate role-specific access.
- Record actual deployment versions and route names for every environment.
- Attach only sanitized deployment logs and test evidence to Confluence.

**End of deployment guide.**
