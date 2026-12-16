#!/usr/bin/env python3
"""Safely migrate Keycloak realm endpoint URLs to routes in the active OpenShift project.

- Reads source endpoints from the input realm JSON (including the issuer embedded
  in the PingFederate identity-broker callback).
- Discovers destination routes from `oc project -q` and `oc get routes`.
- Rewrites endpoint origins only; preserves URL paths, query strings, fragments,
  JSON keys/types/list lengths, secrets, IDs, roles, scopes and all other values.
- Rebuilds only the identity-broker PF callback's encoded Keycloak issuer.
- Supports --check-only to validate and report without writing an output file.

No namespace, cluster domain, route hostname, realm name or service URL is hardcoded.
"""
from __future__ import annotations

import argparse
import base64
import copy
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
PF_CALLBACK_RE = re.compile(r"/sp/([^/]+)/cb\.openid(?:$|[?#])")
COMPONENTS = ("keycloak", "pingfederate_engine", "pingfederate_admin", "customer_portal")
LABELS = {
    "keycloak": "Keycloak",
    "pingfederate_engine": "PingFederate Engine",
    "pingfederate_admin": "PingFederate Admin",
    "customer_portal": "Customer Portal",
}


def run_oc(args: list[str]) -> str:
    proc = subprocess.run(["oc", *args], text=True, capture_output=True, timeout=30)
    if proc.returncode:
        raise RuntimeError(f"oc {' '.join(args)} failed: {(proc.stderr or proc.stdout).strip()}")
    return proc.stdout


def walk_strings(value, path="$", found=None):
    if found is None:
        found = []
    if isinstance(value, dict):
        for key, child in value.items():
            walk_strings(child, f"{path}.{key}", found)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            walk_strings(child, f"{path}[{index}]", found)
    elif isinstance(value, str):
        found.append((path, value))
    return found


def trim_url(value: str) -> str:
    return value.rstrip(".,;)]}\r\n\t")


def get_origin(value: str) -> str | None:
    parsed = urlparse(trim_url(value.strip()))
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc}"


