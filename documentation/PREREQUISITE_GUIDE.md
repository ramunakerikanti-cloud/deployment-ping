# Deployment Prerequisites

## 1. Overview

Before deploying the Customer Access Portal, ensure that you have access to the required cloud environment, Ping Identity resources, DevOps credentials, and local command-line utilities.

### Prerequisite summary

| # | Requirement | Purpose |
|---|---|---|
| 1 | Red Hat OpenShift Developer Sandbox | Kubernetes/OpenShift deployment environment |
| 2 | Ping Identity Account | Access Ping Identity resources and documentation |
| 3 | Ping Identity DevOps Program | Obtain DevOps username and key for product evaluation |
| 4 | Local development tools | Execute deployment scripts and manage OpenShift resources |
| 5 | GitHub access | Clone the deployment repository |

---

## 2. Register for Red Hat OpenShift Sandbox

The Red Hat Developer Sandbox provides a cloud-based OpenShift environment for development and testing.

### Step 1 – Create a Red Hat account

Open:

https://developers.redhat.com/

1. Select the option to register or create an account.
2. Complete the registration process.
3. Verify your email address if requested.
4. Sign in using your Red Hat account.

### Step 2 – Register for the OpenShift Developer Sandbox

Open:

https://developers.redhat.com/developer-sandbox

1. Select **Start your sandbox for free**.
2. Sign in with your Red Hat account.
3. Select **Get started** to provision your sandbox.
4. Wait for the sandbox environment to become available.
5. Launch the **Red Hat OpenShift** console.

### Step 3 – Verify OpenShift console access

After successful registration:

1. Open the OpenShift web console.
2. Verify that you can access the Developer perspective.
3. Identify your assigned OpenShift project/namespace.
4. Navigate to the user menu and locate the login command or CLI login option.

### Step 4 – Obtain OpenShift CLI login credentials

In the OpenShift console:

1. Open the user menu.
2. Select **Copy login command**.
3. Authenticate if prompted.
4. Select **Display Token**.
5. Copy the generated `oc login` command.

Example:

```bash
oc login https://api.<cluster-domain>:6443 \
  --token=<your-openshift-token>
```

Use the actual API URL and token supplied by your OpenShift console.

### Step 5 – Verify OpenShift access

```bash
oc whoami
oc whoami --show-server
oc projects
oc project
```

**Expected result:** The OpenShift CLI successfully authenticates and displays your user, cluster API endpoint, and available projects.

Official reference:

https://developers.redhat.com/learn/openshift/get-started-your-developer-sandbox

---

## 3. Register for a Ping Identity Account

A Ping Identity account is required before enrolling in the Ping Identity DevOps Program.

### Step 1 – Create a Ping Identity account

Open:

https://www.pingidentity.com/

1. Navigate to the account registration or sign-in page.
2. Create a Ping Identity account if you do not already have one.
3. Complete the registration process.
4. Verify your account and sign in.

### Step 2 – Verify account access

Confirm that you can access your Ping Identity account and its available account options.

**Expected result:** You have a working Ping Identity account that can be used to enroll in the DevOps Program.

---

## 4. Register for the Ping Identity DevOps Program

The Ping Identity DevOps Program provides credentials used to obtain evaluation licenses for Ping Identity product deployments.

### Step 1 – Sign in to Ping Identity

Open the Ping Identity account sign-in page.

When prompted to select an account type, select:

**Support and Community**

### Step 2 – Register for the DevOps Program

After signing in:

1. Open your Ping Identity profile page.
2. Locate the right-side navigation menu.
3. Select **Register for DevOps Program**.
4. Complete the registration.
5. Wait for the confirmation message.

### Step 3 – Retrieve DevOps credentials

Ping Identity sends the DevOps credentials to the email address associated with your account.

You should receive:

- DevOps username
- DevOps key

Example environment variables:

```bash
PING_IDENTITY_DEVOPS_USER=<your-devops-username>
PING_IDENTITY_DEVOPS_KEY=<your-devops-key>
PING_IDENTITY_ACCEPT_EULA=YES
```

### Step 4 – Configure DevOps credentials

For the deployment terminal session:

```bash
export PING_IDENTITY_DEVOPS_USER="<your-devops-username>"
export PING_IDENTITY_DEVOPS_KEY="<your-devops-key>"
export PING_IDENTITY_ACCEPT_EULA=YES
```

Verify that the variables are present without printing the secret:

```bash
test -n "$PING_IDENTITY_DEVOPS_USER" \
  && echo "DevOps username configured"

test -n "$PING_IDENTITY_DEVOPS_KEY" \
  && echo "DevOps key configured"

echo "$PING_IDENTITY_ACCEPT_EULA"
```

Do not share the DevOps key or commit it to GitHub.

**Important:** Ping Identity evaluation licenses are short-lived (30 days) and are not intended for production deployments. Check the applicable licensing terms before deployment.

Official references:

- https://developer.pingidentity.com/devops/how-to/devopsRegistration.html
- https://developer.pingidentity.com/devops/get-started/prereqs.html

---

## 5. Install Required Local Development Tools

The deployment process requires command-line tools to interact with GitHub, OpenShift, Python scripts, JSON configuration, and Helm charts.

