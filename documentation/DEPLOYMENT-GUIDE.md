# Customer Access Portal – Deployment Guide

## 1. Overview

This guide explains how to deploy the Ping Identity environment and Customer Access Portal on Red Hat OpenShift, complete PingFederate cluster replication, configure the Keycloak client secret in PingFederate, and verify customer authentication.

### Deployment sequence

1. Clone the deployment repository.
2. Deploy Ping Identity components and the Customer Access Portal.
3. Replicate the PingFederate cluster configuration.
4. Generate the Keycloak client secret.
5. Update the Keycloak IdP connection in PingFederate.
6. Access the Customer Access Portal.
7. Authenticate using users configured in the `pingidentity-ciam` Keycloak realm.

---

## 2. Deploy the environment

### Step 1 – Clone the repository

```bash
git clone https://github.com/ramunakerikanti-cloud/deployment-ping
```

### Step 2 – Navigate to the repository

```bash
cd deployment-ping
```

### Step 3 – Execute the deployment script

Run the deployment script with your OpenShift namespace and Helm release name.

```bash
NAMESPACE=letter4john13-dev RELEASE=authentication-ciam ./deployment.sh
```

**Deployment parameters**

| Parameter | Example | Description |
|---|---|---|
| `NAMESPACE` | `letter4john13-dev` | OpenShift project/namespace |
| `RELEASE` | `authentication-ciam` | Helm release name |
| `deployment.sh` | `./deployment.sh` | Deployment entry point |

Allow the deployment script to complete. Review its output for deployment status, pod status, services, routes, and any errors.

### Step 4 – Verify the OpenShift deployment

Check the deployed resources:

```bash
oc project letter4john13-dev

oc get pods
oc get svc
oc get routes
oc get deployments
```

Check that the required application pods are running and that the expected routes have been created.

---

## 3. PingFederate Cluster Replication

After deployment, log in to the PingFederate Admin Console.

The attached screenshot shows three important notifications:

- **License Warning:** The license is approaching its expiration date.
- **Cluster Warning:** One or more cluster nodes are `Out-of-date` or `Failed`.
- **Replication Warning:** The configuration has not been replicated or has changed since the last replication.

### Step 1 – Open Cluster Management

From the PingFederate Admin Console:

1. Log in to the PingFederate Admin Console.
2. Navigate to **System**.
3. Open **Cluster Management**.
4. Review the status of the cluster nodes.

### Step 2 – Verify cluster node status

Check each node for its current status.

| Status | Meaning | Required action |
|---|---|---|
| Up-to-date | Node has the current configuration | No action required |
| Out-of-date | Node has not received the latest configuration | Review and replicate |
| Failed | Node replication or communication has failed | Investigate the node before proceeding |

### Step 3 – Replicate the configuration

1. Review the cluster configuration.
2. Confirm that the required nodes are available and healthy.
3. Use the available replication action in Cluster Management to replicate the current configuration.
4. Wait for replication to complete.
5. Refresh the Cluster Management page.
6. Confirm that the nodes report the expected status.

**Expected result:** The latest PingFederate configuration is replicated across the cluster, and the replication warning is cleared.

> Important: Do not ignore failed or out-of-date nodes. Investigate node connectivity and replication errors before considering the cluster healthy.

### License warning

The screenshot indicates that the PingFederate license is approaching its expiration date on **January 1, 2027**. Verify the license status and arrange a valid license before expiration.

---

## 4. Generate the Keycloak Client Secret

After the PingFederate cluster is replicated, generate the client secret for the Keycloak client.

### Step 1 – Log in to Keycloak

Open the Keycloak Admin Console using the deployed Keycloak route.

Log in with the Keycloak administrator account.

### Step 2 – Select the realm

1. Open the realm selector.
2. Select:

   `pingidentity-ciam`

### Step 3 – Open the identity-portal client

1. Navigate to **Clients**.
2. Search for and open:

   `identity-portal`

3. Open the **Credentials** tab.

### Step 4 – Generate the client secret

1. Locate the client secret section.
2. Generate or regenerate the client secret using the available Keycloak action.
3. Copy the generated secret.
4. Store it securely for the next configuration step.

**Important:** Keep the generated secret confidential. Do not commit it to GitHub, README files, source code, or configuration files stored in a public repository.

---

## 5. Configure the Keycloak Client Secret in PingFederate

The generated Keycloak client secret must match the secret configured in the PingFederate Keycloak IdP connection.

### Step 1 – Log in to PingFederate

Open the PingFederate Admin Console.

### Step 2 – Navigate to the IdP connection

Follow this navigation path:

**Authentication → IdP Connections → Keycloak-IDP**

### Step 3 – Update the client secret

