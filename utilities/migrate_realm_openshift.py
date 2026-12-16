
#!/usr/bin/env python3
"""
Migrate Keycloak realm URLs from a source environment to the routes
discovered from the currently selected OpenShift project.

Supports variable PingFederate Helm release names:
  {helm-release}-pf-engine-{namespace}.apps.{cluster-domain}

Destination URLs are discovered dynamically using the active oc context.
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

PF_ENGINE_RE = re.compile(
    r"^(?P<release>.+)-pf-engine-(?P<namespace>[^.]+)$",
    re.I,
)

PF_ADMIN_RE = re.compile(
    r"^(?P<release>.+)-pf-admin-(?P<namespace>[^.]+)$",
    re.I,
)

COMPONENTS = (
    "keycloak",
    "pingfederate_engine",
    "pingfederate_admin",
    "customer_portal",
)

LABELS = {
    "keycloak": "Keycloak",
    "pingfederate_engine": "PingFederate Engine",
    "pingfederate_admin": "PingFederate Admin",
    "customer_portal": "Customer Portal",
}


def run_oc(args):
    p = subprocess.run(
        ["oc", *args],
        text=True,
        capture_output=True,
        timeout=30,
    )

    if p.returncode:
        raise RuntimeError(
            f"oc {' '.join(args)} failed: "
            f"{(p.stderr or p.stdout).strip()}"
        )

    return p.stdout


def walk_strings(obj):
    if isinstance(obj, dict):
        for value in obj.values():
            yield from walk_strings(value)

    elif isinstance(obj, list):
        for value in obj:
            yield from walk_strings(value)

    elif isinstance(obj, str):
        yield obj


def clean_url(value):
    return value.rstrip(".,;)]}")


def origin(url):
    parsed = urlparse(clean_url(url.strip()))

    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"

    return None


def decode_issuer(callback):
    match = CALLBACK_RE.search(callback)

    if not match:
        return None

    token = match.group(1)

    try:
        token += "=" * (-len(token) % 4)

        payload = json.loads(
            base64.urlsafe_b64decode(token).decode("utf-8")
        )

        return payload.get("iss")

    except Exception:
        return None


def encode_issuer(issuer):
    raw = json.dumps(
        {"iss": issuer},
        separators=(",", ":"),
    ).replace("/", r"\/")

    return (
        base64.urlsafe_b64encode(raw.encode())
        .decode()
        .rstrip("=")
    )


def classify_host(host, path=""):
    h = (host or "").lower()
    p = (path or "").lower()

    # Do not mistake public Keycloak documentation URLs for
    # environment-specific Keycloak routes.
    if h == "www.keycloak.org" or h.endswith(".keycloak.org"):
        return None

    if "/realms/" in p or (
        "keycloak" in h and "keycloak.org" not in h
    ):
        return "keycloak"

    if (
        "pf-admin" in h
        or "pingfederate-admin" in h
        or "pfadmin" in h
    ):
        return "pingfederate_admin"

    if (
        "pf-engine" in h
        or "pingfederate-engine" in h
        or "pingfederate" in h
    ):
        return "pingfederate_engine"

    if "customer-portal" in h or "customerportal" in h:
        return "customer_portal"

    return None


def discover_source(realm):
    found = {key: set() for key in COMPONENTS}
    hosts = set()

    for value in walk_strings(realm):

        for match in URL_RE.finditer(value):

            url = clean_url(match.group(0))
            parsed = urlparse(url)
            url_origin = origin(url)

            if not url_origin:
                continue

            kind = classify_host(parsed.hostname, parsed.path)

            if kind:
                found[kind].add(url_origin)
                hosts.add(parsed.hostname or "")

            # Decode the Keycloak issuer embedded in PF callbacks.
            issuer = decode_issuer(url)

            if issuer:
                issuer_origin = origin(issuer)
                issuer_parsed = urlparse(issuer)

                if issuer_origin:
                    found["keycloak"].add(issuer_origin)
                    hosts.add(issuer_parsed.hostname or "")

        # Handle callbacks embedded in strings.
        if "/sp/" in value and "cb.openid" in value:

            issuer = decode_issuer(value)

            if issuer and origin(issuer):
                found["keycloak"].add(origin(issuer))
                hosts.add(urlparse(issuer).hostname or "")

    # Discover source cluster domains only from environment hosts.
    domains = sorted({
        host.split(".", 1)[1]
        for host in hosts
        if "." in host
    })

    suffixes = []
    helm_releases = set()

    fixed_prefixes = (
        "keycloak-",
        "customer-portal-",
        "pingfederate-engine-",
        "pingfederate-admin-",
        "ciam-auth-pf-engine-",
        "ciam-auth-pf-admin-",
    )

    for host in hosts:

        first = host.split(".", 1)[0]

        # Existing fixed route naming conventions.
        for prefix in fixed_prefixes:

            if first.startswith(prefix) and len(first) > len(prefix):
                suffixes.append(first[len(prefix):])
                break

        # Variable Helm release:
        # {release}-pf-engine-{namespace}
        engine_match = PF_ENGINE_RE.match(first)

        if engine_match:
            helm_releases.add(engine_match.group("release"))
            suffixes.append(engine_match.group("namespace"))

        # Variable Helm release for PF Admin, if present.
        admin_match = PF_ADMIN_RE.match(first)

        if admin_match:
            helm_releases.add(admin_match.group("release"))
            suffixes.append(admin_match.group("namespace"))

    source_ns = None

    if suffixes:
        source_ns = max(
            set(suffixes),
            key=suffixes.count,
        )

    if len(helm_releases) > 1:
        raise RuntimeError(
            "Multiple source PingFederate Helm releases detected: "
            + ", ".join(sorted(helm_releases))
        )

    source_pf_release = (
        next(iter(helm_releases))
        if helm_releases
        else None
    )

    return (
        {key: sorted(value) for key, value in found.items()},
        source_ns,
        domains,
        source_pf_release,
    )


def keycloak_route_matches(selector, route_name, host):
    """
    Match --keycloak-route against an OpenShift route name or HTTPS URL.
    URL matching is by hostname, so an optional trailing slash is harmless.
    """
    if not selector:
        return False

    selector = selector.strip()
    if not selector:
        return False

    parsed = urlparse(selector if "://" in selector else "")
    if parsed.scheme or parsed.netloc:
        if parsed.scheme.lower() != "https" or not parsed.hostname:
            raise RuntimeError(
                "--keycloak-route URL must be a valid HTTPS URL, "
                f"for example https://{host}; received: {selector}"
            )
        return parsed.hostname.lower() == (host or "").lower()

    return selector.lower() == (route_name or "").lower()


def discover_target(keycloak_route=None):
    namespace = run_oc(["project", "-q"]).strip()

    if not namespace:
        raise RuntimeError(
            "Could not determine active OpenShift project."
        )

    data = json.loads(
        run_oc([
            "get",
            "routes",
            "-n",
            namespace,
            "-o",
            "json",
        ])
    )

    routes = data.get("items", [])
    found = {key: [] for key in COMPONENTS}
    selected_keycloak_matches = []

    for route in routes:

        spec = route.get("spec", {})
        host = spec.get("host")

        if not host:
            continue

        metadata = route.get("metadata", {})
        name = metadata.get("name", "")

        labels = metadata.get("labels", {}) or {}
        annotations = metadata.get("annotations", {}) or {}

        haystack = " ".join([
            name,
            host,
            *[str(value) for value in labels.values()],
            *[str(value) for value in annotations.values()],
        ]).lower()

        kind = classify_host(haystack)

        route_record = (
            f"https://{host}",
            name,
            host,
        )

        if kind:
            found[kind].append(route_record)

        # Explicit selection may identify a Keycloak route whose name/host
        # does not contain the word "keycloak" (for example, an internal
        # demo service route).
        if keycloak_route and keycloak_route_matches(
            keycloak_route, name, host
        ):
            selected_keycloak_matches.append(route_record)

    
    targets = {}

    if keycloak_route:
        if len(selected_keycloak_matches) != 1:
            available = ", ".join(
                f"{name} (https://{host})"
                for _, name, host in (
                    selected_keycloak_matches
                    if selected_keycloak_matches
                    else [
                        (f"https://{item.get('spec', {}).get('host', '')}",
                         item.get("metadata", {}).get("name", ""),
                         item.get("spec", {}).get("host", ""))
                        for item in routes
                        if item.get("spec", {}).get("host")
                    ]
                )
            )
            if not selected_keycloak_matches:
                raise RuntimeError(
                    f"Keycloak route '{keycloak_route}' was not found "
                    f"in namespace {namespace}. Check the route name or "
                    "HTTPS hostname with: oc get routes -n "
                    f"{namespace}"
                )
            raise RuntimeError(
                f"Keycloak route selector '{keycloak_route}' matched "
                f"{len(selected_keycloak_matches)} routes: {available}"
            )

        targets["keycloak"] = selected_keycloak_matches[0][0]

    for kind, matches in found.items():
        if kind == "keycloak" and keycloak_route:
            continue

        if not matches:
            continue

        if kind == "customer_portal":
            # Prefer the exact frontend route.
            preferred = [
                match for match in matches
                if match[1].lower() == "customer-portal"
            ]

        elif kind == "pingfederate_engine":
            preferred = [
                match for match in matches
                if "pf-engine" in match[1].lower()
            ]

        elif kind == "pingfederate_admin":
            preferred = [
                match for match in matches
                if "pf-admin" in match[1].lower()
            ]

        else:
            preferred = [
                match for match in matches
                if match[1].lower() == kind.replace("_", "-")
            ]

        if len(preferred) == 1:
            targets[kind] = preferred[0][0]

        elif len(matches) == 1:
            targets[kind] = matches[0][0]

        else:
            detail = ", ".join(
                f"{name} ({host})"
                for _, name, host in matches
            )

            hint = (
                " Use --keycloak-route with the intended route name "
                "or full HTTPS URL."
                if kind == "keycloak"
                else ""
            )
            raise RuntimeError(
                f"Multiple destination routes match "
                f"{LABELS[kind]}: {detail}.{hint}"
            )


    if "keycloak" not in targets:
        raise RuntimeError(
            "Destination Keycloak route was not found."
        )

    if "pingfederate_engine" not in targets:
        raise RuntimeError(
            "Destination PingFederate Engine route was not found."
        )

    domains = sorted({
        urlparse(url).hostname.split(".", 1)[1]
        for url in targets.values()
        if urlparse(url).hostname
        and "." in urlparse(url).hostname
    })

    try:
        api_server = run_oc([
            "whoami",
            "--show-server",
        ]).strip()

    except Exception:
        api_server = "Unavailable"

    return (
        namespace,
        api_server,
        domains,
        targets,
        found,
    )


def replace_origins(obj, mapping):

    if isinstance(obj, dict):
        return {
            key: replace_origins(value, mapping)
            for key, value in obj.items()
        }

    if isinstance(obj, list):
        return [
            replace_origins(value, mapping)
            for value in obj
        ]

    if isinstance(obj, str):

        result = obj

        for old in sorted(mapping, key=len, reverse=True):
            result = result.replace(old, mapping[old])

        return result

    return obj


def find_broker(realm):

    matches = [
        client
        for client in realm.get("clients", [])
        if isinstance(client, dict)
        and client.get("clientId") == "identity-broker"
    ]

    if len(matches) != 1:
        raise RuntimeError(
            "Expected exactly one identity-broker client; "
            f"found {len(matches)}."
        )

    return matches[0]


def main():

    parser = argparse.ArgumentParser(
        description=(
            "Migrate Keycloak realm URLs to the active "
            "OpenShift environment."
        )
    )

    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument(
        "--keycloak-route",
        help=(
            "Explicit destination Keycloak OpenShift route name or "
            "full HTTPS URL. Use this when multiple Keycloak instances "
            "are running in the active namespace."
        ),
    )

    args = parser.parse_args()

    src = Path(args.input)
    dst = Path(args.output)

    if not src.is_file():
        raise RuntimeError(f"Input file not found: {src}")

    if src.resolve() == dst.resolve():
        raise RuntimeError(
            "Input and output paths must be different."
        )

    with src.open(encoding="utf-8") as file:
        realm = json.load(file)

    realm_name = realm.get("realm")

    if not isinstance(realm_name, str) or not realm_name:
        raise RuntimeError(
            "Input JSON does not contain a valid realm name."
        )

    (
        source,
        source_ns,
        source_domains,
        source_pf_release,
    ) = discover_source(realm)

    (
        target_ns,
        target_api_server,
        target_domains,
        targets,
        route_inventory,
    ) = discover_target(args.keycloak_route)

    print("\nSOURCE / TARGET ENVIRONMENT")
    print("=" * 64)

    print(f"Source namespace       : {source_ns or 'Not identified'}")
    print(f"Source PF Helm release : {source_pf_release or 'Not identified'}")
    print(f"Source domain(s)       : {', '.join(source_domains) or 'Not found'}")
    print(f"Target namespace       : {target_ns}")
    print(f"Target API server      : {target_api_server}")
    print(f"Target domain(s)       : {', '.join(target_domains) or 'Not found'}")
    print(f"Realm                  : {realm_name}")
    if args.keycloak_route:
        print(f"Keycloak route input   : {args.keycloak_route}")

    print("\nDESTINATION ROUTES")
    print("=" * 64)

    for kind in COMPONENTS:
        print(
            f"{LABELS[kind]:24}: "
            f"{targets.get(kind, 'Not found')}"
        )

    # Build source-to-target origin mapping.
    mapping = {}

    for kind in COMPONENTS:

        old_values = source[kind]

        if old_values and kind not in targets:
            raise RuntimeError(
                f"Source {LABELS[kind]} URL exists, but "
                f"no destination route was found in "
                f"namespace {target_ns}."
            )

        for old in old_values:
            mapping[old] = targets[kind]

    if not mapping:
        raise RuntimeError(
            "No source endpoint origins were identified. "
            "Refusing to write an unchanged realm."
        )

    print("\nSOURCE TO TARGET MAPPING")
    print("=" * 64)

    for old, new in sorted(mapping.items()):
        print(f"OLD: {old}")
        print(f"NEW: {new}\n")

    migrated = replace_origins(realm, mapping)

    # Rebuild PingFederate identity-broker callback.
    broker = find_broker(migrated)

    expected_issuer = (
        targets["keycloak"]
        + "/realms/"
        + realm_name
    )

    callback = (
        targets["pingfederate_engine"]
        + "/sp/"
        + encode_issuer(expected_issuer)
        + "/cb.openid"
    )

    redirects = broker.setdefault("redirectUris", [])

    if not isinstance(redirects, list):
        raise RuntimeError(
            "identity-broker.redirectUris must be a JSON array."
        )

    redirects = [
        value
        for value in redirects
        if not (
            isinstance(value, str)
            and "/sp/" in value
            and "cb.openid" in value
        )
    ]

    redirects.append(callback)
    broker["redirectUris"] = redirects

    # Remove duplicate redirect URIs and web origins.
    for client in migrated.get("clients", []):

        if not isinstance(client, dict):
            continue

        for field in ("redirectUris", "webOrigins"):

            values = client.get(field)

            if isinstance(values, list):

                seen = set()
                unique = []

                for value in values:

                    key = (
                        value
                        if isinstance(value, str)
                        else json.dumps(value, sort_keys=True)
                    )

                    if key not in seen:
                        seen.add(key)
                        unique.append(value)

                client[field] = unique

    # Validate callback issuer.
    decoded = decode_issuer(callback)

    if decoded != expected_issuer:
        raise RuntimeError(
            "Generated callback issuer validation failed. "
            f"Expected {expected_issuer}; decoded {decoded}."
        )

    # Verify that source origins were replaced.
    # Verify that changed source origins were replaced.
    # If source and target origins are identical, they are not stale.
    all_text = "\n".join(walk_strings(migrated))

    stale_origins = {
        old
        for old, new in mapping.items()
        if old != new
    }

    remaining = [
        old
        for old in stale_origins
        if old in all_text
    ]

    if remaining:
        raise RuntimeError(
             "Old source origins remain after replacement:\n"
              + "\n".join(remaining)
    )

    print("Source-origin validation: PASSED")
    dst.parent.mkdir(parents=True, exist_ok=True)

    with dst.open("w", encoding="utf-8") as file:
        json.dump(
            migrated,
            file,
            indent=2,
            ensure_ascii=False,
        )
        file.write("\n")

    # Confirm output is valid JSON.
    with dst.open(encoding="utf-8") as file:
        json.load(file)

    print("\nUPDATED IDENTITY-BROKER CALLBACK")
    print("=" * 64)
    print(callback)

    print("\nSUCCESS")
    print("=" * 64)
    print(f"Output file              : {dst}")
    print(f"Target namespace         : {target_ns}")
    print(f"Target PF Engine         : {targets['pingfederate_engine']}")
    print("Callback issuer          : VALID")
    print("Old source origins       : NONE")


if __name__ == "__main__":

    try:
        main()

    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        sys.exit(1)

