# Custom Keycloak Deployment Guide

## Overview

This guide describes how to build a custom Keycloak Docker image containing the custom theme, push the image to Docker Hub, and deploy it to Red Hat OpenShift.

The deployment uses:
- **Keycloak:** Custom Docker image
- **Container Registry:** Docker Hub
- **Build Platform:** macOS (Apple Silicon / ARM64)
- **Target Platform:** Linux AMD64
- **Deployment Platform:** Red Hat OpenShift
- **Deployment Method:** OpenShift DeploymentConfig
- **Theme:** Custom Keycloak login theme

## 1. Prerequisites

Ensure the following tools are installed and configured:

| Tool | Purpose |
|---|---|
| Docker Desktop | Build custom Keycloak image |
| Docker Buildx | Build AMD64-compatible images |
| OpenShift CLI (`oc`) | Deploy and manage OpenShift resources |
| Docker Hub account | Store custom Keycloak image |

Verify installations:

```bash
docker --version
docker buildx version
oc version
```

## 2. Configure Deployment Variables

Set the OpenShift namespace:

```bash
export NAMESPACE=ramunakerikanti-clou-dev
```

Verify the namespace:

```bash
echo $NAMESPACE
```

Switch to the target OpenShift project:

```bash
oc project $NAMESPACE
```

> Ensure you are authenticated to the OpenShift cluster before proceeding.

## 3. Build and Push Custom Keycloak Image

### 3.1 Navigate to the custom-keycloak directory

From your local terminal:

```bash
cd custom-keycloak
```

Ensure the directory contains the required Dockerfile and custom theme JAR.

Example structure:

```text
custom-keycloak/
├── Dockerfile
└── customer-brand.jar
```

### 3.2 Build and push the Docker image

Execute the following command from macOS:

```bash
docker buildx build \
  --platform linux/amd64 \
  -t docker.io/ramunakeriknati/kcdemo:v1 \
  . \
  --push
```

**Build configuration:**

| Parameter | Value |
|---|---|
| Build platform | `linux/amd64` |
| Image repository | `ramunakeriknati/kcdemo` |
| Image tag | `v1` |
| Registry | Docker Hub |
| Push operation | Enabled |

The `--platform linux/amd64` option ensures that the image is compatible with AMD64-based OpenShift worker nodes, even when building from an Apple Silicon Mac.

The `--push` option publishes the image directly to Docker Hub.

### 3.3 Verify the published image

```bash
docker buildx imagetools inspect \
  docker.io/ramunakeriknati/kcdemo:v1
```

Confirm that the image includes the `linux/amd64` platform.

## 4. Deploy Keycloak to OpenShift

### 4.1 Process and deploy the Keycloak OpenShift template

Execute:

```bash
oc process \
  -f https://raw.githubusercontent.com/keycloak/keycloak-quickstarts/refs/heads/main/openshift/keycloak.yaml \
  -p KC_BOOTSTRAP_ADMIN_USERNAME=admin \
  -p KC_BOOTSTRAP_ADMIN_PASSWORD=admin \
  -p NAMESPACE=$NAMESPACE \
  -p APPLICATION_NAME=demo-keycloak \
| oc apply -n $NAMESPACE -f -
```

This command:
1. Retrieves the official Keycloak OpenShift template.
2. Configures the bootstrap administrator credentials.
3. Sets the target OpenShift namespace.
4. Defines the application name as `demo-keycloak`.
5. Creates or updates the OpenShift resources.

**Note:** The upstream template does not support an `IMAGE` parameter. The custom image is configured separately in the next step.

## 5. Configure the Custom Keycloak Image

Update the newly created DeploymentConfig to use the custom image published to Docker Hub.

```bash
oc set image dc/demo-keycloak \
  demo-keycloak=docker.io/ramunakeriknati/kcdemo:v1 \
  -n $NAMESPACE
```

This replaces the default Keycloak container image with your custom image containing the custom theme.

## 6. Verify Deployment Status

### 6.1 Monitor rollout

```bash
oc rollout status dc/demo-keycloak \
  -n $NAMESPACE
```

### 6.2 Verify OpenShift resources

```bash
oc get pods,svc,routes,dc \
  -n $NAMESPACE
```

### 6.3 Check pod logs

