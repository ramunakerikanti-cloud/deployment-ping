
#!/usr/bin/env bash

set -Eeuo pipefail

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

NAMESPACE="${NAMESPACE:-pinghelm}"
RELEASE="${RELEASE:-demo}"

PING_HOME="${PING_IDENTITY_DEVOPS_HOME:-$HOME/ping-devops}"
REPO_URL="https://github.com/pingidentity/pingidentity-devops-getting-started.git"

CHART_REPO="https://helm.pingidentity.com/"
CHART_NAME="pingidentity/ping-devops"

TIMEOUT="${TIMEOUT:-25m}"

# --------------------------------------------------
# VALIDATE PREREQUISITES
# --------------------------------------------------

for cmd in oc helm git; do
    command -v "$cmd" >/dev/null 2>&1 || {
        echo "ERROR: $cmd is not installed."
        exit 1
    }
done

oc whoami >/dev/null 2>&1 || {
    echo "ERROR: Login to OpenShift first using oc login."
    exit 1
}

: "${PING_IDENTITY_DEVOPS_USER:?Set PING_IDENTITY_DEVOPS_USER}"
: "${PING_IDENTITY_DEVOPS_KEY:?Set PING_IDENTITY_DEVOPS_KEY}"

export PING_IDENTITY_ACCEPT_EULA="${PING_IDENTITY_ACCEPT_EULA:-YES}"

echo "======================================"
echo " Ping Identity OpenShift Deployment"
echo "======================================"

echo "OpenShift user: $(oc whoami)"
echo "Namespace: $NAMESPACE"
echo "Release: $RELEASE"

# --------------------------------------------------
# CREATE PROJECT
# --------------------------------------------------

if ! oc get project "$NAMESPACE" >/dev/null 2>&1; then
    oc new-project "$NAMESPACE"
else
    echo "Project $NAMESPACE already exists."
fi

oc project "$NAMESPACE"

# --------------------------------------------------
# CLONE PING DEVOPS REPOSITORY
# --------------------------------------------------

mkdir -p "$PING_HOME"

if [[ ! -d "$PING_HOME/pingidentity-devops-getting-started/.git" ]]; then
    git clone "$REPO_URL" \
      "$PING_HOME/pingidentity-devops-getting-started"
else
    git -C "$PING_HOME/pingidentity-devops-getting-started" pull
fi

HELM_DIR="$PING_HOME/pingidentity-devops-getting-started/30-helm"

cd "$HELM_DIR"

[[ -f everything.yaml ]] || {
    echo "ERROR: everything.yaml not found."
    exit 1
}

# --------------------------------------------------
# CREATE PING DEVOPS SECRET
# --------------------------------------------------

oc create secret generic devops-secret \
  --from-literal=PING_IDENTITY_DEVOPS_USER="$PING_IDENTITY_DEVOPS_USER" \
  --from-literal=PING_IDENTITY_DEVOPS_KEY="$PING_IDENTITY_DEVOPS_KEY" \
  --from-literal=PING_IDENTITY_ACCEPT_EULA="$PING_IDENTITY_ACCEPT_EULA" \
  --dry-run=client -o yaml | oc apply -f -

# --------------------------------------------------
# CREATE OPENSHIFT VALUES FILE
# --------------------------------------------------

cat > openshift-values.yaml <<'EOF'
global:
  workload:
    securityContext:
      fsGroup: null
      runAsUser: null

  externalImage:
    pingtoolkit:
      securityContext:
        runAsUser: null

  ingress:
    enabled: false
EOF

cat > custom-deployment.yaml <<'EOF'
global:
  envs:
    PING_IDENTITY_ACCEPT_EULA: "YES"
    PING_IDENTITY_PASSWORD: "2FederateM0re"
  workload:
    securityContext:
      fsGroup: null
      runAsUser: null

