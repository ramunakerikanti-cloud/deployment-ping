
#!/usr/bin/env bash
#
# migrate_pf_oauth_client.sh
#
# Update Customer Portal OAuth redirect URIs based on
# routes discovered from the active OpenShift project.
#
# Default mode: DRY RUN
# Actual update: --apply
#
# Requirements: oc, jq, curl
#

set -Eeuo pipefail

# ============================================================
# CONFIGURATION
# ============================================================

NAMESPACE="${NAMESPACE:-$(oc project -q)}"
CLIENT_ID="${CLIENT_ID:-customer-portal-pf}"

: "${PF_ADMIN_USER:?Set PF_ADMIN_USER}"
: "${PF_ADMIN_PASSWORD:?Set PF_ADMIN_PASSWORD}"

MODE="dry-run"

case "${1:-}" in
    --apply) MODE="apply" ;;
    --check-only|"") MODE="dry-run" ;;
    *)
        echo "Usage: $0 [--check-only|--apply]"
        exit 1
        ;;
esac

WORKDIR="${WORKDIR:-./pf-oauth-migration}"
mkdir -p "$WORKDIR"
chmod 700 "$WORKDIR"

BACKUP_FILE="${WORKDIR}/${CLIENT_ID}-before.json"
UPDATED_FILE="${WORKDIR}/${CLIENT_ID}-updated.json"
RESPONSE_FILE="${WORKDIR}/${CLIENT_ID}-response.json"

# ============================================================
# DEPENDENCY CHECK
# ============================================================

for CMD in oc jq curl; do
    command -v "$CMD" >/dev/null 2>&1 || {
        echo "ERROR: Required command not found: $CMD"
        exit 1
    }
done

echo "================================================"
echo "PingFederate OAuth Client Environment Migration"
echo "================================================"

echo "Namespace : $NAMESPACE"
echo "Client ID : $CLIENT_ID"
echo "Mode      : $MODE"

# ============================================================
# DISCOVER PINGFEDERATE ADMIN ROUTE
# ============================================================

echo ""
echo "[1/6] Discovering PingFederate Admin Route..."

ROUTES_JSON=$(oc get routes -n "$NAMESPACE" -o json)

