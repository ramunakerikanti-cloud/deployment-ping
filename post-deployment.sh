
# --------------------------------------------------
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



python3 pingfederate_migrate.py \
  pingfederate-data-11-14-2026_AfterPolicyRevision.zip $PWD/target.zip \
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
  -F "file=@$PWD/target.zip" \
  "https://$PF_ADMIN_ROUTE/pf-admin-api/v1/configArchive/import"



echo "========================================"
echo " KeyCloak Setup with Backup Config"
echo "========================================"


python3 update_realm_endpoints.py \
--input "$PWD/realm-export.json" \
--output "$PWD/realm-export-updated.json" \
--keycloak-url "https://$KEYCLOAK_ROUTE" \
--pf-engine-url "https://$PF_ENGINE_ROUTE"