pingdirectory:
  enabled: true
  envs:
    SERVER_PROFILE_URL: https://www.github.com/pingidentity/pingidentity-server-profiles.git
    SERVER_PROFILE_PATH: baseline/pingdirectory


#############################################################
# pingfederate-admin values
#############################################################
pingfederate-admin:
  enabled: true
  envs:
    SERVER_PROFILE_URL: https://github.com/pingidentity/pingidentity-server-profiles.git
    SERVER_PROFILE_PATH: baseline/pingfederate
    #PF_RUN_PF_ADMIN_BASEURL: "https://pingfederate-admin-route-nakerikantiramu45-dev.apps.rm3.7wse.p1.openshiftapps.com"
    #PF_RUN_PF_ADMIN_HOSTNAME: "pingfederate-admin-route-nakerikantiramu45-dev.apps.rm3.7wse.p1.openshiftapps.com"

  image:
    repositoryFqn: docker.io/pingidentity/pingfederate
    tag: "2610"
    pullPolicy: IfNotPresent
#############################################################
# pingfederate-engine values
#############################################################
pingfederate-engine:
  enabled: true
  envs:
    SERVER_PROFILE_URL: https://github.com/pingidentity/pingidentity-server-profiles.git
    SERVER_PROFILE_PATH: baseline/pingfederate
  image:
    repositoryFqn: docker.io/pingidentity/pingfederate
    tag: "2610"
    pullPolicy: IfNotPresent
EOF
# --------------------------------------------------
# CONFIGURE HELM
# --------------------------------------------------

helm repo add pingidentity "$CHART_REPO" --force-update
helm repo update pingidentity

# --------------------------------------------------
# DEPLOY PING IDENTITY STACK
# --------------------------------------------------

echo "Deploying Ping Identity products..."

helm upgrade --install "$RELEASE" "$CHART_NAME" \
  --namespace "$NAMESPACE" \
  -f custom-deployment.yaml \
  -f openshift-values.yaml \
  --wait \
  --timeout "$TIMEOUT"

# --------------------------------------------------
# WAIT FOR APPLICATIONS
# --------------------------------------------------

echo "Waiting for application pods..."

oc wait pods \
  --all \
  --for=condition=Ready \
  --timeout="$TIMEOUT" \
  -n "$NAMESPACE" || {
    echo "WARNING: Some pods are not ready yet."
    oc get pods -n "$NAMESPACE"
}

# --------------------------------------------------
# CREATE OPENSHIFT PASSTHROUGH ROUTES
# --------------------------------------------------

create_route() {

    local service="$1"
    local route="$2"
    local service_port="$3"

    if ! oc get svc "$service" -n "$NAMESPACE" \
        >/dev/null 2>&1; then
        echo "Skipping $service (service not found)."
        return
    fi

    local port_name

    port_name=$(oc get svc "$service" -n "$NAMESPACE" \
      -o jsonpath="{.spec.ports[?(@.port==${service_port})].name}")

    if [[ -z "$port_name" ]]; then
        echo "Skipping $service: port $service_port not found."
        return
    fi

    echo "Creating passthrough route: $route"

    oc create route passthrough "$route" \
      --service="$service" \
      --port="$port_name" \
      -n "$NAMESPACE" \
      --dry-run=client -o yaml | oc apply -f -
}

# PingFederate
create_route \
  "$RELEASE-pingfederate-admin" \
  "$RELEASE-pf-admin" 9999

create_route \
  "$RELEASE-pingfederate-engine" \
  "$RELEASE-pf-engine" 9031

# PingAccess
#create_route \
#  "$RELEASE-pingaccess-admin" \
#  "$RELEASE-pa-admin" 9000

#create_route \
#  "$RELEASE-pingaccess-engine" \
#  "$RELEASE-pa-engine" 3000

# PingDataConsole
#create_route \
#  "$RELEASE-pingdataconsole" \
#  "$RELEASE-pdconsole" 8443

