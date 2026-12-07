# Default Credentials & Secrets – Customer Access Portal

## 1. Purpose

This document provides a reference for the default administrative credentials, test-user accounts, and integration secrets used by the Customer Access Portal deployment.

The environment includes:

- PingFederate
- Keycloak
- PingDirectory
- Customer Access Portal (Frontend and Backend)
- OpenShift deployment components

> **Security Warning:** This document contains sensitive credentials. Do not commit actual passwords, client secrets, API keys, or private keys to a public GitHub repository. Keep the populated credential inventory in a secure location. A sanitized version can be maintained in the repository.

---

## 2. PingFederate Credentials

| Component | Username | Password | Purpose |
|---|---|---|---|
| PingFederate Admin Console | Administrator | `2FederateM0re` | Access PingFederate Admin Console |

**Admin Console URL:**

```text
https://<pingfederate-admin-route>
```

**Configuration responsibilities:**

- Configure IdP connections.
- Configure OAuth clients.
- Configure authentication policies.
- Configure access token mappings.
- Configure attribute and policy contract mappings.
- Manage cluster replication.

---

## 3. Keycloak Credentials

### 3.1 Keycloak Administrator

| Component | Username | Password | Purpose |
|---|---|---|---|
| Keycloak Admin Console | `admin` | `admin` | Keycloak administrator access |

**Admin Console URL:**

```text
https://<keycloak-route>/admin
```

### 3.2 Keycloak Realm

| Property | Value |
|---|---|
| Realm | `pingidentity-ciam` |
| Identity Provider Integration | PingFederate |
| Application Client | `identity-portal` |

### 3.3 Keycloak Test Users

The following users are available for customer authentication testing.

| Username | Password | Purpose |
|---|---|---|
| `alice` | Refer to default secrets files | Customer login testing |
| `bob` | Refer to default secrets files | Customer login testing |

The actual passwords must be retrieved from the project's default secrets/configuration files.

### 3.4 Keycloak Realm Roles

The following application roles are used for role-based access testing.

| Role | Description |
|---|---|
| `CUSTOMER` | Standard customer access |
| `SUPPORT_AGENT` | Customer support access |
| `BUSINESS_MANAGER` | Business management access |
| `APPLICATION_ADMIN` | Application administration access |

Check the Keycloak user **Role Mapping** section to verify the assigned roles.

---

## 4. Keycloak–PingFederate Integration Secret

The Keycloak client secret is used by PingFederate when communicating with the Keycloak identity provider.

| Property | Value |
|---|---|
| Keycloak Realm | `pingidentity-ciam` |
| Keycloak Client | `identity-portal` |
| Secret | Generated in Keycloak |
| PingFederate Connection | `Keycloak-IDP` |
| PingFederate Configuration | Authentication → IdP Connections → Keycloak-IDP → General Info |

### Secret generation procedure

1. Log in to Keycloak as administrator.
2. Select the `pingidentity-ciam` realm.
3. Navigate to **Clients**.
4. Open the `identity-portal` client.
5. Select **Credentials**.
6. Generate or retrieve the client secret.
7. Update the secret in PingFederate under the `Keycloak-IDP` connection.
8. Save and replicate the PingFederate configuration.

**Note:** This is a generated integration secret, not a fixed default password. Store the actual value in a secure secrets manager.

---

## 5. Additional Credentials to Verify

The following credentials may also be required by the deployment, depending on the repository configuration and enabled components.

| Component | Credential / Secret | Current status |
|---|---|---|
| PingDirectory | Directory administrator password | Verify deployment secrets |
| PingDirectory | LDAP bind account/password | Verify data store configuration |
| PingFederate | Keycloak IdP client secret | Generated during post-deployment configuration |
| Keycloak | Bootstrap administrator password | `admin` / `admin` as provided |
| Keycloak | Application client secret | Check `identity-portal` client credentials |
| Customer Access Portal | OAuth client ID | Verify frontend runtime configuration |
| Customer Access Portal | Backend API credentials, if applicable | Verify application configuration |
| OpenShift | Cluster login credentials/token | Supplied during OpenShift login |
| Ping Identity DevOps | DevOps API key or access token | Supplied through deployment environment |
| TLS | Certificates and private keys | Verify certificate and secret configuration |

Do not assume that every listed credential is enabled or required in every deployment. Confirm against the actual Helm values, deployment script, Kubernetes Secrets, and application configuration.

---

## 6. OpenShift Secret Verification

To identify secrets deployed in the OpenShift namespace:

```bash
oc project letter4john13-dev

oc get secrets
```

Inspect a particular Secret's metadata and keys:

```bash
oc describe secret <secret-name>
```

To inspect the names of the data keys without displaying their values:

```bash
oc get secret <secret-name> \
  -o go-template='{{range $k,$v := .data}}{{printf "%s\n" $k}}{{end}}'
```

Avoid printing decoded secret values in terminal logs, screenshots, or shared deployment output.

---

## 7. Credential Management Recommendations

1. Change default administrator passwords before using the environment beyond a disposable lab.
2. Do not use default credentials in production.
3. Keep secrets outside source control.
4. Use OpenShift Secrets or an approved external secrets manager.
5. Rotate the Keycloak client secret whenever required and update the corresponding PingFederate configuration.
6. Restrict access to administrative accounts.
7. Avoid sharing administrator credentials with customer test accounts.
8. Use separate credentials for development, testing, and production environments.
9. Remove or disable test accounts when they are no longer needed.

---

## 8. Credential Verification Checklist

- [ ] PingFederate Admin Console credentials verified.
- [ ] Keycloak administrator credentials verified.
- [ ] Keycloak realm `pingidentity-ciam` available.
- [ ] Keycloak test user `alice` available.
- [ ] Keycloak test user `bob` available.
- [ ] Test-user passwords verified from the default secrets files.
- [ ] Keycloak realm roles verified.
- [ ] `identity-portal` client available.
- [ ] Keycloak client secret configured in PingFederate.
- [ ] PingDirectory credentials verified, if applicable.
- [ ] OpenShift Secrets reviewed.
- [ ] No real credentials committed to public GitHub.

---

**Document purpose:** Development and deployment reference for the Customer Access Portal lab environment.

**Important:** The credentials listed here are environment-specific defaults. They must not be treated as production credentials.