def decode_callback_issuer(value: str) -> str | None:
    match = PF_CALLBACK_RE.search(value)
    if not match:
        return None
    token = match.group(1)
    try:
        token += "=" * (-len(token) % 4)
        payload = json.loads(base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8"))
        issuer = payload.get("iss") if isinstance(payload, dict) else None
        return issuer if isinstance(issuer, str) else None
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def encode_callback_issuer(issuer: str) -> str:
    # Keep the slash-escaped JSON representation used by the existing PF callback.
    compact = json.dumps({"iss": issuer}, separators=(",", ":")).replace("/", r"\/")
    return base64.urlsafe_b64encode(compact.encode("utf-8")).decode("ascii").rstrip("=")


def classify_source_host(host: str, path: str = "") -> str | None:
    # Match the OpenShift route hostname prefixes, not arbitrary public hosts
    # such as www.keycloak.org that may appear in unrelated test clients.
    host = (host or "").lower()
    first_label = host.split(".", 1)[0]
    if first_label == "keycloak" or first_label.startswith("keycloak-"):
        return "keycloak"
    if any(token in first_label for token in ("pf-admin", "pfadmin", "pingfederate-admin", "pingfederateadmin")):
        return "pingfederate_admin"
    if any(token in first_label for token in ("pf-engine", "pfengine", "pingfederate-engine", "pingfederateengine")):
        return "pingfederate_engine"
    if first_label == "customer-portal" or first_label.startswith("customer-portal-") or first_label.startswith("customerportal-"):
        return "customer_portal"
    return None


def discover_source_endpoints(realm: dict) -> dict[str, set[str]]:
    found = {component: set() for component in COMPONENTS}
    for _, value in walk_strings(realm):
        for match in URL_RE.finditer(value):
            url = trim_url(match.group(0))
            parsed = urlparse(url)
            source_origin = get_origin(url)
            if source_origin:
                kind = classify_source_host(parsed.hostname or "", parsed.path)
                if kind:
                    found[kind].add(source_origin)
            issuer = decode_callback_issuer(url)
            if issuer:
                issuer_origin = get_origin(issuer)
                if issuer_origin:
                    found["keycloak"].add(issuer_origin)
        # Callback may be embedded in a longer attribute string.
        if "/sp/" in value and "cb.openid" in value:
            issuer = decode_callback_issuer(value)
            if issuer and get_origin(issuer):
                found["keycloak"].add(get_origin(issuer))
    return found


def route_identity(route: dict) -> tuple[str, str, str, str]:
    metadata = route.get("metadata", {}) or {}
    spec = route.get("spec", {}) or {}
    name = str(metadata.get("name", "")).lower()
    host = str(spec.get("host", "")).lower()
    service = str((spec.get("to") or {}).get("name", "")).lower()
    labels = " ".join(str(v).lower() for v in (metadata.get("labels") or {}).values())
    annotations = " ".join(str(v).lower() for v in (metadata.get("annotations") or {}).values())
    return name, host, service, f"{name} {host} {service} {labels} {annotations}"


def classify_target_route(route: dict) -> str | None:
    name, host, service, haystack = route_identity(route)
    # Check specific service types before generic component words.
    if "keycloak" in haystack:
        return "keycloak"
    if any(t in haystack for t in ("pingfederate-admin", "pingfederateadmin", "pf-admin", "pfadmin")):
        return "pingfederate_admin"
    if any(t in haystack for t in ("pingfederate-engine", "pingfederateengine", "pf-engine", "pfengine")):
        return "pingfederate_engine"
    if "customer-portal" in haystack or "customerportal" in haystack:
        # Avoid selecting the API/backend route as the browser-facing portal.
        tokens = re.split(r"[-_\s]+", name)
        if any(t in tokens for t in ("api", "backend", "service", "internal", "metrics")):
            return None
        return "customer_portal"
    return None


def route_url(route: dict) -> str:
    spec = route.get("spec", {}) or {}
    host = spec.get("host")
    if not host:
        raise RuntimeError("A matched OpenShift Route has no spec.host.")
    scheme = "https" if spec.get("tls") else "http"
    return f"{scheme}://{host}"


def discover_target_routes() -> tuple[str, dict[str, str], dict[str, list[str]]]:
    namespace = run_oc(["project", "-q"]).strip()
    if not namespace:
        raise RuntimeError("Could not determine active namespace using `oc project -q`.")
    route_data = json.loads(run_oc(["get", "routes", "-n", namespace, "-o", "json"]))
    matches = {component: [] for component in COMPONENTS}
    for route in route_data.get("items", []):
        if not (route.get("spec", {}) or {}).get("host"):
            continue
        kind = classify_target_route(route)
        if kind:
            metadata = route.get("metadata", {}) or {}
            matches[kind].append((route_url(route), str(metadata.get("name", "")), str((route.get("spec", {}).get("to") or {}).get("name", ""))))

    targets: dict[str, str] = {}
    inventory: dict[str, list[str]] = {}
    for component, candidates in matches.items():
        inventory[component] = [f"{name} -> {service}: {url}" for url, name, service in candidates]
        if not candidates:
            continue
        # Prefer an exact route name, which avoids ambiguous frontend/API routes.
        exact = [candidate for candidate in candidates if candidate[1].lower() in {
            "keycloak", "customer-portal", "customerportal", "pingfederate-engine",
            "pingfederate-admin", "pf-engine", "pf-admin",
        }]
        selected = exact if len(exact) == 1 else candidates
        if len(selected) != 1:
            details = "; ".join(f"{name} -> {service} ({url})" for url, name, service in selected)
            raise RuntimeError(f"Ambiguous {LABELS[component]} destination routes in namespace {namespace}: {details}")
        targets[component] = selected[0][0]

    required = ("keycloak", "pingfederate_engine", "customer_portal")
    missing = [LABELS[k] for k in required if k not in targets]
    if missing:
        raise RuntimeError("Required destination route(s) not found in active namespace " + namespace + ": " + ", ".join(missing))
    return namespace, targets, inventory


def replace_origins(value, origin_mapping: dict[str, str]):
    if isinstance(value, dict):
        return {key: replace_origins(child, origin_mapping) for key, child in value.items()}
    if isinstance(value, list):
        return [replace_origins(child, origin_mapping) for child in value]
    if isinstance(value, str):
        result = value
        for old in sorted(origin_mapping, key=len, reverse=True):
            result = result.replace(old, origin_mapping[old])
        return result
    return value


def find_identity_broker(realm: dict) -> dict:
    clients = realm.get("clients", [])
    found = [c for c in clients if isinstance(c, dict) and c.get("clientId") == "identity-broker"]
    if len(found) != 1:
        raise RuntimeError(f"Expected exactly one clientId='identity-broker'; found {len(found)}.")
    return found[0]


def update_broker_callback(realm: dict, target_pf_engine: str, target_keycloak: str) -> str:
    broker = find_identity_broker(realm)
    redirects = broker.get("redirectUris")
    if not isinstance(redirects, list):
        raise RuntimeError("identity-broker.redirectUris must be an array.")
    new_callback = f"{target_pf_engine}/sp/{encode_callback_issuer(target_keycloak + '/realms/' + realm['realm'])}/cb.openid"
    indexes = [i for i, item in enumerate(redirects)
               if isinstance(item, str) and "/sp/" in item and "cb.openid" in item]
    if not indexes:
        raise RuntimeError("No existing PingFederate /sp/.../cb.openid callback found in identity-broker.redirectUris; refusing to add an unverified URI.")
    # Replace the existing callback in place. Do not change list length or other redirects.
    redirects[indexes[0]] = new_callback
    # If duplicate PF callbacks exist, update each in place rather than deleting entries.
    for index in indexes[1:]:
        redirects[index] = new_callback
    return new_callback


def assert_same_shape(before, after, path="$" ):
    if type(before) is not type(after):
        raise RuntimeError(f"JSON type changed at {path}: {type(before).__name__} -> {type(after).__name__}")
    if isinstance(before, dict):
        if before.keys() != after.keys():
            raise RuntimeError(f"JSON object keys changed at {path}")
        for key in before:
            assert_same_shape(before[key], after[key], f"{path}.{key}")
    elif isinstance(before, list):
        if len(before) != len(after):
            raise RuntimeError(f"JSON array length changed at {path}: {len(before)} -> {len(after)}")
        for index, (left, right) in enumerate(zip(before, after)):
            assert_same_shape(left, right, f"{path}[{index}]")


def collect_changes(before, after, path="$", changes=None):
    if changes is None:
        changes = []
    if isinstance(before, dict) and isinstance(after, dict):
        for key in before:
            collect_changes(before[key], after[key], f"{path}.{key}", changes)
    elif isinstance(before, list) and isinstance(after, list):
        for index, (left, right) in enumerate(zip(before, after)):
            collect_changes(left, right, f"{path}[{index}]", changes)
    elif before != after:
        changes.append((path, before, after))
    return changes


def validate_no_source_origins(realm: dict, source_origins: dict[str, set[str]]):
    all_text = "\n".join(value for _, value in walk_strings(realm))
    remaining = sorted({origin for origins in source_origins.values() for origin in origins if origin in all_text})
    if remaining:
        raise RuntimeError("Source endpoint origins remain after migration:\n  " + "\n  ".join(remaining))


def main():
    parser = argparse.ArgumentParser(description="Migrate Keycloak realm URLs using routes in the active OpenShift project.")
    parser.add_argument("--input", required=True, help="Original realm JSON")
    parser.add_argument("--output", help="Output JSON (required unless --check-only)")
    parser.add_argument("--check-only", action="store_true", help="Run discovery, migration and validation without writing output")
    args = parser.parse_args()

    source_path = Path(args.input)
    if not source_path.is_file():
        raise RuntimeError(f"Input file not found: {source_path}")
    if not args.check_only and not args.output:
        raise RuntimeError("--output is required unless --check-only is specified.")
    output_path = Path(args.output) if args.output else None
    if output_path and source_path.resolve() == output_path.resolve():
        raise RuntimeError("Input and output paths must be different.")

    with source_path.open(encoding="utf-8") as handle:
        original = json.load(handle)
    if not isinstance(original, dict) or not isinstance(original.get("realm"), str) or not original["realm"]:
        raise RuntimeError("Input must be a Keycloak realm JSON object with a non-empty 'realm' property.")

    source = discover_source_endpoints(original)
    namespace, targets, route_inventory = discover_target_routes()

    print("\nACTIVE OPENSHIFT TARGET")
    print("=" * 72)
    print(f"Namespace: {namespace}")
    print(f"Realm    : {original['realm']}")
    for component in COMPONENTS:
        print(f"{LABELS[component]:22}: {targets.get(component, 'not discovered (not required if absent in source)')}")

    print("\nSOURCE ENDPOINTS FOUND IN INPUT")
    print("=" * 72)
    for component in COMPONENTS:
        print(f"{LABELS[component]}:")
        for endpoint in sorted(source[component]):
            print(f"  {endpoint}")
        if not source[component]:
            print("  (none)")

    mapping: dict[str, str] = {}
    for component in COMPONENTS:
        if source[component] and component not in targets:
            raise RuntimeError(f"Input contains {LABELS[component]} endpoint(s), but no matching destination route was discovered.")
        for old_origin in source[component]:
            new_origin = targets[component]
            if old_origin != new_origin:
                mapping[old_origin] = new_origin

    if not mapping:
        print("\nNo endpoint origins require replacement. The input already matches discovered routes.")
    print("\nORIGIN REPLACEMENTS")
    print("=" * 72)
    for old, new in sorted(mapping.items()):
        print(f"OLD: {old}\nNEW: {new}\n")

    migrated = replace_origins(copy.deepcopy(original), mapping)
    callback = update_broker_callback(migrated, targets["pingfederate_engine"], targets["keycloak"])

    # Ensure only scalar values changed; all JSON keys, types and list lengths remain identical.
    assert_same_shape(original, migrated)
    validate_no_source_origins(migrated, source)
    decoded_issuer = decode_callback_issuer(callback)
    expected_issuer = targets["keycloak"] + "/realms/" + original["realm"]
    if decoded_issuer != expected_issuer:
        raise RuntimeError(f"PF callback issuer mismatch: expected {expected_issuer}; decoded {decoded_issuer}.")

    changes = collect_changes(original, migrated)
    print("\nEXACT JSON VALUE CHANGES")
    print("=" * 72)
    if changes:
        for path, old, new in changes:
            print(f"{path}\n  BEFORE: {old}\n  AFTER : {new}")
    else:
        print("No scalar values changed.")

    print("\nVALIDATION")
    print("=" * 72)
    print("[OK] Input and output JSON structures have identical keys, types and array lengths.")
    print("[OK] Non-endpoint values are preserved; URI arrays are not deduplicated or reordered.")
    print("[OK] Identity-broker callback issuer decodes to the discovered target Keycloak realm.")
    print("[OK] Old source endpoint origins are absent from output text.")

    if args.check_only:
        print("\nCHECK ONLY: no output file was written.")
        return

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(migrated, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    # Re-read the written file and verify JSON syntax and shape once more.
    with output_path.open(encoding="utf-8") as handle:
        written = json.load(handle)
    assert_same_shape(original, written)
    print(f"\nSUCCESS: migrated realm written to {output_path}")
    print(f"Updated identity-broker callback: {callback}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        sys.exit(1)