# PingAuthorize (if enabled)
#create_route \
#  "$RELEASE-pingauthorize" \
#  "$RELEASE-pingauthorize" 443

# --------------------------------------------------
# DISPLAY DEPLOYMENT INFORMATION
# --------------------------------------------------

echo
echo "======================================"
echo " DEPLOYMENT STATUS"
echo "======================================"

oc get pods -n "$NAMESPACE"

echo
echo "======================================"
echo " OPENSHIFT ROUTES"
echo "======================================"

oc get routes -n "$NAMESPACE"

echo
echo "======================================"
echo " SERVICES"
echo "======================================"

oc get svc -n "$NAMESPACE"

echo
echo "Deployment script completed."




# --------------------------------------------------
# UPDATE PINGFEDERATE ENGINE ADMIN & ENGINE URLS
# --------------------------------------------------

echo "Updating PingFederate Engine URLs..."

PF_ADMIN_HOST=$(oc get route "${RELEASE}-pf-admin" \
  -n "${NAMESPACE}" \
  -o jsonpath='{.spec.host}')

PF_ENGINE_HOST=$(oc get route "${RELEASE}-pf-engine" \
  -n "${NAMESPACE}" \
  -o jsonpath='{.spec.host}')

if [[ -z "$PF_ADMIN_HOST" || -z "$PF_ENGINE_HOST" ]]; then
    echo "ERROR: PingFederate Admin or Engine Route not found."
    exit 1
fi

PF_ADMIN_BASEURL="https://${PF_ADMIN_HOST}"
PF_ENGINE_BASEURL="https://${PF_ENGINE_HOST}"

echo "=================================================="
echo "PingFederate Admin"
echo "=================================================="
PF_ADMIN_DEPLOYMENT="${RELEASE}-pingfederate-admin"

# Update environment variables
oc set env deployment/"${PF_ADMIN_DEPLOYMENT}" \
  -n "${NAMESPACE}" \
  PF_RUN_PF_ADMIN_BASEURL="${PF_ADMIN_BASEURL}" \
  PF_RUN_PF_ADMIN_HOSTNAME="${PF_ADMIN_HOST}" \
  PF_RUN_PF_ENGINE_BASEURL="${PF_ENGINE_BASEURL}" \
  PF_RUN_PF_ENGINE_HOSTNAME="${PF_ENGINE_HOST}"

echo "PingFederate admin environment variables updated."

# Restart and wait for rollout
oc rollout status deployment/"${PF_ADMIN_DEPLOYMENT}" \
  -n "${NAMESPACE}" \
  --timeout=300s

# Verify environment variables
echo "Verifying PingFederate Engine environment..."

oc set env deployment/"${PF_ADMIN_DEPLOYMENT}" \
  -n "${NAMESPACE}" --list | grep PF_RUN_PF_

echo "=================================================="
echo "PingFedeerate Engine"
echo "=================================================="
PF_ENGINE_DEPLOYMENT="${RELEASE}-pingfederate-engine"

# Update environment variables
oc set env deployment/"${PF_ENGINE_DEPLOYMENT}" \
  -n "${NAMESPACE}" \
  PF_RUN_PF_ADMIN_BASEURL="${PF_ADMIN_BASEURL}" \
  PF_RUN_PF_ADMIN_HOSTNAME="${PF_ADMIN_HOST}" \
  PF_RUN_PF_ENGINE_BASEURL="${PF_ENGINE_BASEURL}" \
  PF_RUN_PF_ENGINE_HOSTNAME="${PF_ENGINE_HOST}"

echo "PingFederate Engine environment variables updated."

# Restart and wait for rollout
oc rollout status deployment/"${PF_ENGINE_DEPLOYMENT}" \
  -n "${NAMESPACE}" \
  --timeout=300s

# Verify environment variables
echo "Verifying PingFederate Engine environment..."