```bash
oc logs -f dc/demo-keycloak \
  -n $NAMESPACE
```

If multiple pods exist, identify the running pod:

```bash
oc get pods -n $NAMESPACE
```

Then:

```bash
oc logs <keycloak-pod-name> -n $NAMESPACE
```

## 7. Validate Custom Theme Deployment

Verify that the custom theme JAR exists inside the running Keycloak container:

```bash
oc exec -it <keycloak-pod-name> \
  -n $NAMESPACE -- \
  ls -l /opt/keycloak/providers/
```

Verify that the JAR is available.

### Validate through Keycloak Admin Console

1. Access the Keycloak Admin Console using the generated OpenShift Route.
2. Log in using the bootstrap administrator credentials.
3. Select the required realm.
4. Navigate to **Realm Settings → Themes**.
5. Select the custom theme under **Login Theme**.
6. Save the configuration.
7. Open the login page in a private/incognito browser window.

Confirm that the custom branding and login page are displayed correctly.

## 8. Troubleshooting

| Issue | Recommended action |
|---|---|
| Image pull failure | Verify Docker Hub repository visibility and image credentials. |
| Image architecture mismatch | Confirm the image supports `linux/amd64`. |
| Pod CrashLoopBackOff | Inspect pod logs using `oc logs`. |
| Deployment rollout failure | Check pod events using `oc describe pod`. |
| Custom theme not visible | Verify the JAR exists in `/opt/keycloak/providers/`. |
| Theme not reflected in browser | Clear browser cache or use incognito mode. |
| DeploymentConfig not found | Verify the template-generated resource names. |

Useful troubleshooting commands:

```bash
oc describe dc/demo-keycloak -n $NAMESPACE

oc get events -n $NAMESPACE \
  --sort-by='.lastTimestamp'

oc describe pod <keycloak-pod-name> \
  -n $NAMESPACE
```

## 9. Complete Deployment Command Sequence

For subsequent deployments, execute the following commands in sequence.

### Step 1: Configure namespace

```bash
export NAMESPACE=ramunakerikanti-clou-dev
```

### Step 2: Build and push custom image

```bash
cd custom-keycloak

docker buildx build \
  --platform linux/amd64 \
  -t docker.io/ramunakeriknati/kcdemo:v1 \
  . \
  --push
```

### Step 3: Deploy Keycloak

```bash
oc process \
  -f https://raw.githubusercontent.com/keycloak/keycloak-quickstarts/refs/heads/main/openshift/keycloak.yaml \
  -p KC_BOOTSTRAP_ADMIN_USERNAME=admin \
  -p KC_BOOTSTRAP_ADMIN_PASSWORD=admin \
  -p NAMESPACE=$NAMESPACE \
  -p APPLICATION_NAME=demo-keycloak \
| oc apply -n $NAMESPACE -f -
```

### Step 4: Apply custom image

```bash
oc set image dc/demo-keycloak \
  demo-keycloak=docker.io/ramunakeriknati/kcdemo:v1 \
  -n $NAMESPACE
```

### Step 5: Verify deployment

```bash
oc rollout status dc/demo-keycloak \
  -n $NAMESPACE
```

```bash
oc get pods,svc,routes,dc -n $NAMESPACE
```

---

## 10. Deployment Architecture

```text
Custom Keycloak Theme JAR
          |
          v
     Dockerfile
          |
          v
  Docker Buildx (MacOS)
          |
          | linux/amd64
          v
  Custom Keycloak Image
          |
          v
       Docker Hub
          |
          v
    OpenShift Cluster
          |
          v
  Keycloak DeploymentConfig
          |
          v
  Custom Keycloak Instance
          |
          v
   Custom Login Theme
```

## 11. Important Security Considerations

- Do not use default administrator passwords in production.
- Use OpenShift Secrets or an approved secrets-management solution for administrator credentials.
- Prefer a private Docker Hub repository or an approved enterprise registry.
- Configure image pull secrets when using a private repository.
- Use a supported and patched Keycloak release for production deployments.
- Pin image versions instead of relying on mutable tags.
- Ensure the custom theme JAR is compatible with the deployed Keycloak version.

---

**Deployment outcome:** A custom Keycloak image containing the branded login theme is published to Docker Hub and deployed to OpenShift using a DeploymentConfig.
