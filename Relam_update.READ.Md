ramunakerikanti@Ramus-MacBook-Pro Downloads % python3 update_realm_endpoints.py \
  --input "realm-export-new.json" \
  --output "realm-export-updated.json" \
  --keycloak-url "https://keycloak-letter4john13-dev.apps.rm2.thpm.p1.openshiftapps.com" \    
  --pf-engine-url "https://ping-demo-pf-engine-letter4john13-dev.apps.rm2.thpm.p1.openshiftapps.com"    

Updated identity-broker client:
Client ID: identity-broker
Redirect URI: https://ping-demo-pf-engine-letter4john13-dev.apps.rm2.thpm.p1.openshiftapps.com/sp/eyJpc3MiOiJodHRwczpcL1wva2V5Y2xvYWstbGV0dGVyNGpvaG4xMy1kZXYuYXBwcy5ybTIudGhwbS5wMS5vcGVuc2hpZnRhcHBzLmNvbVwvcmVhbG1zXC9waW5naWRlbnRpdHktY2lhbSJ9/cb.openid

Endpoint update completed.
Input : realm-export-new.json
Output: realm-export-updated.json
Keycloak: https://keycloak-letter4john13-dev.apps.rm2.thpm.p1.openshiftapps.com
PingFederate Engine: https://ping-demo-pf-engine-letter4john13-dev.apps.rm2.thpm.p1.openshiftapps.com
