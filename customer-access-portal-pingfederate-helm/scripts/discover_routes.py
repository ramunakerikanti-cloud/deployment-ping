import json, os, re, ssl, time, urllib.request, urllib.error

ns = os.environ['POD_NAMESPACE']
token = open('/var/run/secrets/kubernetes.io/serviceaccount/token').read().strip()
ca = '/var/run/secrets/kubernetes.io/serviceaccount/ca.crt'
ctx = ssl.create_default_context(cafile=ca)
#ctx = ssl_context = ssl._create_unverified_context()
api = 'https://kubernetes.default.svc'
headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}

def get_json(url):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, context=ctx, timeout=15) as r:
        return json.load(r)

def patch_json(url, body):
    h = dict(headers); h['Content-Type'] = 'application/merge-patch+json'
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=h, method='PATCH')
    with urllib.request.urlopen(req, context=ctx, timeout=15) as r:
        return json.load(r)

def route_host(namespace, name):
    url = f'{api}/apis/route.openshift.io/v1/namespaces/{namespace}/routes/{name}'
    return get_json(url).get('spec', {}).get('host', '')

def discover_pf_engine_route(namespace):
    url = f'{api}/apis/route.openshift.io/v1/namespaces/{namespace}/routes'
    items = get_json(url).get('items', [])
    matches = []
    for item in items:
        name = item.get('metadata', {}).get('name', '')
        host = item.get('spec', {}).get('host', '')
        if host and re.search(r'(?=.*(?:ping|pf))(?=.*engine)', name, re.I):
            matches.append((name, host))
    if len(matches) != 1:
        raise RuntimeError('Expected exactly one PF Engine Route; discovered: ' + ', '.join(n for n, _ in matches))
    print('Auto-discovered PingFederate Engine Route:', matches[0][0], flush=True)
    return matches[0][1]

pf_route = os.environ.get('PF_ROUTE_NAME', '').strip()
ui_route = os.environ['UI_ROUTE_NAME']
api_route = os.environ['API_ROUTE_NAME']
cm_name = os.environ['CONFIGMAP_NAME']
route_ns = os.environ.get('ROUTE_NAMESPACE') or ns
wait_seconds = int(os.environ.get('ROUTE_WAIT_SECONDS', '300'))
end = time.time() + wait_seconds
while time.time() < end:
    try:
        pf_host = route_host(route_ns, pf_route) if pf_route else discover_pf_engine_route(route_ns)
        ui_host = route_host(ns, ui_route)
        api_host = route_host(ns, api_route)
        if pf_host and ui_host and api_host:
            break
    except Exception as e:
        print('Waiting for OpenShift Routes:', str(e), flush=True)
    time.sleep(5)
else:
    raise SystemExit(f'Timed out waiting for routes: PF={pf_route or "auto-discovery"}, UI={ui_route}, API={api_route}')

authority = 'https://' + pf_host.rstrip('/')
discovery_url = authority + '/.well-known/openid-configuration'
req = urllib.request.Request(discovery_url, headers={'Accept': 'application/json'})
with urllib.request.urlopen(req, context=ssl._create_unverified_context(), timeout=20) as r:
    metadata = json.load(r)
if not metadata.get('issuer') or not metadata.get('jwks_uri'):
    raise SystemExit('PingFederate discovery document is missing issuer or jwks_uri')

ui_origin = 'https://' + ui_host
api_url = 'https://' + api_host
client_id = os.environ['OIDC_CLIENT_ID']
scope = os.environ.get('OIDC_SCOPE', 'openid profile email')
roles_claim = os.environ.get('OIDC_ROLES_CLAIM', 'roles')
audience = os.environ.get('OIDC_AUDIENCE', '')
frontend = {
  'OIDC_AUTHORITY': authority,
  'OIDC_CLIENT_ID': client_id,
  'OIDC_REDIRECT_URI': ui_origin + '/callback',
  'OIDC_POST_LOGOUT_REDIRECT_URI': ui_origin + '/',
  'API_URL': api_url,
  'OIDC_SCOPE': scope
}
backend = {
  'oidcAuthority': authority,
  'issuer': metadata['issuer'],
  'jwksUri': metadata['jwks_uri'],
  'audience': audience,
  'rolesClaim': roles_claim,
  'corsOrigin': ui_origin
}
cm_url = f'{api}/api/v1/namespaces/{ns}/configmaps/{cm_name}'
patch_json(cm_url, {'data': {
  'runtime-config.js': 'window.__APP_CONFIG__ = ' + json.dumps(frontend, separators=(',', ':')) + ';\n',
  'backend-config.json': json.dumps(backend, separators=(',', ':')) + '\n'
}})
print('Runtime configuration generated from OpenShift Routes:')
print('  PingFederate issuer:', metadata['issuer'])
print('  Frontend:', ui_origin)
print('  Callback:', frontend['OIDC_REDIRECT_URI'])
print('  API:', api_url)
print('  ConfigMap:', cm_name)