The following instructions use macOS with Homebrew.

### Step 1 – Install Homebrew

If Homebrew is not already installed, follow:

https://brew.sh/

Verify:

```bash
brew --version
```

### Step 2 – Install Git

Git is used to clone the deployment repository and manage source code.

```bash
brew install git
```

Verify:

```bash
git --version
```

### Step 3 – Install Python 3

Python 3 is required for executing Python-based deployment and configuration scripts.

```bash
brew install python
```

Verify:

```bash
python3 --version
```

### Step 4 – Install jq

`jq` is used to parse and manipulate JSON configuration, API responses, and deployment outputs.

```bash
brew install jq
```

Verify:

```bash
jq --version
```

### Step 5 – Install Helm

Helm is used to manage Ping Identity Kubernetes deployments and related chart configurations.

```bash
brew install helm
```

Verify:

```bash
helm version
```

### Step 6 – Install OpenShift CLI

The OpenShift CLI (`oc`) is required to authenticate to the cluster and inspect deployments, pods, services, routes, and secrets.

```bash
brew install openshift-cli
```

Verify:

```bash
oc version --client
```

### Step 7 – Verify all required tools

Run the following commands:

```bash
git --version
python3 --version
jq --version
helm version
oc version --client
```

### Tool reference

| Tool | Purpose | Verification |
|---|---|---|
| Git | Clone and manage the deployment repository | `git --version` |
| Python 3 | Execute deployment automation scripts | `python3 --version` |
| jq | Process JSON data | `jq --version` |
| Helm | Deploy and manage Helm releases | `helm version` |
| OpenShift CLI | Manage OpenShift resources | `oc version --client` |
| Homebrew | Install and manage macOS packages | `brew --version` |

---

## 6. Verify OpenShift and Helm Connectivity

After installing the tools, authenticate to your OpenShift cluster.

```bash
oc login <your-openshift-api-url> --token=<your-token>
```

Verify the authenticated user:

```bash
oc whoami
```

Verify the current project:

```bash
oc project
```

Verify access to cluster resources:

```bash
oc get pods
oc get services
oc get routes
```

Verify Helm:

```bash
helm list
helm repo list
```

The Helm commands should execute successfully. An empty release or repository list is acceptable before deployment.

---

## 7. Prepare the Deployment Environment

Before cloning the repository, ensure the following values are available.

| Parameter | Example | Source |
|---|---|---|
| OpenShift namespace | `letter4john13-dev` | OpenShift console |
| Helm release | `authentication-ciam` | Deployment configuration |
| DevOps username | Your registered email/username | Ping Identity DevOps Program |
| DevOps key | Your registered key | Ping Identity DevOps Program |
| EULA acceptance | `YES` | Ping Identity deployment configuration |

Set the deployment parameters:

```bash
export NAMESPACE=letter4john13-dev
export RELEASE=authentication-ciam
```

Verify:

```bash
echo "$NAMESPACE"
echo "$RELEASE"
```

---

## 8. Pre-Deployment Validation Checklist

Complete the following checklist before proceeding to the deployment guide.

### Account registration

- [ ] Red Hat account registered.
- [ ] OpenShift Developer Sandbox provisioned.
- [ ] OpenShift web console accessible.
- [ ] OpenShift namespace identified.
- [ ] OpenShift CLI login successful.
- [ ] Ping Identity account registered.
- [ ] Ping Identity account login verified.
- [ ] Ping Identity DevOps Program registration completed.
- [ ] DevOps username received.
- [ ] DevOps key received.

### Local tools

- [ ] Homebrew installed.
- [ ] Git installed and verified.
- [ ] Python 3 installed and verified.
- [ ] jq installed and verified.
- [ ] Helm installed and verified.
- [ ] OpenShift CLI (`oc`) installed and verified.

### Environment configuration

- [ ] OpenShift CLI authenticated.
- [ ] Correct OpenShift namespace selected.
- [ ] Ping Identity DevOps username configured.
- [ ] Ping Identity DevOps key configured.
- [ ] `PING_IDENTITY_ACCEPT_EULA=YES` configured.
- [ ] Deployment namespace and release name configured.

---

## 9. Next Step – Deploy the Customer Access Portal

Once all prerequisites are completed, continue with the deployment procedure.

```bash
git clone https://github.com/ramunakerikanti-cloud/deployment-ping

cd deployment-ping

NAMESPACE=letter4john13-dev RELEASE=authentication-ciam ./deployment.sh
```

Refer to `DEPLOYMENT_GUIDE.md` for the complete deployment, PingFederate cluster replication, Keycloak integration, and customer login verification steps.

---

## 10. Important Notes

- OpenShift Developer Sandbox is intended for development and testing. Review its current usage limits and lifecycle before planning a deployment.
- Ping Identity DevOps evaluation credentials and licenses are separate from a regular Ping Identity account.
- Do not commit OpenShift tokens, Ping Identity DevOps keys, administrator passwords, or client secrets to public GitHub.
- Keep credentials in a secure local environment or approved secrets manager.
- Verify the versions and compatibility requirements of the deployment repository before upgrading any tool.