oc set env deployment/"${PF_ENGINE_DEPLOYMENT}" \
  -n "${NAMESPACE}" --list | grep PF_RUN_PF_

echo "==================================================="
echo "KeyCloak Deployment"
echo "==================================================="
oc process -f https://raw.githubusercontent.com/keycloak/keycloak-quickstarts/refs/heads/main/openshift/keycloak.yaml \
    -p KC_BOOTSTRAP_ADMIN_USERNAME=admin \
    -p KC_BOOTSTRAP_ADMIN_PASSWORD=admin \
    -p NAMESPACE=$NAMESPACE \
| oc apply -f -



# --------------------------------------------------
# CLONE PING CONFIG REPOSITORY
# --------------------------------------------------

cd "$HOME"

#if [ -d "deployment-ping/.git" ]; then
#    echo "Repository already exists. Skipping clone."
#else
#    git clone https://github.com/ramunakerikanti-cloud/deployment-ping
#fi


if [ -d "deployment-ping/.git" ]; then

    echo "Repository already exists. Pulling latest changes..."
    git -C deployment-ping pull || exit 1

else

    echo "Repository does not exist. Cloning..."
    git clone https://github.com/ramunakerikanti-cloud/deployment-ping || exit 1

fi


#git clone https://github.com/ramunakerikanti-cloud/deployment-ping.git

CONFIG_DIR="$HOME/deployment-ping"

cd "$CONFIG_DIR"
echo "$PWD"


KEYCLOAK_ROUTE=$(oc get routes -n "$NAMESPACE" \
  -o jsonpath="{range .items[?(@.spec.to.name=='keycloak')]}{.spec.host}{'\n'}{end}")


PF_ADMIN_ROUTE=$(oc get routes -n "$NAMESPACE" \
  -o jsonpath="{range .items[?(@.spec.to.name=='$RELEASE-pingfederate-admin')]}{.spec.host}{'\n'}{end}")


PF_ENGINE_ROUTE=$(oc get routes -n "$NAMESPACE" \
  -o jsonpath="{range .items[?(@.spec.to.name=='$RELEASE-pingfederate-engine')]}{.spec.host}{'\n'}{end}")


echo "$KEYCLOAK_ROUTE"
echo "$PF_ADMIN_ROUTE"
echo "$PF_ENGINE_ROUTE"

echo "===============Sample Application Deployment Started ============="
oc get configmap customer-portal-runtime -n "$NAMESPACE" >/dev/null 2>&1 && \
oc delete configmap customer-portal-runtime -n "$NAMESPACE" || \
echo "ConfigMap not found. Skipping deletion."

helm upgrade --install customer-portal ./customer-access-portal-pingfederate-helm \
  -n $NAMESPACE


oc set env deployment/customer-portal-api \
  -n "$NAMESPACE" \
  NODE_TLS_REJECT_UNAUTHORIZED=0

oc rollout restart deployment/customer-portal-api \
  -n "$NAMESPACE"

oc rollout status deployment/customer-portal-api \
  -n "$NAMESPACE" \
  --timeout=180s


echo "=======================Sample Application Deployment Completed ====="



echo "========================================"
echo " Generate PingFederate Config"
echo "========================================"



python3 utilities/pingfederate_migrate.py \
  config-store/pingfederate-data-12-16-2026.zip $PWD/pingfederate-data-updated.zip \
  --namespace $NAMESPACE \
  --engine-host $PF_ENGINE_ROUTE \
  --admin-host $PF_ADMIN_ROUTE \
  --keycloak-host $KEYCLOAK_ROUTE \
  --ldap-service $RELEASE-pingdirectory \
  --ldap-port 389 \
  --apply


echo "========================================"
echo " PingFederate Setup with Backup Config"
echo "========================================"


curl -k -u 'Administrator:2FederateM0re' \
  -X POST \
  -H 'X-XSRF-Header: PingFederate' \
  -F "file=@$PWD/pingfederate-data-updated.zip" \
  "https://$PF_ADMIN_ROUTE/pf-admin-api/v1/configArchive/import"


