#!/usr/bin/env bash

set -Eeuo pipefail


KEYCLOAK_URL="https://keycloak-letter4john13-dev.apps.rm2.thpm.p1.openshiftapps.com"
REALM="pingidentity-ciam"


TOKEN=$(curl -sk -X POST "$KEYCLOAK_URL/realms/master/protocol/openid-connect/token" -H "Content-Type: application/x-www-form-urlencoded" --data-urlencode "client_id=admin-cli" --data-urlencode "grant_type=password" --data-urlencode "username=admin" --data-urlencode "password=admin" | jq -er '.access_token')

curl -sk -X POST "$KEYCLOAK_URL/admin/realms/$REALM/partialImport" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" --data-binary @users.json | jq . 

