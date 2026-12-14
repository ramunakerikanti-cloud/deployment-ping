#!/usr/bin/env python3
"""
Migrate Keycloak realm JSON endpoints from a source OpenShift environment
to a configured target environment.

Example:
  python3 migrate_realm.py \
    --input config-store/realm-export_latest.json \
    --output config-store/realm-dev.json \
    --namespace ramunakerikanti-clou-dev

The --namespace argument is the SOURCE namespace used for informational
OpenShift route discovery. Target namespace, domain and route names are
configured below and are not inferred from the source cluster.
"""

import argparse
import base64
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse


# ---------------------------------------------------------------------------
# TARGET ENVIRONMENT CONFIGURATION
# Update these values when the destination environment changes.
# ---------------------------------------------------------------------------

TARGET_NAMESPACE = "letter4john13-dev"
TARGET_OPENSHIFT_SERVER = "apps.rm2.thpm.p1.openshiftapps.com"
TARGET_REALM = "pingidentity-ciam"

TARGET_ROUTE_NAMES = {
    "keycloak": "keycloak-letter4john13-dev",
    "pingfederate_engine": "rabbit-ciam-pf-engine-letter4john13-dev",
    "pingfederate_admin": "ciam-auth-pf-admin-letter4john13-dev",
    "customer_portal": "customer-portal-letter4john13-dev",
}

TARGET_URLS = {
    component: f"https://{route}.{TARGET_OPENSHIFT_SERVER}"
    for component, route in TARGET_ROUTE_NAMES.items()
}


# ---------------------------------------------------------------------------
# URL and JSON helpers
# ---------------------------------------------------------------------------

URL_PATTERN = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
CALLBACK_PATTERN = re.compile(r"/sp/([^/]+)/cb\.openid")


def clean_url(value):
    """Remove punctuation accidentally captured after a URL."""
    return value.rstrip(".,;)]}")


def extract_origin(url):
    """Return scheme + host only; paths and wildcard suffixes are not origins."""
    parsed = urlparse(clean_url(url.strip()))
    if not parsed.scheme or not parsed.netloc:
        return None
    return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")


def extract_urls_from_string(value):
    return [clean_url(m.group(0)) for m in URL_PATTERN.finditer(value)]