echo "============Migrate OAuth Endpoints==================="

python3 utilities/migrate_oauth_client.py --input config-store/customer-portal-pf-client.json --output customer-portal-pf-create.json


echo "=============Creation oAuth Client=================="
PF_ADMIN_USER=Administrator PF_ADMIN_PASSWORD=2FederateM0re python3 utilities/oauth_client.py --create-from customer-portal-pf-create.json

#echo "=============== PingFederate OAuth Client Creation ==============="
#
#
#[[ -f customer-portal-pf-client.json ]] || { echo "ERROR: oauth-client.json not found"; exit 1; }
#jq -e . customer-portal-pf-client.json >/dev/null || { echo "ERROR: Invalid JSON"; exit 1; }
#
#HTTP_STATUS=$(curl -sk -u "Administrator:2FederateM0re" \
#  -H "X-XSRF-Header: PingFederate" \
#  -H "Content-Type: application/json" \
#  -H "Accept: application/json" \
#  --data-binary @customer-portal-pf-client.json \
#  -o /tmp/pf-response.json -w "%{http_code}" \
#  --connect-timeout 10 --max-time 60 \
#  "https://${PF_ADMIN_ROUTE%/}/pf-admin-api/v1/oauth/clients") || {
#    echo "ERROR: PingFederate API request failed"
#    exit 1
#  }
#
#cat /tmp/pf-response.json | jq . 2>/dev/null || cat /tmp/pf-response.json
#
#[[ "$HTTP_STATUS" == "200" || "$HTTP_STATUS" == "201" ]] || {
#    echo "ERROR: OAuth client creation failed (HTTP $HTTP_STATUS)"
#    exit 1
#}
#
#echo "OAuth client created successfully."


echo "========================================" 
echo " KeyCloak Setup with Backup Config"
echo "========================================"


python3 utilities/migrate_realm_openshift.py \
  --input config-store/realm-export-original.json \
  --output realm-export-updated.json --keycloak-route https://$KEYCLOAK_ROUTE

#python3 utilities/update_realm_endpoints.py \
#--input "config-store/realm-export_verified_latest.json" \
#--output "$PWD/realm-export-target.json" \
#--keycloak-url "https://$KEYCLOAK_ROUTE" \
#--pf-engine-url "https://$PF_ENGINE_ROUTE"


#echo "Token Fetching ============"
#TOKEN=$(curl -sk -X POST \
#  "https://$KEYCLOAK_ROUTE/realms/master/protocol/openid-connect/token" \
#  -H "Content-Type: application/x-www-form-urlencoded" \
#  -d "client_id=admin-cli" \
#  -d "username=admin" \
#  -d "password=admin" \
#  -d "grant_type=password" | jq -r '.access_token')
#
#
#echo "$TOKEN"
#echo "=====Keycloack Realm Creation====="
#curl -sk -X POST \                                                                  
#  "https://$KEYCLOAK_ROUTE/admin/realms" \
#  -H "Authorization: Bearer $TOKEN" \
#  -H "Content-Type: application/json" \
#  -d @realm-export-updated.json \                                            
#  -w "\nHTTP Status: %{http_code}\n"
#

echo "=============== Keycloak Theme update ==============="

KEYCLOAK_IMAGE="docker.io/ramunakeriknati/keycloak:v1"                              
oc set image dc/keycloak \
  keycloak="$KEYCLOAK_IMAGE" \
  -n "$NAMESPACE"

oc rollout status dc/keycloak -n "$NAMESPACE"



echo "=============== Keycloak Health Check ==============="

KEYCLOAK_HEALTH_URL="https://${KEYCLOAK_ROUTE}/realms/master/.well-known/openid-configuration"

