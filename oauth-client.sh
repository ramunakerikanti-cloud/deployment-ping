
#!/usr/bin/env bash
set -euo pipefail

# ======================================================
# PingFederate OAuth Client JSON Export
# ======================================================

NAMESPACE="${NAMESPACE:-$(oc project -q)}"
CLIENT_ID="${CLIENT_ID:-customer-portal-pf}"

: "${PF_ADMIN_USER:?Set PF_ADMIN_USER}"
: "${PF_ADMIN_PASSWORD:?Set PF_ADMIN_PASSWORD}"

OUTPUT_FILE="${OUTPUT_FILE:-${CLIENT_ID}-export.json}"

# Discover PF Admin route
PF_ADMIN_HOST=$(oc get routes -n "$NAMESPACE" -o json |
  jq -r '
    .items[]
    | select(
        ((.metadata.name // "") + " " + (.spec.host // ""))
        | test("pf-admin|pingfederate-admin|pfadmin"; "i")
      )
    | .spec.host
  ' | head -n 1)

if [[ -z "$PF_ADMIN_HOST" ]]; then
    echo "ERROR: PF Admin route not found"
    exit 1
fi

PF_ADMIN_URL="https://${PF_ADMIN_HOST}"

API_URL="${PF_ADMIN_URL}/pf-admin-api/v1/oauth/clients/${CLIENT_ID}"

echo "Namespace : $NAMESPACE"
echo "PF Admin  : $PF_ADMIN_URL"
echo "Client ID : $CLIENT_ID"

# Export existing OAuth client
HTTP_CODE=$(curl -sk \
  --connect-timeout 10 \
  --max-time 60 \
  -u "${PF_ADMIN_USER}:${PF_ADMIN_PASSWORD}" \
  -H "X-XSRF-Header: PingFederate" \
  -H "Accept: application/json" \
  -o "$OUTPUT_FILE" \
  -w "%{http_code}" \
  "$API_URL")

if [[ "$HTTP_CODE" != "200" ]]; then
    echo "ERROR: OAuth client export failed. HTTP $HTTP_CODE"
    cat "$OUTPUT_FILE"
    rm -f "$OUTPUT_FILE"
    exit 1
fi

# Validate JSON
if ! jq empty "$OUTPUT_FILE"; then
    echo "ERROR: Invalid JSON response"
    exit 1
fi

chmod 600 "$OUTPUT_FILE"

echo ""
echo "SUCCESS: OAuth client exported"
echo "File: $OUTPUT_FILE"

echo ""
echo "Exported client summary:"
jq '{
  clientId,
  name,
  description,
  enabled,
  grantTypes,
  redirectUris,
  restrictedScopes,
  defaultAccessTokenManagerRef,
  clientAuth
}' "$OUTPUT_FILE"