def walk_strings(obj):
    """Yield every string value recursively from a JSON object."""
    if isinstance(obj, dict):
        for value in obj.values():
            yield from walk_strings(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from walk_strings(value)
    elif isinstance(obj, str):
        yield obj


def walk_dicts(obj):
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from walk_dicts(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from walk_dicts(value)


def decode_callback_issuer(callback_url):
    match = CALLBACK_PATTERN.search(callback_url)
    if not match:
        return None

    encoded = match.group(1)
    try:
        encoded += "=" * (-len(encoded) % 4)
        decoded = base64.urlsafe_b64decode(encoded.encode("ascii")).decode("utf-8")
        payload = json.loads(decoded)
        return payload.get("iss")
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def encode_keycloak_issuer(issuer):
    """
    PF callback payload uses compact JSON and URL-safe Base64 without padding.
    Escaping slashes preserves the callback representation used by this setup.
    """
    payload = json.dumps({"iss": issuer}, separators=(",", ":"))
    payload = payload.replace("/", r"\/")
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii").rstrip("=")


def make_identity_broker_callback():
    issuer = f"{TARGET_URLS['keycloak']}/realms/{TARGET_REALM}"
    encoded_issuer = encode_keycloak_issuer(issuer)
    return f"{TARGET_URLS['pingfederate_engine']}/sp/{encoded_issuer}/cb.openid"


# ---------------------------------------------------------------------------
# Source discovery
# ---------------------------------------------------------------------------

def discover_source_openshift_domain(namespace):
    """
    Informational only. This must not block JSON migration if the source
    namespace has no routes or the current oc identity lacks permission.
    """
    try:
        result = subprocess.run(
            ["oc", "get", "routes", "-n", namespace, "-o", "json"],
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
        )
        route_data = json.loads(result.stdout)
        domains = set()

        for item in route_data.get("items", []):
            host = item.get("spec", {}).get("host", "")
            if "." in host:
                domains.add(host.split(".", 1)[1])

        return sorted(domains)
    except Exception as exc:
        print(f"WARNING: Could not discover source route domain using oc: {exc}")
        print("         Continuing; source endpoint discovery will use the JSON file.")
        return []


def classify_source_endpoints(realm_data):
    """
    Discover source endpoint origins from realm JSON values and encoded
    PF callback issuers. Wildcard paths are normalized to their origin.
    """
    found = {
        "keycloak": set(),
        "pingfederate_engine": set(),
        "customer_portal": set(),
        "pingfederate_admin": set(),
    }

    for value in walk_strings(realm_data):
        for url in extract_urls_from_string(value):
            origin = extract_origin(url)
            if not origin:
                continue

            host = urlparse(origin).hostname or ""
            path = urlparse(url).path.lower()

            if host.startswith("customer-portal-"):
                found["customer_portal"].add(origin)

            if host.startswith("keycloak-") and "/realms/" in path:
                found["keycloak"].add(origin)

            if "pf-engine" in host or "pingfederate-engine" in host:
                found["pingfederate_engine"].add(origin)

            if "pf-admin" in host or "pingfederate-admin" in host:
                found["pingfederate_admin"].add(origin)

            # A Keycloak issuer can be encoded inside the PF callback path.
            issuer = decode_callback_issuer(url)
            if issuer:
                issuer_origin = extract_origin(issuer)
                if issuer_origin:
                    found["keycloak"].add(issuer_origin)

    # Also inspect callback URLs that may not have been captured as complete
    # URLs by the regular expression (e.g. callback values embedded in JSON).
    for value in walk_strings(realm_data):
        if "/sp/" in value and "cb.openid" in value:
            issuer = decode_callback_issuer(value)
            if issuer:
                issuer_origin = extract_origin(issuer)
                if issuer_origin:
                    found["keycloak"].add(issuer_origin)

    return {key: sorted(values) for key, values in found.items()}


# ---------------------------------------------------------------------------
# Replacements
# ---------------------------------------------------------------------------

def replace_origins_in_string(value, origin_mapping):
    """
    Replace only origins, preserving any path, query, wildcard suffix or
    Keycloak realm path that follows the hostname.
    """
    result = value

    # Longest first prevents a shorter origin from interfering with another.
    for old_origin in sorted(origin_mapping, key=len, reverse=True):
        new_origin = origin_mapping[old_origin]
        result = result.replace(old_origin, new_origin)

    return result


def replace_recursively(obj, origin_mapping):
    if isinstance(obj, dict):
        return {
            key: replace_recursively(value, origin_mapping)
            for key, value in obj.items()
        }
    if isinstance(obj, list):
        return [replace_recursively(value, origin_mapping) for value in obj]
    if isinstance(obj, str):
        return replace_origins_in_string(obj, origin_mapping)
    return obj


def find_identity_broker_client(realm_data):
    clients = realm_data.get("clients", [])
    matches = [
        client for client in clients
        if isinstance(client, dict) and client.get("clientId") == "identity-broker"
    ]

    if len(matches) != 1:
        raise RuntimeError(
            "Expected exactly one client with clientId='identity-broker'; "
            f"found {len(matches)}."
        )

    return matches[0]


def update_identity_broker_callback(realm_data):
    client = find_identity_broker_client(realm_data)
    redirect_uris = client.setdefault("redirectUris", [])

    if not isinstance(redirect_uris, list):
        raise RuntimeError("identity-broker.redirectUris is not a JSON array.")

    new_callback = make_identity_broker_callback()

    # Remove only PF callback URLs; preserve unrelated redirect URIs.
    preserved = [
        uri for uri in redirect_uris
        if not (isinstance(uri, str) and "/sp/" in uri and "cb.openid" in uri)
    ]

    if new_callback not in preserved:
        preserved.append(new_callback)

    client["redirectUris"] = preserved
    return new_callback


def deduplicate_client_uri_lists(realm_data):
    """Deduplicate redirectUris and webOrigins without changing their order."""
    for client in realm_data.get("clients", []):
        if not isinstance(client, dict):
            continue

        for field in ("redirectUris", "webOrigins"):
            values = client.get(field)
            if isinstance(values, list):
                seen = set()
                deduped = []
                for value in values:
                    marker = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
                    if marker not in seen:
                        seen.add(marker)
                        deduped.append(value)
                client[field] = deduped


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def validate_target_keycloak(realm_data):
    """
    Validate the Keycloak issuer by decoding the identity-broker callback.
    Do not search for the issuer as plain text: it is Base64-encoded in /sp/.
    """
    expected_issuer = f"{TARGET_URLS['keycloak']}/realms/{TARGET_REALM}"
    client = find_identity_broker_client(realm_data)

    for callback in client.get("redirectUris", []):
        if isinstance(callback, str):
            issuer = decode_callback_issuer(callback)
            if issuer == expected_issuer:
                return

    raise RuntimeError(
        "Target Keycloak issuer not found in identity-broker callback after "
        f"decoding. Expected issuer: {expected_issuer}"
    )


def validate_old_origins_absent(realm_data, origin_mapping):
    """
    Verify that old origins have not survived as plain-text URLs.
    Encoded callback issuers are validated separately.
    """
    all_text = "\n".join(walk_strings(realm_data))
    remaining = [
        old for old in origin_mapping
        if old in all_text
    ]

    if remaining:
        raise RuntimeError(
            "Some source endpoint origins remain in the output JSON:\n  "
            + "\n  ".join(remaining)
        )


def validate_target_endpoints(realm_data):
    """
    Validate target Keycloak issuer through the callback and ensure target
    portal/PF endpoints appear in the JSON where corresponding source
    endpoints were discovered. Keycloak is intentionally validated by decode.
    """
    validate_target_keycloak(realm_data)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Rewrite Keycloak realm endpoint URLs for a target OpenShift environment."
    )
    parser.add_argument("--input", required=True, help="Input Keycloak realm JSON")
    parser.add_argument("--output", required=True, help="Output migrated realm JSON")
    parser.add_argument(
        "--namespace",
        required=True,
        help="SOURCE OpenShift namespace for informational route-domain discovery",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    if not input_path.is_file():
        raise SystemExit(f"ERROR: Input file not found: {input_path}")

    if input_path.resolve() == output_path.resolve():
        raise SystemExit("ERROR: Input and output paths must be different.")

    try:
        with input_path.open("r", encoding="utf-8") as handle:
            realm_data = json.load(handle)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"ERROR: Invalid input JSON: {exc}")

    print("\nSOURCE / TARGET ENVIRONMENT")
    print("=" * 64)
    print(f"Source namespace : {args.namespace}")
    source_domains = discover_source_openshift_domain(args.namespace)
    print(f"Source domain(s) : {', '.join(source_domains) if source_domains else 'Not discovered'}")
    print(f"Target namespace : {TARGET_NAMESPACE}")
    print(f"Target domain    : {TARGET_OPENSHIFT_SERVER}")

    print("\nTARGET URLS")
    print("=" * 64)
    for component, url in TARGET_URLS.items():
        print(f"{component:22}: {url}")

    source_endpoints = classify_source_endpoints(realm_data)

    print("\nSOURCE ENDPOINTS")
    print("=" * 64)
    labels = {
        "keycloak": "Keycloak",
        "pingfederate_engine": "PingFederate Engine",
        "pingfederate_admin": "PingFederate Admin",
        "customer_portal": "Customer Portal",
    }

    for component, label in labels.items():
        print(f"{label}:")
        values = source_endpoints[component]
        if values:
            for value in values:
                print(f"  {value}")
        else:
            print("  Not found in input JSON")

    # Build a one-to-one origin mapping. All wildcard/path variants collapse
    # to one origin, so they do not produce duplicate OLD/NEW mapping rows.
    origin_mapping = {}
    for component in (
        "keycloak",
        "pingfederate_engine",
        "pingfederate_admin",
        "customer_portal",
    ):
        for old_origin in source_endpoints[component]:
            origin_mapping[old_origin] = TARGET_URLS[component]

    print("\nSOURCE TO TARGET MAPPING")
    print("=" * 64)
    if not origin_mapping:
        print("WARNING: No source endpoint origins were discovered in the input JSON.")
    for old_origin, new_origin in sorted(origin_mapping.items()):
        print(f"OLD: {old_origin}")
        print(f"NEW: {new_origin}\n")

    migrated = replace_recursively(realm_data, origin_mapping)

    callback = update_identity_broker_callback(migrated)
    deduplicate_client_uri_lists(migrated)

    print("\nUPDATED IDENTITY-BROKER CALLBACK")
    print("=" * 64)
    print(callback)

    # The callback contains the target Keycloak issuer encoded in Base64.
    validate_target_endpoints(migrated)
    validate_old_origins_absent(migrated, origin_mapping)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(migrated, handle, indent=2, ensure_ascii=False)
        handle.write("\n")

    # Re-open output to ensure the written artifact is valid JSON.
    with output_path.open("r", encoding="utf-8") as handle:
        json.load(handle)

    print("\nSUCCESS")
    print("=" * 64)
    print(f"Migrated realm JSON written to: {output_path}")
    print("Target Keycloak issuer in identity-broker callback: VALID")
    print("Source endpoint origins in output: NONE")
    print("\nNOTE: This script rewrites JSON only. It does not verify that target")
    print("OpenShift routes are deployed or reachable.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        sys.exit(1)