for attempt in {1..2}; do
    if curl -sk --connect-timeout 10 --max-time 20 \
        -f "$KEYCLOAK_HEALTH_URL" >/dev/null; then
        echo "Keycloak is healthy."
        break
    fi

    if [[ "$attempt" -eq 1 ]]; then
        echo "Keycloak not ready. Waiting 120 seconds..."
        sleep 120
    else
        echo "ERROR: Keycloak health check failed."
        exit 1
    fi
done

echo "=============== Requesting Keycloak Token ==============="

TOKEN_RESPONSE=$(curl -sk \
  --connect-timeout 10 --max-time 60 \
  -w "\n%{http_code}" \
  -X POST \
  "https://${KEYCLOAK_ROUTE}/realms/master/protocol/openid-connect/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  --data-urlencode "client_id=admin-cli" \
  --data-urlencode "username=admin" \
  --data-urlencode "password=admin" \
  --data-urlencode "grant_type=password") || {
      echo "ERROR: Keycloak token request failed."
      exit 1
  }

HTTP_STATUS=$(echo "$TOKEN_RESPONSE" | tail -n 1)
TOKEN_BODY=$(echo "$TOKEN_RESPONSE" | sed '$d')

if [[ "$HTTP_STATUS" != "200" ]]; then
    echo "ERROR: Token request failed. HTTP $HTTP_STATUS"
    echo "$TOKEN_BODY"
    exit 1
fi

TOKEN=$(echo "$TOKEN_BODY" | jq -r '.access_token // empty')

[[ -n "$TOKEN" ]] || {
    echo "ERROR: Access token is empty."
    echo "$TOKEN_BODY"
    exit 1
}

echo "Keycloak access token obtained successfully."


echo "===== Keycloak Realm Creation ====="

REALM_RESPONSE=$(curl -sk \
  -w "\n%{http_code}" \
  -X POST \
  "https://${KEYCLOAK_ROUTE}/admin/realms" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  --data-binary @realm-export-updated.json)

REALM_HTTP_CODE=$(echo "$REALM_RESPONSE" | tail -n 1)
REALM_BODY=$(echo "$REALM_RESPONSE" | sed '$d')

echo "Realm API HTTP status: $REALM_HTTP_CODE"
echo "Realm API response: $REALM_BODY"

case "$REALM_HTTP_CODE" in
    201)
        echo "Realm created successfully."
        ;;
    409)
        echo "WARNING: Realm already exists."
        ;;
    *)
        echo "ERROR: Realm creation failed."
        exit 1
        ;;
esac


echo "==================Keycloak User Creation======================"

curl -sk -X POST "https://$KEYCLOAK_ROUTE/admin/realms/pingidentity-ciam/partialImport" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" --data-binary @config-store/users.json | jq .



echo "====================Change keycloak Admin theme=============="
curl -X PUT "https://$KEYCLOAK_ROUTE/admin/realms/master" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "realm": "master",
    "adminTheme": "custom-theme",
    "loginTheme": "custom-theme",
    "accountTheme": "custom-theme",
    "emailTheme": "keycloak"
  }'

#echo "=================Script Ended================"







#echo "===============Sample Application Deployment Started ============="
#helm upgrade --install customer-portal ./customer-access-portal-pingfederate-helm \
#  -n $NAMESPACE


#oc set env deployment/customer-portal-api \
#  -n "$NAMESPACE" \
#  NODE_TLS_REJECT_UNAUTHORIZED=0

#oc rollout restart deployment/customer-portal-api \
#  -n "$NAMESPACE"

#oc rollout status deployment/customer-portal-api \
#  -n "$NAMESPACE" \
#  --timeout=180s


#echo "=======================Sample Application Deployment Completed ====="



echo "===============External Keycloak Deployment==================="
oc process -f https://raw.githubusercontent.com/keycloak/keycloak-quickstarts/refs/heads/main/openshift/keycloak.yaml -p APPLICATION_NAME=kc-ext -p KC_BOOTSTRAP_ADMIN_USERNAME=admin -p KC_BOOTSTRAP_ADMIN_PASSWORD=admin -p NAMESPACE=$NAMESPACE | oc apply -f -

