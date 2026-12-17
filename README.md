# Ping Identity CIAM – OpenShift Deployment Guide

## 1. Overview

This document describes the end-to-end deployment and post-deployment configuration process for the Ping Identity CIAM environment running on Red Hat OpenShift.

The deployment includes the following components:

- **Keycloak** – Internal Identity Provider.
- **PingFederate** – Identity Broker and OAuth 2.0 / OpenID Connect Authorization Server.
- **Customer Portal** – Application integrated with PingFederate for authentication.
- **OpenShift** – Container orchestration and application hosting platform.
- **Helm** – Deployment and configuration management.

This guide covers:

1. Default credentials and supporting documentation.
2. Ubuntu workstation utility installation.
3. OpenShift authentication and project verification.
4. Helm deployment execution.
5. Post-deployment PingFederate and Keycloak configuration.
6. Application integration and end-to-end authentication validation.

---

## 2. Supporting Documentation

Review the following documents before starting the deployment.

| Document | Purpose |
|---|---|
| [DEFAULT_CREDENTIALS.md](https://github.com/ramunakerikanti-cloud/deployment-ping/blob/main/documentation/DEFAULT_CREDENTIALS.md) | Default application, administrator and test-user credentials. |
| [PREREQUISITE_GUIDE.md](https://github.com/ramunakerikanti-cloud/deployment-ping/blob/main/documentation/PREREQUISITE_GUIDE.md) | Detailed workstation, infrastructure, access and deployment prerequisites. |
| [README-PING-DEPLOY.md](https://github.com/ramunakerikanti-cloud/deployment-ping/blob/main/documentation/README-PING-DEPLOY.md) | Detailed Ping Identity deployment process and configuration instructions. |

**Important:** Refer to `DEFAULT_CREDENTIALS.md` for the approved test credentials. Do not store passwords, client secrets, or OpenShift access tokens in this README or commit them to Git.

---

## 3. Ubuntu Workstation – Utility Installation

The following utilities are required to execute the deployment and validate the OpenShift environment.

### 3.1 Update Ubuntu packages

```bash
sudo apt update
sudo apt upgrade -y
```

### 3.2 Install basic utilities

```bash
sudo apt install -y \
  git \
  curl \
  wget \
  unzip \
  zip \
  jq \
  python3 \
  python3-pip \
  python3-venv \
  openssl \
  ca-certificates \
  tar \
  gzip \
  make \
  vim
```

### 3.3 Verify installed utilities

```bash
git --version
curl --version
wget --version
jq --version
python3 --version
pip3 --version
openssl version
```

### 3.4 Install OpenShift CLI (`oc`)

Download the OpenShift client matching the target cluster's supported version.

```bash
mkdir -p ~/tools/openshift
cd ~/tools/openshift

# Download the stable OpenShift client archive.
curl -LO https://downloads-openshift-console.apps.rm3.7wse.p1.openshiftapps.com/amd64/linux/oc.tar

# Extract the client.
tar -xvf oc.tar

# Install the binary.
sudo install -m 0755 oc /usr/local/bin/oc
```

If the download endpoint above is unavailable, use the official OpenShift client download page and select the appropriate Linux client version:

https://mirror.openshift.com/pub/openshift-v4/clients/ocp/

Verify:

```bash
oc version --client
```

**Version compatibility:** Use an `oc` client version supported by the target OpenShift cluster. Check the cluster version after authentication.

### 3.5 Install Helm 3

Helm is used to install and manage the CIAM application components.

```bash
curl -fsSL -o get_helm.sh \
  https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3

chmod 700 get_helm.sh
./get_helm.sh
```

Verify:

```bash
helm version
```

### 3.6 Verify the complete utility installation

```bash
for cmd in git curl wget jq python3 pip3 openssl oc helm; do
    if command -v "$cmd" >/dev/null 2>&1; then
        printf "%-12s %s\n" "$cmd" "INSTALLED"
    else
        printf "%-12s %s\n" "$cmd" "MISSING"
    fi
done
```
###  4 – Validate Keycloak Redirect URI Length

> ⚠️ **WARNING: Redirect URI MUST NOT EXCEED 255 CHARACTERS**

During Keycloak realm migration, the generated PingFederate `identity-broker` redirect URI must be validated before importing the migrated realm.

**Validation requirements:**

- Maximum configured redirect URI length: **255 characters**.
- 255 characters: PASS.
- More than 255 characters: FAIL.
- Validate redirect URIs across all Keycloak clients, not only `identity-broker`.
- Do not truncate or manually modify the generated callback URI.
- Do not generate or overwrite the migrated realm JSON if validation fails.

**Example validation results:**

| Redirect URI length | Status |
|---:|---|
| 240 | PASS |
| 255 | PASS |
| 256 | FAIL – EXCEEDS THRESHOLD |
| 270 | FAIL – EXCEEDS THRESHOLD |

**If validation fails:**

1. Identify the affected Keycloak client and redirect URI.
2. Review the generated PingFederate callback URL.
3. Verify the Keycloak issuer URL and PingFederate Engine hostname.
4. Check whether unnecessarily long OpenShift route hostnames are contributing to the URI length.
5. Reduce hostname length where possible without changing the issuer identity or callback structure.
6. Re-run the migration utility and confirm that all redirect URI validations pass.

**Deployment gate:** Do not import the migrated Keycloak realm until redirect URI length validation passes.

**Important:** The 255-character threshold is the validation policy enforced by this migration utility. It should not be interpreted as a universal Keycloak platform limit.

---

## 5. Repository Setup

Clone the deployment repository or update the existing local repository.

```bash
if [ -d "deployment-ping/.git" ]; then
    echo "Repository already exists. Updating local repository."
    cd deployment-ping
    git pull --ff-only
else
    git clone https://github.com/ramunakerikanti-cloud/deployment-ping.git
    cd deployment-ping
fi
```

Verify the repository contents:

```bash
pwd
git status
ls -la
```

Review the prerequisite and deployment documentation before proceeding.

---

## 6. Pre-Deployment Process

### Step 1 – Load deployment credentials

Load the local credentials file:

```bash
source ~/pingidentity-creds
```

Verify that the required environment variables are available without printing their secret values.

```bash
env | cut -d= -f1 | grep -E 'PING|KEYCLOAK|OPENSHIFT|OCP'
```

The credentials file should be protected and must not be committed to Git.

### Step 2 – Authenticate to OpenShift

Log in using an OpenShift API token.

```bash
oc login \
  --token='sha256~REPLACE_WITH_TOKEN' \
  --server='<openshift cluster Hostname>'
```

Replace `REPLACE_WITH_TOKEN` with the actual token issued by the OpenShift console.

Alternatively, copy the complete login command from the OpenShift console's **Copy login command** section.

**Security note:** Treat the token as a password. Do not paste it into source files, README documents, shell scripts, or Git commits.

### Step 3 – Verify OpenShift authentication

```bash
oc whoami
oc whoami --show-server
oc version
```

Confirm that:

- The authenticated user is correct.
- The API server is the expected cluster.
- The client can communicate with the OpenShift API.

### Step 4 – Verify the active project / namespace

List the accessible projects:

```bash
oc projects
```

Select the target namespace:

```bash
oc project ramunakerikanti-clou-dev
```

Verify the active namespace:

```bash
oc project
oc project -q
```

Set the deployment variables:

```bash
export NAMESPACE=ramunakerikanti-clou-dev
export RELEASE=ciam
```

Validate the selected values:

```bash
echo "Namespace    : $NAMESPACE"
echo "Helm Release : $RELEASE"

oc get namespace "$NAMESPACE"
```

### Step 5 – Verify the existing Helm release

```bash
helm list -n "$NAMESPACE"
```

Check whether the intended release already exists.

Inspect the release when applicable:

```bash
helm status "$RELEASE" -n "$NAMESPACE"
```

This helps identify an existing deployment before initiating an upgrade or installation.

---

## 7. Deployment Execution

### Step 1 – Initiate deployment

From the repository root, execute:

```bash
NAMESPACE=ramunakerikanti-clou-dev RELEASE=ciam ./deployment.sh
```

The deployment script is responsible for initiating the configured Helm deployment process.

### Step 2 – Monitor deployment execution

Check the running pods:

```bash
oc get pods -n "$NAMESPACE" -o wide
```

Check deployments and deployment configurations:

```bash
oc get deployments -n "$NAMESPACE"
oc get deploymentconfigs -n "$NAMESPACE"
```

Check services:

```bash
oc get services -n "$NAMESPACE"
```

Check OpenShift routes:

```bash
oc get routes -n "$NAMESPACE"
```

Check Helm release status:

```bash
helm status "$RELEASE" -n "$NAMESPACE"
```

### Step 3 – Review application logs

Identify the relevant pod:

```bash
oc get pods -n "$NAMESPACE"
```

Inspect application logs:

```bash
oc logs <POD_NAME> -n "$NAMESPACE" --tail=200
```

For a previous container instance:

```bash
oc logs <POD_NAME> -n "$NAMESPACE" --previous
```

Review logs for startup errors, configuration failures, database connection problems, certificate errors, and authentication integration issues.

---

## 8. Post-Deployment Configuration

Complete the following configuration steps after the Helm deployment has finished successfully.

### Step 1 – Log in to the PingFederate Admin Console

Open the PingFederate Admin Console using the admin route discovered from the active OpenShift namespace.

```bash
oc get routes -n "$NAMESPACE"
```

Identify the PingFederate Admin route and open it in a browser.

Authenticate using the configured administrator credentials.

### Step 2 – Replicate PingFederate configuration across the cluster

After validating the configuration on the administrative node:

1. Open the PingFederate cluster management section.
2. Review the cluster status.
3. Initiate configuration replication to the required cluster nodes.
4. Confirm that replication completes successfully.
5. Verify that the PingFederate Engine nodes are operational.

Do not proceed with application authentication testing until the required configuration has been replicated successfully.

### Step 3 – Generate a new Keycloak client secret

Log in to the Keycloak Admin Console.

Navigate to:

1. Select the `pingidentity-ciam` realm.
2. Open **Clients**.
3. Select the `identity-broker` client.
4. Open the **Credentials** tab.
5. Generate or regenerate the client secret, as required.

Copy the newly generated secret securely.

**Important:** Regenerating a client secret invalidates the previous secret. The corresponding PingFederate configuration must be updated before authentication can succeed.

### Step 4 – Update the Keycloak secret in PingFederate

Log in to the PingFederate Admin Console.

Navigate to the configured Keycloak Identity Provider connection:

1. Open **Identity Provider Connections**.
2. Select `Keycloak-IdP`.
3. Locate the OIDC client authentication configuration.
4. Replace the previous `identity-broker` client secret with the newly generated Keycloak secret.
5. Save the configuration.
6. Verify the connection configuration.

Validate that the configured issuer, authorization endpoint, token endpoint, and client ID correspond to the target Keycloak realm.

### Step 5 – Verify the PingFederate OpenID Connect discovery endpoint

Retrieve the PingFederate Engine route:

```bash
oc get routes -n "$NAMESPACE"
```

Open the discovery endpoint in a browser:

```text
https://<PINGFEDERATE-ENGINE-ROUTE>/.well-known/openid-configuration
```

Confirm that the discovery document returns valid JSON.

Validate the following metadata fields:

- `issuer`
- `authorization_endpoint`
- `token_endpoint`
- `jwks_uri`
- `userinfo_endpoint`, when configured
- `end_session_endpoint`, when configured

Confirm that the endpoint URLs reference the current deployment environment and not the previous OpenShift namespace or cluster.

**Note:** Use the exact discovery URL configured in the Customer Portal. Do not assume that every application integration uses the same metadata path.

### Step 6 – Configure Customer Portal CORS in PingFederate

The Customer Portal frontend origin must be permitted by the PingFederate OAuth Authorization Server CORS configuration.

Navigate to:

1. PingFederate Admin Console.
2. **OAuth Server Settings**.
3. **CORS Settings** or the corresponding CORS configuration section.
4. Add the Customer Portal frontend origin.

Example:

```text
https://<CUSTOMER-PORTAL-ROUTE>
```

Use the exact browser origin, including the scheme and hostname. Do not add an application path or trailing slash unless the configuration specifically requires it.

Save the configuration and verify that the Customer Portal origin is present.

### Step 7 – Access the Customer Portal

Retrieve the Customer Portal route:

```bash
oc get routes -n "$NAMESPACE"
```

Open the Customer Portal URL:

```text
https://<CUSTOMER-PORTAL-ROUTE>
```

Verify that:

- The application loads successfully.
- The login action redirects to PingFederate.
- PingFederate initiates the configured Keycloak Identity Provider flow.
- The browser returns to the Customer Portal after successful authentication.

### Step 9 – Validate internal Keycloak authentication

During the login flow, verify that the application redirects to the internal Keycloak Identity Provider configured in PingFederate.

For the test environment, validate the configured `example.com` test-user login experience.

Use the default test-user credentials documented in:

[DEFAULT_CREDENTIALS.md](https://github.com/ramunakerikanti-cloud/deployment-ping/blob/main/documentation/DEFAULT_CREDENTIALS.md)

Verify that:

1. The test user can authenticate successfully.
2. Keycloak returns the expected authentication response.
3. PingFederate completes the broker authentication flow.
4. The browser redirects to the Customer Portal.
5. The application receives the expected OIDC tokens and claims.
6. The authenticated user is displayed correctly in the application.

Do not assume that a successful Keycloak login alone confirms the complete integration. Validate the full browser authentication flow through PingFederate and the Customer Portal.

---

## 10. End-to-End Validation Checklist

Use this checklist to confirm deployment and integration readiness.

### OpenShift and Helm

- [ ] Ubuntu utilities installed.
- [ ] OpenShift CLI and Helm installed.
- [ ] OpenShift authentication successful.
- [ ] Correct OpenShift cluster selected.
- [ ] Correct namespace selected.
- [ ] Helm release deployed successfully.
- [ ] Required pods are running.
- [ ] Services and routes are available.
- [ ] Application logs reviewed.

### PingFederate

- [ ] Admin Console accessible.
- [ ] Configuration replication completed.
- [ ] Engine nodes operational.
- [ ] `Keycloak-IdP` connection configured.
- [ ] Updated Keycloak client secret saved.
- [ ] OIDC discovery endpoint accessible.
- [ ] Discovery metadata references the current environment.
- [ ] Customer Portal origin configured in CORS.

### Keycloak

- [ ] Keycloak Admin Console accessible.
- [ ] `pingidentity-ciam` realm available.
- [ ] `identity-broker` client configured.
- [ ] Client secret generated.
- [ ] Test-user authentication successful.

### Customer Portal

- [ ] Customer Portal route accessible.
- [ ] Login redirects to PingFederate.
- [ ] Keycloak authentication completes.
- [ ] PingFederate broker authentication completes.
- [ ] Application callback succeeds.
- [ ] Expected user identity and claims are available.
- [ ] End-to-end login validation completed.

---

## 11. Troubleshooting Commands

### Check pods and events

```bash
oc get pods -n "$NAMESPACE"
oc get events -n "$NAMESPACE" --sort-by=.lastTimestamp
```

### Check application logs

```bash
oc logs <POD_NAME> -n "$NAMESPACE" --tail=500
```

### Search logs for common failures

```bash
oc logs <POD_NAME> -n "$NAMESPACE" --tail=1000 |
grep -iE -A5 -B5 \
'error|exception|failed|failure|timeout|connection refused|certificate|unauthorized|forbidden'
```

### Check routes and services

```bash
oc get routes -n "$NAMESPACE" -o wide
oc get services -n "$NAMESPACE"
```

### Check Helm release

```bash
helm list -n "$NAMESPACE"
helm status "$RELEASE" -n "$NAMESPACE"
helm history "$RELEASE" -n "$NAMESPACE"
```

### Check the active OpenShift context

```bash
oc whoami
oc whoami --show-server
oc project
```

---

## 12. Deployment Completion Criteria

The deployment can be considered complete when:

1. The Helm release is deployed successfully.
2. All required OpenShift workloads are healthy.
3. PingFederate configuration is replicated across the cluster.
4. Keycloak and PingFederate client credentials are synchronized.
5. PingFederate OIDC discovery metadata is accessible and references the current environment.
6. Customer Portal CORS configuration is correct.
7. The Customer Portal login flow completes successfully through PingFederate and Keycloak.
8. The application receives the expected user identity and claims.

For detailed prerequisites, credentials, and Ping Identity deployment instructions, refer to the supporting documentation in Section 2.

---

**Repository:** https://github.com/ramunakerikanti-cloud/deployment-ping

**Deployment command:**

```bash
NAMESPACE=ramunakerikanti-clou-dev RELEASE=ciam ./deployment.sh
```
