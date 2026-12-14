
#!/usr/bin/env python3

import argparse
import base64
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse


URL_PATTERN = re.compile(r"""https?://[^\s"'<>#]+""")


def run_command(command):
    result = subprocess.run(
        command,
        capture_output=True,
        text=True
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
        "-o", "json"
    ])

    routes = json.loads(output)

    hosts = {}

    for route in routes.get("items", []):
        name = route.get("metadata", {}).get("name", "")
        host = route.get("spec", {}).get("host", "")

        if host:
            hosts[name] = host

    if not hosts:
        raise ValueError(
            f"No OpenShift routes found in namespace {namespace}."
        )

    domains = {
        host.split(".", 1)[1]
        for host in hosts.values()
        if "." in host
    }

    if len(domains) != 1:
        raise ValueError(
            "Expected one OpenShift application domain, found: "
            + ", ".join(sorted(domains))
        )

    return hosts, domains.pop()


def discover_keycloak_route(routes):
    matches = [
        host for name, host in routes.items()
        if "keycloak" in name.lower()
    ]

    if len(matches) != 1:
        raise ValueError(
            "Expected exactly one Keycloak route; found: "
            + ", ".join(matches)
        )

    return f"https://{matches[0]}"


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

    return normalize_url(
        f"{parsed.scheme}://{parsed.netloc}"
    )


def decode_issuer_from_callback(callback_url):
    match = re.search(
        r"/sp/([^/]+)/cb\.openid",
        callback_url
    )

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


def discover_endpoints(realm):
    urls = extract_urls(realm)

    keycloak_urls = set()
    pf_engine_urls = set()
    portal_urls = set()

    for url in urls:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        path = parsed.path or ""

        if host.startswith("customer-portal-"):
            portal_urls.add(extract_base(url))

        if "/realms/" in path:
            if (
                "keycloak" in host
                or "openshiftapps.com" in host
            ):
                context_path = path.split("/realms/")[0]

                keycloak_urls.add(
                    normalize_url(
                        f"{parsed.scheme}://{parsed.netloc}{context_path}"
                    )
                )

        if re.search(r"/sp/[^/]+/cb\.openid$", path):
            pf_engine_urls.add(extract_base(url))

            issuer = decode_issuer_from_callback(url)
            issuer_base = extract_keycloak_base(issuer)

            if issuer_base:
                keycloak_urls.add(issuer_base)

        if "pingfederate-engine" in host:
            pf_engine_urls.add(extract_base(url))

    def require_single(name, values, required=True):
        if not values and required:
            raise ValueError(
                f"Unable to discover old {name} endpoint."
            )

        if len(values) > 1:
            raise ValueError(
                f"Multiple old {name} endpoints detected: "
                + ", ".join(sorted(values))
            )

        return next(iter(values)) if values else None

    return (
        require_single("Keycloak", keycloak_urls),
        require_single("PingFederate", pf_engine_urls),
        require_single("Customer Portal", portal_urls, False)
    )


def encode_keycloak_issuer(issuer):
    issuer_json = json.dumps(
        {"iss": issuer},
        separators=(",", ":")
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
                client[field] = list(
                    dict.fromkeys(client[field])
                )


def main():
    parser = argparse.ArgumentParser(
        description="Automatically migrate Keycloak realm endpoints."
    )

    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)

    parser.add_argument(
        "--namespace",
        help="Optional. Defaults to current oc project."
    )

    parser.add_argument(
        "--helm-release",
        required=True,
        help="PingFederate Helm release name."
    )

    parser.add_argument(
        "--keycloak-url",
        help="Optional. Defaults to discovered Keycloak route."
    )

    parser.add_argument(
        "--portal-host-template",
        default="customer-portal-{namespace}"
    )

    parser.add_argument(
        "--pf-engine-host-template",
        default="{helm_release}-pf-engine-{namespace}"
    )

    args = parser.parse_args()

    input_file = Path(args.input)
    output_file = Path(args.output)

    if not input_file.is_file():
        raise FileNotFoundError(input_file)

    # Discover OpenShift deployment details.
    namespace = args.namespace or discover_namespace()

    routes, openshift_server = discover_openshift_routes(namespace)

    keycloak_url = (
        normalize_url(args.keycloak_url)
        if args.keycloak_url
        else discover_keycloak_route(routes)
    )

    portal_host = args.portal_host_template.format(
        namespace=namespace,
        helm_release=args.helm_release
    )

    pf_host = args.pf_engine_host_template.format(
        namespace=namespace,
        helm_release=args.helm_release
    )

    portal_url = f"https://{portal_host}.{openshift_server}"
    pf_engine_url = f"https://{pf_host}.{openshift_server}"

    # Load source realm.
    with input_file.open("r", encoding="utf-8") as file:
        realm = json.load(file)

    old_keycloak, old_pf, old_portal = discover_endpoints(realm)

    print("\nDISCOVERED OPENSHIFT CONFIGURATION")
    print("----------------------------------")
    print("Namespace       :", namespace)
    print("OpenShift domain:", openshift_server)
    print("Keycloak        :", keycloak_url)
    print("Helm release    :", args.helm_release)
    print("Portal          :", portal_url)
    print("PF Engine       :", pf_engine_url)

    print("\nOLD ENDPOINTS")
    print("----------------------------------")
    print("Keycloak :", old_keycloak)
    print("PF Engine:", old_pf)
    print("Portal   :", old_portal)

    replacements = {
        old_keycloak: keycloak_url,
        old_pf: pf_engine_url
    }

    if old_portal:
        replacements[old_portal] = portal_url

    # Replace old endpoints throughout JSON, including
    # webOrigins and concatenated post-logout URI strings.
    realm = replace_endpoints(realm, replacements)

    # Rebuild the PingFederate OIDC callback.
    update_identity_broker(
        realm,
        keycloak_url,
        pf_engine_url
    )

    update_client_uri_lists(realm)

    # Validate JSON.
    serialized = json.dumps(
        realm,
        indent=2,
        ensure_ascii=False
    )

    json.loads(serialized)

    output_file.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    output_file.write_text(
        serialized + "\n",
        encoding="utf-8"
    )

    print("\n===================================")
    print("REALM MIGRATION COMPLETED")
    print("===================================")
    print("Input :", input_file)
    print("Output:", output_file)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        raise SystemExit(f"\nERROR: {error}")