PF_ADMIN_HOST=$(jq -r '
  [
    .items[]
    | select(
        (
          (.metadata.name // "") + " " +
          (.spec.host // "") + " " +
          (.spec.to.name // "")
        ) | test("pf-admin|pingfederate-admin|pfadmin"; "i")
      )
  ]
  | if length == 1 then .[0].spec.host else empty end
' <<< "$ROUTES_JSON")

if [[ -z "$PF_ADMIN_HOST" ]]; then
    echo "ERROR: PF Admin route missing or ambiguous."
    jq -r '
      .items[]
      | select(
          ((.metadata.name // "") + " " + (.spec.host // ""))
          | test("pf-admin|pingfederate-admin|pfadmin"; "i")
        )
      | "\(.metadata.name) -> \(.spec.host)"
    ' <<< "$ROUTES_JSON"
    exit 1
fi

PF_ADMIN_URL="https://${PF_ADMIN_HOST}"

echo "PF Admin URL: $PF_ADMIN_URL"

# ============================================================
# DISCOVER CUSTOMER PORTAL FRONTEND ROUTE
# ============================================================

echo ""
echo "[2/6] Discovering Customer Portal frontend Route..."

PORTAL_HOST=$(jq -r '
  [
    .items[]
    | select(
        (
          (.metadata.name // "") + " " +
          (.spec.host // "")
        ) | test("customer-portal"; "i")
      )
    | select(
        (
          (.metadata.name // "") + " " +
          (.spec.host // "")
        ) | test("api|backend"; "i") | not
      )
  ]
  | if length == 1 then .[0].spec.host else empty end
' <<< "$ROUTES_JSON")

if [[ -z "$PORTAL_HOST" ]]; then
    echo "ERROR: Customer Portal frontend route missing or ambiguous."
    echo "Available matching routes:"
    jq -r '
      .items[]
      | select(
          ((.metadata.name // "") + " " + (.spec.host // ""))
          | test("customer-portal"; "i")
        )
      | "\(.metadata.name) -> \(.spec.host)"
    ' <<< "$ROUTES_JSON"
    exit 1
fi

PORTAL_URL="https://${PORTAL_HOST}"

echo "Customer Portal: $PORTAL_URL"

# ============================================================
# BUILD DESTINATION URIS
# ============================================================

NEW_REDIRECT_URI="${PORTAL_URL}/*"
NEW_LOGOUT_URI="${PORTAL_URL}/"

echo ""
echo "Destination configuration:"
echo "Redirect URI      : $NEW_REDIRECT_URI"
echo "Post-Logout URI   : $NEW_LOGOUT_URI"

# ============================================================
# GET EXISTING OAUTH CLIENT
# ============================================================

echo ""
echo "[3/6] Retrieving existing OAuth client..."

API_URL="${PF_ADMIN_URL}/pf-admin-api/v1/oauth/clients/${CLIENT_ID}"

HTTP_CODE=$(curl -sk \
    --connect-timeout 10 \
    --max-time 60 \
    -u "${PF_ADMIN_USER}:${PF_ADMIN_PASSWORD}" \
    -H "X-XSRF-Header: PingFederate" \
    -H "Accept: application/json" \
    -o "$BACKUP_FILE" \
    -w "%{http_code}" \
    "$API_URL")

if [[ "$HTTP_CODE" != "200" ]]; then
    echo "ERROR: GET OAuth client failed. HTTP $HTTP_CODE"
    cat "$BACKUP_FILE"
    exit 1
fi

jq empty "$BACKUP_FILE"

chmod 600 "$BACKUP_FILE"

if [[ "$(jq -r '.clientId // empty' "$BACKUP_FILE")" != "$CLIENT_ID" ]]; then
    echo "ERROR: Retrieved client ID does not match $CLIENT_ID"
    exit 1
fi

if [[ "$(jq -r '.enabled // false' "$BACKUP_FILE")" != "true" ]]; then
    echo "WARNING: OAuth client is currently disabled."
fi

echo "Original configuration backed up:"
echo "$BACKUP_FILE"

# ============================================================
# VALIDATE CLIENT CONFIGURATION
# ============================================================

echo ""
echo "[4/6] Validating existing client..."

jq -e '
    (.redirectUris | type == "array")
    and (.oidcPolicy | type == "object")
    and (.oidcPolicy.postLogoutRedirectUris | type == "array")
' "$BACKUP_FILE" >/dev/null || {
    echo "ERROR: Unexpected OAuth client JSON structure."
    exit 1
}

echo "Existing redirect URIs:"
jq -r '.redirectUris[]' "$BACKUP_FILE"

echo ""
echo "Existing post-logout redirect URIs:"
jq -r '.oidcPolicy.postLogoutRedirectUris[]' "$BACKUP_FILE"

# ============================================================
# UPDATE ONLY REDIRECT URI FIELDS
# ============================================================

echo ""
echo "[5/6] Preparing updated OAuth client JSON..."

jq \
  --arg redirect "$NEW_REDIRECT_URI" \
  --arg logout "$NEW_LOGOUT_URI" \
  '
  .redirectUris = [$redirect]
  |
  .oidcPolicy.postLogoutRedirectUris = [$logout]
  ' "$BACKUP_FILE" > "$UPDATED_FILE"

chmod 600 "$UPDATED_FILE"

jq '{
    clientId,
    enabled,
    grantTypes,
    redirectUris,
    requireProofKeyForCodeExchange,
    clientAuthentication,
    oidcPolicy: {
        logoutMode: .oidcPolicy.logoutMode,
        postLogoutRedirectUris:
          .oidcPolicy.postLogoutRedirectUris
    }
}' "$UPDATED_FILE"

# ============================================================
# APPLY OR DRY RUN
# ============================================================

if [[ "$MODE" == "dry-run" ]]; then
    echo ""
    echo "DRY RUN COMPLETE"
    echo "No PingFederate configuration was changed."
    echo "Review: $UPDATED_FILE"
    echo "Backup: $BACKUP_FILE"
    exit 0
fi

echo ""
echo "Applying OAuth client update..."

HTTP_CODE=$(curl -sk \
    --connect-timeout 10 \
    --max-time 60 \
    -u "${PF_ADMIN_USER}:${PF_ADMIN_PASSWORD}" \
    -X PUT \
    -H "X-XSRF-Header: PingFederate" \
    -H "Content-Type: application/json" \
    -H "Accept: application/json" \
    --data-binary "@${UPDATED_FILE}" \
    -o "$RESPONSE_FILE" \
    -w "%{http_code}" \
    "$API_URL")

if [[ "$HTTP_CODE" != "200" ]]; then
    echo "ERROR: OAuth client update failed. HTTP $HTTP_CODE"
    cat "$RESPONSE_FILE"
    exit 1
fi

# ============================================================
# VERIFY UPDATED CLIENT
# ============================================================

echo ""
echo "[6/6] Verifying updated OAuth client..."

VERIFY_CODE=$(curl -sk \
    --connect-timeout 10 \
    --max-time 60 \
    -u "${PF_ADMIN_USER}:${PF_ADMIN_PASSWORD}" \
    -H "X-XSRF-Header: PingFederate" \
    -H "Accept: application/json" \
    -o "$RESPONSE_FILE" \
    -w "%{http_code}" \
    "$API_URL")

if [[ "$VERIFY_CODE" != "200" ]]; then
    echo "ERROR: Unable to verify updated client."
    exit 1
fi

jq -e \
  --arg redirect "$NEW_REDIRECT_URI" \
  --arg logout "$NEW_LOGOUT_URI" \
  '
    .redirectUris == [$redirect]
    and .oidcPolicy.postLogoutRedirectUris == [$logout]
  ' "$RESPONSE_FILE" >/dev/null || {
      echo "ERROR: Verification failed."
      jq '{redirectUris, oidcPolicy}' "$RESPONSE_FILE"
      exit 1
  }

echo ""
echo "================================================"
echo "SUCCESS: OAuth Client Updated"
echo "================================================"

jq '{
    clientId,
    redirectUris,
    postLogoutRedirectUris:
      .oidcPolicy.postLogoutRedirectUris
}' "$RESPONSE_FILE"

echo ""
echo "Backup file : $BACKUP_FILE"
echo "Updated file: $UPDATED_FILE"