oc rollout status dc/kc-ext -n "$NAMESPACE"

KC_EXT_ROUTE=$(oc get routes -n "$NAMESPACE" \
  -o jsonpath="{range .items[?(@.spec.to.name=='kc-ext')]}{.spec.host}{'\n'}{end}")

echo "=============== External Keycloak Health Check ==============="

KC_EXT_HEALTH_URL="https://${KC_EXT_ROUTE}/realms/master/.well-known/openid-configuration"

for attempt in {1..2}; do
    if curl -sk --connect-timeout 10 --max-time 20 \
        -f "$KC_EXT_HEALTH_URL" >/dev/null; then
        echo "Keycloak is healthy."
        break
    fi

    if [[ "$attempt" -eq 1 ]]; then
        echo "Keycloak not ready. Waiting 120 seconds..."
        sleep 120
    else
        echo "ERROR: Keycloak health check failed."
        exit 1
    fi
done

python3 utilities/migrate_realm_openshift.py \
  --input config-store/realm-kc-external.json \
  --output realm-kc-export-updated.json --keycloak-route https://$KC_EXT_ROUTE


echo "=============== Requesting External Keycloak Token ==============="

KC_TOKEN_RESPONSE=$(curl -sk \
  --connect-timeout 10 --max-time 60 \
  -w "\n%{http_code}" \
  -X POST \
  "https://${KC_EXT_ROUTE}/realms/master/protocol/openid-connect/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  --data-urlencode "client_id=admin-cli" \
  --data-urlencode "username=admin" \
  --data-urlencode "password=admin" \
  --data-urlencode "grant_type=password") || {
      echo "ERROR: Keycloak token request failed."
      exit 1
  }

HTTP_STATUS=$(echo "$KC_TOKEN_RESPONSE" | tail -n 1)
TOKEN_BODY=$(echo "$KC_TOKEN_RESPONSE" | sed '$d')

if [[ "$HTTP_STATUS" != "200" ]]; then
    echo "ERROR: Token request failed. HTTP $HTTP_STATUS"
    echo "$TOKEN_BODY"
    exit 1
fi

KC_TOKEN=$(echo "$TOKEN_BODY" | jq -r '.access_token // empty')

[[ -n "$KC_TOKEN" ]] || {
    echo "ERROR: Access token is empty."
    echo "$TOKEN_BODY"
    exit 1
}

echo "Keycloak access token obtained successfully."


echo "===== External Keycloak Realm Creation ====="

KC_REALM_RESPONSE=$(curl -sk \
  -w "\n%{http_code}" \
  -X POST \
  "https://${KC_EXT_ROUTE}/admin/realms" \
  -H "Authorization: Bearer ${KC_TOKEN}" \
  -H "Content-Type: application/json" \
  --data-binary @realm-kc-export-updated.json)

REALM_HTTP_CODE=$(echo "$KC_REALM_RESPONSE" | tail -n 1)
REALM_BODY=$(echo "$KC_REALM_RESPONSE" | sed '$d')

echo "Realm API HTTP status: $REALM_HTTP_CODE"
echo "Realm API response: $REALM_BODY"

case "$REALM_HTTP_CODE" in
    201)
        echo "Realm created successfully."
        ;;
    409)
        echo "WARNING: Realm already exists."
        ;;
    *)
        echo "ERROR: Realm creation failed."
        exit 1
        ;;
esac


echo "==================Keycloak User Creation======================"

curl -sk -X POST "https://$KC_EXT_ROUTE/admin/realms/pingidentity-ciam/partialImport" -H "Authorization: Bearer $KC_TOKEN" -H "Content-Type: application/json" --data-binary @config-store/users-ext.json | jq .


echo "====================Script Ended here========================"
