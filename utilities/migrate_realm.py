#!/usr/bin/env python3
"""Migrate Keycloak realm endpoints from values embedded in the input JSON
into routes discovered from the currently selected OpenShift project.

No namespace, cluster domain, route hostname, route name, or realm is
hardcoded. Source endpoints are read from the input realm; destination
endpoints are read from the active `oc` context.
"""
import argparse
import base64
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.I)
CALLBACK_RE = re.compile(r"/sp/([^/]+)/cb\.openid")
COMPONENTS = ("keycloak", "pingfederate_engine", "pingfederate_admin", "customer_portal")
LABELS = {
    "keycloak": "Keycloak",
    "pingfederate_engine": "PingFederate Engine",
    "pingfederate_admin": "PingFederate Admin",
    "customer_portal": "Customer Portal",
}


def run_oc(args):
    p = subprocess.run(["oc", *args], text=True, capture_output=True, timeout=30)
    if p.returncode:
        raise RuntimeError(f"oc {' '.join(args)} failed: {(p.stderr or p.stdout).strip()}")
    return p.stdout


def walk_strings(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from walk_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_strings(v)
    elif isinstance(obj, str):
        yield obj


def clean_url(s):
    return s.rstrip(".,;)]}")


def origin(url):
    p = urlparse(clean_url(url.strip()))
    return f"{p.scheme}://{p.netloc}" if p.scheme and p.netloc else None


def decode_issuer(callback):
    m = CALLBACK_RE.search(callback)
    if not m:
        return None
    token = m.group(1)
    try:
        token += "=" * (-len(token) % 4)
        payload = json.loads(base64.urlsafe_b64decode(token).decode("utf-8"))
        return payload.get("iss")
    except Exception:
        return None


def encode_issuer(issuer):
    raw = json.dumps({"iss": issuer}, separators=(",", ":")).replace("/", r"\/")
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def classify_host(host, path=""):
    h = (host or "").lower()
    p = (path or "").lower()
    if "keycloak" in h or "/realms/" in p:
        return "keycloak"
    if "pf-admin" in h or "pingfederate-admin" in h or ("pfadmin" in h):
        return "pingfederate_admin"
    if "pf-engine" in h or "pingfederate-engine" in h or "pingfederate" in h:
        return "pingfederate_engine"
    if "customer-portal" in h or "customerportal" in h:
        return "customer_portal"
    return None


def discover_source(realm):
    found = {k: set() for k in COMPONENTS}
    hosts = set()
    for value in walk_strings(realm):
        for match in URL_RE.finditer(value):
            url = clean_url(match.group(0))
            p = urlparse(url)
            o = origin(url)
            if not o:
                continue
            hosts.add(p.hostname or "")
            kind = classify_host(p.hostname, p.path)
            if kind:
                found[kind].add(o)
            issuer = decode_issuer(url)
            if issuer:
                io = origin(issuer)
                ip = urlparse(issuer)
                if io:
                    found["keycloak"].add(io)
                    hosts.add(ip.hostname or "")
        # Callback values can be embedded in strings not fully matched by URL_RE.
        if "/sp/" in value and "cb.openid" in value:
            issuer = decode_issuer(value)
            if issuer and origin(issuer):
                found["keycloak"].add(origin(issuer))
                hosts.add(urlparse(issuer).hostname or "")

    domains = sorted({h.split(".", 1)[1] for h in hosts if "." in h})
    # Infer source namespace from common route-host suffix after known route prefixes.
    suffixes = []
    prefixes = ("keycloak-", "customer-portal-", "pingfederate-engine-", "pingfederate-admin-", "ciam-auth-pf-engine-", "ciam-auth-pf-admin-")
    for h in hosts:
        first = h.split(".", 1)[0]
        for prefix in prefixes:
            if first.startswith(prefix) and len(first) > len(prefix):
                suffixes.append(first[len(prefix):])
                break
    source_ns = None
    if suffixes:
        # Most common suffix; avoids assuming all components share an identical route prefix.
        source_ns = max(set(suffixes), key=suffixes.count)
    return {k: sorted(v) for k, v in found.items()}, source_ns, domains


def discover_target():
    namespace = run_oc(["project", "-q"]).strip()
    if not namespace:
        raise RuntimeError("Could not determine active OpenShift project (`oc project -q`).")
    data = json.loads(run_oc(["get", "routes", "-n", namespace, "-o", "json"]))
    routes = data.get("items", [])
    found = {k: [] for k in COMPONENTS}
    for route in routes:
        spec = route.get("spec", {})
        host = spec.get("host")
        if not host:
            continue
        name = route.get("metadata", {}).get("name", "")
        labels = route.get("metadata", {}).get("labels", {}) or {}
        annotations = route.get("metadata", {}).get("annotations", {}) or {}
        haystack = " ".join([name, host, *[str(x) for x in labels.values()], *[str(x) for x in annotations.values()]]).lower()
        kind = classify_host(haystack, "")
        if kind:
            found[kind].append((f"https://{host}", name, host))
    targets = {}
    for kind, matches in found.items():
        # Prefer exact component identifiers; otherwise accept a unique matching route.
        if len(matches) == 1:
            targets[kind] = matches[0][0]
        elif len(matches) > 1:
            exact_tokens = {
                "keycloak": ("keycloak",),
                "pingfederate_engine": ("pf-engine", "pingfederate-engine"),
                "pingfederate_admin": ("pf-admin", "pingfederate-admin"),
                "customer_portal": ("customer-portal",),
            }[kind]
            preferred = [m for m in matches if any(t in m[1].lower() for t in exact_tokens)]
            if len(preferred) == 1:
                targets[kind] = preferred[0][0]
            else:
                detail = ", ".join(f"{n} ({h})" for _, n, h in matches)
                raise RuntimeError(f"Multiple destination routes match {LABELS[kind]}: {detail}. Route selection is ambiguous.")
    if "keycloak" not in targets:
        raise RuntimeError("Destination Keycloak route was not found in the active project. Check `oc get routes` and route naming/labels.")
    if "pingfederate_engine" not in targets:
        raise RuntimeError("Destination PingFederate Engine route was not found in the active project. Admin route is not a substitute.")
    domains = sorted({u.split("//", 1)[1].split("/", 1)[0].split(".", 1)[1] for u in targets.values() if "." in u.split("//", 1)[1]})
    try:
        api_server = run_oc(["whoami", "--show-server"]).strip()
    except Exception:
        api_server = "Unavailable"
    return namespace, api_server, domains, targets, found


def replace_origins(obj, mapping):
    if isinstance(obj, dict):
        return {k: replace_origins(v, mapping) for k, v in obj.items()}
    if isinstance(obj, list):
        return [replace_origins(v, mapping) for v in obj]
    if isinstance(obj, str):
        out = obj
        for old in sorted(mapping, key=len, reverse=True):
            out = out.replace(old, mapping[old])
        return out
    return obj


def find_broker(realm):
    matches = [c for c in realm.get("clients", []) if isinstance(c, dict) and c.get("clientId") == "identity-broker"]
    if len(matches) != 1:
        raise RuntimeError(f"Expected exactly one identity-broker client; found {len(matches)}.")
    return matches[0]


def main():
    ap = argparse.ArgumentParser(description="Migrate realm endpoints from input-file source to active OpenShift target context.")
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    src = Path(args.input)
    dst = Path(args.output)
    if not src.is_file():
        raise RuntimeError(f"Input file not found: {src}")
    if src.resolve() == dst.resolve():
        raise RuntimeError("Input and output paths must be different.")
    with src.open(encoding="utf-8") as f:
        realm = json.load(f)
    realm_name = realm.get("realm")
    if not isinstance(realm_name, str) or not realm_name:
        raise RuntimeError("Input JSON does not contain a valid top-level 'realm' value.")

    source, source_ns, source_domains = discover_source(realm)
    target_ns, target_api_server, target_domains, targets, route_inventory = discover_target()

    print("\nSOURCE / TARGET ENVIRONMENT\n" + "=" * 64)
    print("Source namespace : Not stored as a namespace field in Keycloak realm JSON")
    if source_ns:
        print(f"Source route suffix: {source_ns} (derived from old route hostnames; not asserted as namespace)")
    print(f"Source domain(s) : {', '.join(source_domains) or 'Not found in input JSON'}")
    print(f"Target namespace : {target_ns} (active oc project)")
    print(f"Target API server : {target_api_server}")
    print(f"Target domain(s) : {', '.join(target_domains) or 'Not derivable from discovered routes'}")
    print(f"Realm            : {realm_name} (from input JSON)")

    print("\nDESTINATION ROUTES DISCOVERED FROM ACTIVE CONTEXT\n" + "=" * 64)
    for kind in COMPONENTS:
        print(f"{LABELS[kind]:22}: {targets.get(kind, 'Not found (optional unless source value exists)')}")

    mapping = {}
    for kind in COMPONENTS:
        old_values = source[kind]
        if old_values and kind not in targets:
            raise RuntimeError(f"Source {LABELS[kind]} endpoint(s) exist in input JSON, but no matching destination route was found in active project '{target_ns}'.")
        for old in old_values:
            mapping[old] = targets[kind]

    print("\nSOURCE TO TARGET MAPPING\n" + "=" * 64)
    if not mapping:
        raise RuntimeError("No source endpoint origins were identified in the input JSON; refusing to write an unchanged realm.")
    for old, new in sorted(mapping.items()):
        print(f"OLD: {old}\nNEW: {new}\n")

    migrated = replace_origins(realm, mapping)
    broker = find_broker(migrated)
    callback = f"{targets['pingfederate_engine']}/sp/{encode_issuer(targets['keycloak'] + '/realms/' + realm_name)}/cb.openid"
    redirects = broker.setdefault("redirectUris", [])
    if not isinstance(redirects, list):
        raise RuntimeError("identity-broker.redirectUris must be a JSON array.")
    redirects = [u for u in redirects if not (isinstance(u, str) and "/sp/" in u and "cb.openid" in u)]
    if callback not in redirects:
        redirects.append(callback)
    broker["redirectUris"] = redirects

    # Preserve paths and wildcard suffixes; collapse duplicate redirect/web-origin entries.
    for client in migrated.get("clients", []):
        if not isinstance(client, dict):
            continue
        for field in ("redirectUris", "webOrigins"):
            vals = client.get(field)
            if isinstance(vals, list):
                seen, unique = set(), []
                for value in vals:
                    key = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
                    if key not in seen:
                        seen.add(key)
                        unique.append(value)
                client[field] = unique

    expected_issuer = targets["keycloak"] + "/realms/" + realm_name
    decoded = decode_issuer(callback)
    if decoded != expected_issuer:
        raise RuntimeError(f"Generated callback issuer validation failed. Expected {expected_issuer}; decoded {decoded}.")
    all_text = "\n".join(walk_strings(migrated))
    remaining = [old for old in mapping if old in all_text]
    if remaining:
        raise RuntimeError("Old source origins remain after replacement:\n  " + "\n  ".join(remaining))

    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("w", encoding="utf-8") as f:
        json.dump(migrated, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with dst.open(encoding="utf-8") as f:
        json.load(f)
    print("\nUPDATED IDENTITY-BROKER CALLBACK\n" + "=" * 64 + f"\n{callback}")
    print("\nSUCCESS\n" + "=" * 64 + f"\nMigrated realm JSON written to: {dst}\nTarget callback issuer: VALID\nOld source origins remaining: NONE")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        sys.exit(1)

