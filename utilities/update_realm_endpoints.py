#!/usr/bin/env python3
"""
Migrate Keycloak realm endpoints using the currently selected OpenShift project.

Discovery rules:
- Keycloak: discover exactly one Keycloak route, unless --keycloak-url is supplied.
- Customer Portal: exclude customer-portal-api routes/services, then consider
  Customer Portal routes. Prefer a route targeting customer-portal-ui.
- PingFederate Engine: construct its hostname from the Helm release, namespace,
  and OpenShift application domain.
- Replace every old Customer Portal origin found in the realm with the one
  discovered Customer Portal route.
- Rebuild the identity-broker OIDC callback using the discovered endpoints.
"""

import argparse
import base64
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse


URL_PATTERN = re.compile(r"""https?://[^\s"'<>#]+""")
PORTAL_API_SERVICE = "customer-portal-api"
PORTAL_UI_SERVICE = "customer-portal-ui"


def run_command(command):
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Command failed: {' '.join(command)}\n"
            f"{result.stderr.strip()}"
        )
    return result.stdout.strip()


def normalize_url(url):
    return url.strip().rstrip("/")


def discover_namespace():
    return run_command(["oc", "project", "-q"])


def discover_openshift_routes(namespace):
    output = run_command([
        "oc", "get", "routes",
        "-n", namespace,
        "-o", "json",
    ])
    route_data = json.loads(output)
    routes = route_data.get("items", [])

    if not routes:
        raise ValueError(
            f"No OpenShift routes found in namespace {namespace}."
        )

    domains = {
        host.split(".", 1)[1]
        for route in routes
        if (host := route.get("spec", {}).get("host", "")) and "." in host
    }

    if len(domains) != 1:
        raise ValueError(
            "Expected one OpenShift application domain, found: "
            + (", ".join(sorted(domains)) if domains else "none")
        )

    return routes, domains.pop()


def discover_keycloak_route(routes):
    matches = [
        route.get("spec", {}).get("host", "")
        for route in routes
        if "keycloak" in route.get("metadata", {}).get("name", "").lower()
        and route.get("spec", {}).get("host")
    ]

    if len(matches) != 1:
        raise ValueError(
            "Expected exactly one Keycloak route; found: "
            + (", ".join(matches) if matches else "none")
        )

    return normalize_url(f"https://{matches[0]}")


def discover_customer_portal_route(routes):
    """
    Exclude customer-portal-api first, then consider Customer Portal routes.

    Prefer the route whose backend service is exactly customer-portal-ui.
    If no such route exists, accept one unambiguous non-API Customer Portal
    route (for example, a route targeting a service named customer-portal).
    """

    candidates = []

    for route in routes:
        metadata = route.get("metadata", {})
        spec = route.get("spec", {})
        route_name = metadata.get("name", "").strip().lower()
        service_name = spec.get("to", {}).get("name", "").strip().lower()
        host = spec.get("host", "").strip()

        if not host:
            continue

        # Exclude API by route name or backend service name.
        if (
            PORTAL_API_SERVICE in route_name
            or service_name == PORTAL_API_SERVICE
            or service_name.startswith(PORTAL_API_SERVICE + "-")
        ):
            continue

        # Consider remaining routes that identify as Customer Portal.
        if (
            "customer-portal" in route_name
            or "customer-portal" in service_name
        ):
            candidates.append({
                "route": route_name,
                "service": service_name,
                "host": host,
                "is_ui": service_name == PORTAL_UI_SERVICE,
            })

    ui_candidates = [item for item in candidates if item["is_ui"]]

    # Explicit UI backend takes precedence over generic Customer Portal routes.
    if ui_candidates:
        candidates = ui_candidates

    if len(candidates) != 1:
        details = [
            (
                f"route={item['route'] or '<unnamed>'}, "
                f"service={item['service'] or '<unnamed>'}, "
                f"host={item['host']}"
            )
            for item in candidates
        ]
        raise ValueError(
            "Expected exactly one eligible Customer Portal route after "
            "excluding customer-portal-api. Found: "
            + ("; ".join(details) if details else "none")
        )

    selected = candidates[0]
    portal_url = normalize_url(f"https://{selected['host']}")

    print("\nCUSTOMER PORTAL ROUTE DISCOVERY")
    print("----------------------------------")
    print("Selected route  :", selected["route"])
    print("Backend service :", selected["service"] or "<not specified>")
    print("Excluded API    :", PORTAL_API_SERVICE)
    print("Selected URL    :", portal_url)

    return portal_url


