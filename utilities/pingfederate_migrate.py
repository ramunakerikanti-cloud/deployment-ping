#!/usr/bin/env python3
"""Migrate a PingFederate configuration export ZIP to another OpenShift namespace.

Python 3.9+; standard library only. Requires `oc` for automatic discovery unless
all required target hosts/service are supplied explicitly.

Safe defaults:
  * dry-run unless --apply is supplied
  * never changes the input ZIP
  * never imports configuration into PingFederate
  * only changes identified source environment endpoints
  * writes a separate migration report (no credential values are logged)

Example:
  python3 pingfederate_migrate.py source.zip target.zip --namespace target-ns

Explicit overrides:
  python3 pingfederate_migrate.py source.zip target.zip --namespace target-ns \
    --engine-host pf-engine.apps.example.com \
    --admin-host pf-admin.apps.example.com \
    --keycloak-host keycloak.apps.example.com \
    --ldap-service pingdirectory --ldap-port 389 --apply
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

TEXT_EXTENSIONS = ('.xml', '.json', '.properties', '.txt', '.yaml', '.yml', '.conf')


def run_oc(namespace: str, *args: str) -> dict:
    cmd = ['oc', '-n', namespace, *args, '-o', 'json']
    try:
        p = subprocess.run(cmd, check=True, capture_output=True, text=True)
    except FileNotFoundError as e:
        raise RuntimeError("`oc` was not found. Install the OpenShift CLI or supply explicit target values.") from e
    except subprocess.CalledProcessError as e:
        detail = (e.stderr or e.stdout or '').strip()
        raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{detail}") from e
    return json.loads(p.stdout)


def host_only(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlsplit(value if '://' in value else '//' + value)
    host = parsed.netloc or parsed.path
    if not host or '/' in host or any(c.isspace() for c in host):
        raise ValueError(f"Expected hostname or URL, got: {value}")
    return host.rstrip('/')


def choose_route(routes: list[dict], explicit: str | None, patterns: tuple[str, ...], label: str) -> tuple[str, str]:
    if explicit:
        return '(explicit)', host_only(explicit)  # type: ignore[return-value]
    matches = []
    for route in routes:
        name = route.get('metadata', {}).get('name', '')
        host = route.get('spec', {}).get('host')
        if host and any(re.search(p, name, re.I) for p in patterns):
            matches.append((name, host))
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise RuntimeError(f"Could not auto-detect {label} Route. Pass its hostname or route name explicitly.")
    names = ', '.join(f'{n} ({h})' for n, h in matches)
    raise RuntimeError(f"Ambiguous {label} Routes: {names}. Supply an explicit --{label}-host or route selector.")


def discover_targets(args) -> dict:
    routes = run_oc(args.namespace, 'get', 'routes').get('items', []) if not (args.engine_host and args.keycloak_host and args.admin_host) else []
    engine_name, engine = choose_route(routes, args.engine_host, (r'ping.*federate.*engine', r'pf.*engine'), 'engine')
    admin_name, admin = choose_route(routes, args.admin_host, (r'ping.*federate.*admin', r'pf.*admin'), 'admin')
    keycloak_name, keycloak = choose_route(routes, args.keycloak_host, (r'keycloak',), 'keycloak')

    ldap_service = args.ldap_service
    ldap_port = args.ldap_port
    if not ldap_service or not ldap_port:
        services = run_oc(args.namespace, 'get', 'services').get('items', [])
        candidates = []
        for svc in services:
            name = svc.get('metadata', {}).get('name', '')
            if not re.search(r'ping.?directory|directory', name, re.I):
                continue
            ports = svc.get('spec', {}).get('ports', [])
            for port in ports:
                pnum = port.get('port')
                pname = str(port.get('name', '')).lower()
                if pnum and (pnum in (389, 636) or 'ldap' in pname):
                    candidates.append((name, int(pnum)))
        if ldap_service and not ldap_port:
            matches = [p for n, p in candidates if n == ldap_service]
            if len(set(matches)) == 1:
                ldap_port = matches[0]
        elif ldap_port and not ldap_service:
            matches = [n for n, p in candidates if p == ldap_port]
            if len(set(matches)) == 1:
                ldap_service = matches[0]
        elif not ldap_service and not ldap_port:
            if len(candidates) == 1:
                ldap_service, ldap_port = candidates[0]
            else:
                raise RuntimeError('Could not uniquely identify PingDirectory Service/LDAP port. Supply --ldap-service and --ldap-port.')
    if not ldap_service or not ldap_port:
        raise RuntimeError('LDAP target is incomplete. Supply both --ldap-service and --ldap-port.')

    return {
        'engine': {'route': engine_name, 'host': engine, 'url': f'{args.scheme}://{engine}'},
        'admin': {'route': admin_name, 'host': admin, 'url': f'{args.scheme}://{admin}'},
        'keycloak': {'route': keycloak_name, 'host': keycloak, 'url': f'{args.scheme}://{keycloak}'},
        'ldap': {'service': ldap_service, 'host': f'{ldap_service}.{args.namespace}.svc.cluster.local', 'port': int(ldap_port)},
    }


def decode_text(data: bytes) -> str | None:
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return None


def source_environment(zin: zipfile.ZipFile) -> dict:
    # Derive old Keycloak and PF engine endpoints from the archive itself.
    result = {'keycloak_hosts': set(), 'engine_hosts': set(), 'ldap_hosts': set()}
    for name in zin.namelist():
        text = decode_text(zin.read(name))
        if text is None:
            continue
        if name == 'connections/0/37da13253f490dbb8d465af8a7a455e8.xml':
            for u in re.findall(r'https?://([^/<>\s"\']+)', text):
                if 'keycloak' in u.lower():
                    result['keycloak_hosts'].add(u)
        if name == 'sourceid-saml2-local-metadata.xml':
            for u in re.findall(r'https?://([^/<>\s"\']+)', text):
                if 'pingfederate' in u.lower() or 'pf-' in u.lower():
                    result['engine_hosts'].add(u)
        if name == 'pingfederate-ldap-ds.xml':
            for h in re.findall(r'<ldap:host>([^<]+)</ldap:host>', text):
                result['ldap_hosts'].add(h.strip())
    return result


def migrate_bytes(name: str, data: bytes, source: dict, targets: dict, scheme: str) -> tuple[bytes, list[dict]]:
    text = decode_text(data)
    if text is None or not name.lower().endswith(TEXT_EXTENSIONS):
        return data, []
    original = text
    changes = []

    def replace(old: str, new: str, reason: str):
        nonlocal text
        if old and old != new and old in text:
            count = text.count(old)
            text = text.replace(old, new)
            changes.append({'reason': reason, 'count': count})

    # Exact old hosts, not a broad global rewrite of arbitrary external URLs.
    for old in sorted(source['keycloak_hosts']):
        replace(old, targets['keycloak']['host'], 'Keycloak Route host')
    for old in sorted(source['engine_hosts']):
        replace(old, targets['engine']['host'], 'PingFederate Engine Route host')

    # The archive's two known PF-local callback/base references. Limit to connection
    # objects and OAuth allowed-origin configuration; do not rewrite arbitrary localhost URLs.
    if name.startswith('connections/0/'):
        replace(f'{scheme}://localhost:9031', targets['engine']['url'], 'PingFederate engine localhost URL')
        other_scheme = 'http' if scheme == 'https' else 'https'
        replace(f'{other_scheme}://localhost:9031', targets['engine']['url'], 'PingFederate engine localhost URL')
    if name == 'oauth-authz-server-settings.xml':
        replace('https://localhost:9031', targets['engine']['url'], 'OAuth allowed origin')
        replace('http://localhost:9031', targets['engine']['url'], 'OAuth allowed origin')

    # Update LDAP hostname/port and matching host tag while preserving credentials and TLS flags.
    if name == 'pingfederate-ldap-ds.xml':
        new_ldap = f"{targets['ldap']['host']}:{targets['ldap']['port']}"
        for old in sorted(source['ldap_hosts']):
            replace(old, new_ldap, 'PingDirectory LDAP Service')

    if text == original:
        return data, []
    # Validate XML syntax after textual substitutions without reserializing it.
    if name.lower().endswith('.xml'):
        try:
            ET.fromstring(text.encode('utf-8'))
        except ET.ParseError as e:
            raise RuntimeError(f'XML validation failed after editing {name}: {e}') from e
    return text.encode('utf-8'), changes


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('input_zip', type=Path)
    p.add_argument('output_zip', type=Path)
    p.add_argument('--namespace', required=True)
    p.add_argument('--scheme', choices=('https', 'http'), default='https')
    p.add_argument('--engine-host', help='Target PF Engine Route hostname or URL')
    p.add_argument('--admin-host', help='Target PF Admin Route hostname or URL')
    p.add_argument('--keycloak-host', help='Target Keycloak Route hostname or URL')
    p.add_argument('--ldap-service', help='Target PingDirectory Service name')
    p.add_argument('--ldap-port', type=int, choices=(389, 636), help='Target LDAP service port')
    p.add_argument('--apply', action='store_true', help='Write the migrated ZIP; without this, perform dry-run only')
    p.add_argument('--report', type=Path, help='Report path (default: OUTPUT.report.json)')
    args = p.parse_args()

    if not args.input_zip.is_file():
        p.error(f'Input archive does not exist: {args.input_zip}')
    if args.input_zip.resolve() == args.output_zip.resolve():
        p.error('Input and output ZIP paths must be different.')

    try:
        targets = discover_targets(args)
        with zipfile.ZipFile(args.input_zip, 'r') as zin:
            bad = zin.testzip()
            if bad:
                raise RuntimeError(f'Input ZIP integrity check failed at entry: {bad}')
            source = source_environment(zin)
            if not source['keycloak_hosts']:
                raise RuntimeError('Could not identify the Keycloak host in the expected OIDC connection XML.')
            if not source['engine_hosts']:
                raise RuntimeError('Could not identify the PF Engine host in sourceid-saml2-local-metadata.xml.')
            if not source['ldap_hosts']:
                raise RuntimeError('Could not identify LDAP host in pingfederate-ldap-ds.xml.')

            changed_entries = {}
            planned = []
            output_entries = []
            for info in zin.infolist():
                payload, changes = migrate_bytes(info.filename, zin.read(info.filename), source, targets, args.scheme)
                if changes:
                    changed_entries[info.filename] = changes
                    planned.append(info.filename)
                output_entries.append((info, payload))

        report = {
            'input_archive': str(args.input_zip),
            'output_archive': str(args.output_zip) if args.apply else None,
            'namespace': args.namespace,
            'mode': 'apply' if args.apply else 'dry-run',
            'targets': targets,
            'source_environment': {
                'keycloak_hosts': sorted(source['keycloak_hosts']),
                'engine_hosts': sorted(source['engine_hosts']),
                'ldap_hosts': sorted(source['ldap_hosts']),
            },
            'changed_entries': changed_entries,
            'changed_entry_count': len(changed_entries),
            'warnings': [
                'Keycloak client redirect URIs and valid post-logout redirect URIs must also be updated in the target Keycloak realm/client.',
                'SAML entity IDs, signing/encryption certificates, private keys, client secrets and other external IdP URLs were not rewritten.',
                'Confirm PingDirectory TLS mode and service port; this migration preserves the archive LDAP TLS flags.',
                'Confirm PF public base URL/proxy settings and verify generated OIDC/SAML endpoints after import and activation.',
                'Admin Route is discovered and recorded for reference; it is not substituted for the Engine Route.',
            ],
        }

        report_path = args.report or args.output_zip.with_suffix('.report.json')
        report_path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')

        if args.apply:
            args.output_zip.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(args.output_zip, 'w') as zout:
                for info, payload in output_entries:
                    zout.writestr(info, payload)
                zout.writestr('openshift-migration-report.json', json.dumps(report, indent=2) + '\n')
            with zipfile.ZipFile(args.output_zip, 'r') as check:
                bad = check.testzip()
                if bad:
                    raise RuntimeError(f'Output ZIP integrity check failed at entry: {bad}')
            print(f'Migrated ZIP: {args.output_zip}')
        else:
            print('DRY RUN only. No migrated ZIP was written. Re-run with --apply to create it.')
        print(f'Report: {report_path}')
        print(f"Namespace: {args.namespace}")
        print(f"PF Engine: {targets['engine']['url']}")
        print(f"PF Admin:  {targets['admin']['url']}")
        print(f"Keycloak:  {targets['keycloak']['url']}")
        print(f"LDAP:      {targets['ldap']['host']}:{targets['ldap']['port']}")
        print(f'Entries that will change: {len(planned)}')
        for name in planned:
            print(f'  - {name}')
        return 0
    except (RuntimeError, ValueError, zipfile.BadZipFile, OSError, json.JSONDecodeError) as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