1. Open the **General Info** section.
2. Locate the **Client Secret** field.
3. Paste the client secret generated in Keycloak.
4. Save the configuration.

### Configuration reference

| Platform | Navigation | Configuration |
|---|---|---|
| Keycloak | Clients → identity-portal → Credentials | Generate and copy client secret |
| PingFederate | Authentication → IdP Connections → Keycloak-IDP → General Info | Update Client Secret |

### Step 4 – Replicate the updated configuration

If the PingFederate environment is clustered, replicate the updated configuration using **System → Cluster Management**.

Confirm that the cluster nodes have received the latest configuration.

**Expected result:** PingFederate has the correct client secret to communicate with the Keycloak identity provider.

---

## 6. Access the Customer Access Portal

After completing the PingFederate and Keycloak configuration, access the deployed Customer Access Portal.

Retrieve the application route from OpenShift:

```bash
oc get routes
```

Identify the Customer Access Portal frontend route and open it in a browser.

Example route format:

```text
https://<customer-access-portal-route>
```

The application should redirect the user to the configured authentication flow.

---

## 7. Verify Customer Login Using Keycloak Users

Use the test users configured in the Keycloak realm:

`pingidentity-ciam`

The default test-user credentials are documented in the repository's default secrets/configuration files.

### Login verification

1. Open the Customer Access Portal.
2. Select the login option.
3. Verify that the browser redirects to the configured PingFederate authentication flow.
4. PingFederate should use the `Keycloak-IDP` connection to authenticate the user against Keycloak.
5. Enter the credentials of a configured Keycloak test user.
6. Complete authentication.
7. Verify that the browser returns to the Customer Access Portal.
8. Confirm that the application displays the authenticated user's identity and expected access permissions.

### Expected authentication flow

```text
User
 |
 v
Customer Access Portal
 |
 v
PingFederate
 |
 v
Keycloak-IDP Connection
 |
 v
Keycloak: pingidentity-ciam
 |
 v
User Authentication
 |
 v
PingFederate
 |
 v
Customer Access Portal
 |
 v
Authenticated User Session
```

### Verify different user accounts

Test the configured Keycloak accounts individually.

| Test | Expected result |
|---|---|
| Valid customer account | Customer login succeeds |
| Valid support account | Support login succeeds |
| Valid business manager account | Business manager login succeeds |
| Valid application administrator account | Administrator login succeeds |
| Invalid username or password | Authentication is rejected |

The actual usernames and passwords must be taken from the repository's default secrets/configuration files.

---

## 8. Troubleshooting

| Issue | What to verify |
|---|---|
| PingFederate cluster shows Out-of-date | Open Cluster Management and check replication status |
| PingFederate cluster shows Failed | Investigate node health and communication |
| Configuration replication warning remains | Verify replication completion and node status |
| Keycloak authentication fails | Verify the `identity-portal` client and its credentials |
| PingFederate cannot authenticate against Keycloak | Verify the client secret in the `Keycloak-IDP` connection |
| Customer Portal does not open | Check the frontend route and pod status |
| Login succeeds but application does not display user information | Verify token claims and the application's identity handling |

Useful OpenShift commands:

```bash
oc get pods
oc get routes
oc get svc
oc get events --sort-by=.lastTimestamp
```

For pod-level troubleshooting:

```bash
oc describe pod <pod-name>
oc logs <pod-name>
```

---

## 9. Deployment Completion Checklist

- [ ] Deployment repository cloned successfully.
- [ ] Deployment script completed.
- [ ] Required OpenShift pods are running.
- [ ] Required application routes are available.
- [ ] PingFederate cluster nodes are healthy.
- [ ] PingFederate configuration replication completed.
- [ ] PingFederate license status verified.
- [ ] Keycloak realm `pingidentity-ciam` selected.
- [ ] Keycloak client `identity-portal` secret generated.
- [ ] Keycloak client secret updated in PingFederate `Keycloak-IDP`.
- [ ] Updated PingFederate configuration replicated.
- [ ] Customer Access Portal is accessible.
- [ ] Keycloak test-user login verified.
- [ ] User identity and application access permissions verified.

---

## 10. Security Recommendations

- Never publish client secrets or default user passwords in GitHub.
- Do not include real credentials in deployment screenshots or documentation.
- Store sensitive values in Kubernetes Secrets or an approved secrets-management system.
- Rotate client secrets securely and update both Keycloak and PingFederate when required.
- Change default test-user passwords before using the environment beyond a disposable lab.
- Verify cluster health and license status regularly.

**Deployment complete:** The Customer Access Portal should be ready for authentication testing through PingFederate, with Keycloak acting as the identity provider in the `pingidentity-ciam` realm.