def extract_urls(data):
    urls = set()

    if isinstance(data, dict):
        for value in data.values():
            urls.update(extract_urls(value))
    elif isinstance(data, list):
        for value in data:
            urls.update(extract_urls(value))
    elif isinstance(data, str):
        for match in URL_PATTERN.findall(data):
            urls.add(match.rstrip(".,;)]}"))

    return urls


def extract_base(url):
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return None
    return normalize_url(f"{parsed.scheme}://{parsed.netloc}")


def decode_issuer_from_callback(callback_url):
    match = re.search(r"/sp/([^/]+)/cb\.openid", callback_url)
    if not match:
        return None

    encoded = match.group(1)

    try:
        padding = "=" * (-len(encoded) % 4)
        decoded = base64.urlsafe_b64decode(
            encoded + padding
        ).decode("utf-8")
        return json.loads(decoded).get("iss")
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def extract_keycloak_base(issuer):
    if not issuer:
        return None

    parsed = urlparse(issuer)
    if not parsed.scheme or not parsed.netloc:
        return None
    if "/realms/" not in parsed.path:
        return None

    context_path = parsed.path.split("/realms/")[0]
    return normalize_url(
        f"{parsed.scheme}://{parsed.netloc}{context_path}"
    )


def discover_old_endpoints(realm):
    urls = extract_urls(realm)
    keycloak_urls = set()
    pf_engine_urls = set()
    portal_urls = set()

    for url in urls:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        path = parsed.path or ""

        if host.startswith("customer-portal-"):
            base = extract_base(url)
            if base:
                portal_urls.add(base)

        if "/realms/" in path and (
            "keycloak" in host or "openshiftapps.com" in host
        ):
            context_path = path.split("/realms/")[0]
            keycloak_urls.add(
                normalize_url(
                    f"{parsed.scheme}://{parsed.netloc}{context_path}"
                )
            )

        if re.search(r"/sp/[^/]+/cb\.openid$", path):
            base = extract_base(url)
            if base:
                pf_engine_urls.add(base)

            issuer = decode_issuer_from_callback(url)
            issuer_base = extract_keycloak_base(issuer)
            if issuer_base:
                keycloak_urls.add(issuer_base)

        if "pingfederate-engine" in host:
            base = extract_base(url)
            if base:
                pf_engine_urls.add(base)

    def require_single(name, values):
        if not values:
            raise ValueError(f"Unable to discover old {name} endpoint.")
        if len(values) > 1:
            raise ValueError(
                f"Multiple old {name} endpoints detected: "
                + ", ".join(sorted(values))
            )
        return next(iter(values))

    return (
        require_single("Keycloak", keycloak_urls),
        require_single("PingFederate", pf_engine_urls),
        portal_urls,
    )


def encode_keycloak_issuer(issuer):
    issuer_json = json.dumps(
        {"iss": issuer},
        separators=(",", ":"),
    ).replace("/", r"\/")

    encoded = base64.urlsafe_b64encode(
        issuer_json.encode("utf-8")
    ).decode("utf-8")

    return encoded.rstrip("=")


def replace_endpoints(data, replacements):
    if isinstance(data, dict):
        return {
            key: replace_endpoints(value, replacements)
            for key, value in data.items()
        }

    if isinstance(data, list):
        return [
            replace_endpoints(item, replacements)
            for item in data
        ]

    if isinstance(data, str):
        for old, new in replacements.items():
            if old:
                data = data.replace(old, new)
        return data

    return data


def update_identity_broker(realm, keycloak_url, pf_engine_url):
    realm_name = realm.get("realm")
    if not realm_name:
        raise ValueError("Realm name is missing.")

    issuer = f"{keycloak_url}/realms/{realm_name}"
    callback_uri = (
        f"{pf_engine_url}/sp/"
        f"{encode_keycloak_issuer(issuer)}/cb.openid"
    )

    brokers = [
        client for client in realm.get("clients", [])
        if client.get("clientId") == "identity-broker"
    ]

    if len(brokers) != 1:
        raise ValueError(
            f"Expected one identity-broker; found {len(brokers)}."
        )

    broker = brokers[0]
    updated_uris = []
    callback_replaced = False

    for uri in broker.get("redirectUris", []):
        if "/sp/" in uri and uri.endswith("/cb.openid"):
            if not callback_replaced:
                updated_uris.append(callback_uri)
                callback_replaced = True
        else:
            updated_uris.append(uri)

    if not callback_replaced:
        updated_uris.append(callback_uri)

    broker["redirectUris"] = list(dict.fromkeys(updated_uris))

    print("\nUpdated identity-broker callback:")
    print(callback_uri)


