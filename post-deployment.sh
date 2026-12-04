 --------------------------------------------------
# CLONE PING CONFIG REPOSITORY
# --------------------------------------------------

cd "$HOME"

if [ -d "deployment-ping/.git" ]; then
    echo "Repository already exists. Skipping clone."
else
    git clone https://github.com/ramunakerikanti-cloud/deployment-ping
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


echo "========================================"
echo " Generate PingFederate Config"
echo "========================================"



python3 utilities/pingfederate_migrate.py \
  config-store/pingfederate-data-12-02-2026_latest.zip $PWD/pingfederate_archive.zip \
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
  -F "file=@$PWD/pingfederate_archive.zip" \
  "https://$PF_ADMIN_ROUTE/pf-admin-api/v1/configArchive/import"


echo "========================================"
echo " KeyCloak Setup with Backup Config"
echo "========================================"


python3 utilities/update_realm_endpoints.py \
--input "config-store/realm-export_latest.json" \
--output "$PWD/realm-export-updated.json" \
--keycloak-url "https://$KEYCLOAK_ROUTE" \
--pf-engine-url "https://$PF_ENGINE_ROUTE"


echo "Token Fetching ============"

TOKEN=$(curl -sk -X POST \
  "https://$KEYCLOAK_ROUTE/realms/master/protocol/openid-connect/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "client_id=admin-cli" \
  -d "username=admin" \
  -d "password=admin" \
  -d "grant_type=password" | jq -r '.access_token')


echo "$TOKEN"

echo "=====Keycloack Realm Creation====="


curl -sk -X POST \
  "https://$KEYCLOAK_ROUTE/admin/realms" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d @realm-export-updated.json \
  -w "\nHTTP Status: %{http_code}\n"


echo "===============Sample Application Deployment ============="


helm upgrade --install customer-portal ./customer-access-portal-pingfederate-helm \
  -n $NAMESPACE