def update_client_uri_lists(realm):
    for client in realm.get("clients", []):
        for field in ("redirectUris", "webOrigins"):
            if isinstance(client.get(field), list):
                client[field] = list(dict.fromkeys(client[field]))


def main():
    parser = argparse.ArgumentParser(
        description="Automatically migrate Keycloak realm endpoints."
    )
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument(
        "--namespace",
        help="Optional. Defaults to the current oc project.",
    )
    parser.add_argument(
        "--helm-release",
        required=True,
        help="PingFederate Helm release name.",
    )
    parser.add_argument(
        "--keycloak-url",
        help="Optional. Defaults to the discovered Keycloak route.",
    )
    parser.add_argument(
        "--pf-engine-host-template",
        default="{helm_release}-pf-engine-{namespace}",
        help="PF Engine route hostname template.",
    )

    args = parser.parse_args()
    input_file = Path(args.input)
    output_file = Path(args.output)

    if not input_file.is_file():
        raise FileNotFoundError(input_file)

    namespace = args.namespace or discover_namespace()
    routes, openshift_domain = discover_openshift_routes(namespace)

    keycloak_url = (
        normalize_url(args.keycloak_url)
        if args.keycloak_url
        else discover_keycloak_route(routes)
    )

    portal_url = discover_customer_portal_route(routes)

    pf_host = args.pf_engine_host_template.format(
        namespace=namespace,
        helm_release=args.helm_release,
    )
    pf_engine_url = f"https://{pf_host}.{openshift_domain}"

    with input_file.open("r", encoding="utf-8") as file:
        realm = json.load(file)

    old_keycloak, old_pf, old_portals = discover_old_endpoints(realm)

    print("\nDISCOVERED OPENSHIFT CONFIGURATION")
    print("----------------------------------")
    print("Namespace        :", namespace)
    print("OpenShift domain :", openshift_domain)
    print("Keycloak         :", keycloak_url)
    print("PingFederate     :", pf_engine_url)
    print("Customer Portal  :", portal_url)

    print("\nOLD ENDPOINTS")
    print("----------------------------------")
    print("Keycloak         :", old_keycloak)
    print("PingFederate     :", old_pf)
    for old_portal in sorted(old_portals):
        print("Old Portal       :", old_portal)

    replacements = {
        old_keycloak: keycloak_url,
        old_pf: pf_engine_url,
    }
    for old_portal in old_portals:
        replacements[old_portal] = portal_url

    print("\nENDPOINT REPLACEMENTS")
    print("----------------------------------")
    for old, new in replacements.items():
        print(f"{old}  -->  {new}")

    realm = replace_endpoints(realm, replacements)

    update_identity_broker(
        realm,
        keycloak_url,
        pf_engine_url,
    )
    update_client_uri_lists(realm)

    serialized = json.dumps(
        realm,
        indent=2,
        ensure_ascii=False,
    )
    # Parse the serialized output before writing it.
    validated_realm = json.loads(serialized)

    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(serialized + "\n", encoding="utf-8")

    # Confirm that the old portal origins are no longer present anywhere
    # in the generated JSON text (including embedded string values).
    remaining_text = output_file.read_text(encoding="utf-8")
    remaining_old_portals = [
        old for old in old_portals if old in remaining_text
    ]
    if remaining_old_portals:
        raise ValueError(
            "Old Customer Portal endpoints remain in output: "
            + ", ".join(remaining_old_portals)
        )

    print("\n===================================")
    print("REALM MIGRATION COMPLETED")
    print("===================================")
    print("Input :", input_file)
    print("Output:", output_file)
    print("Old portal endpoints replaced:", len(old_portals))
    print("Selected portal URL:", portal_url)
    print("Validated realm:", validated_realm.get("realm"))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        raise SystemExit(f"\nERROR: {error}")

