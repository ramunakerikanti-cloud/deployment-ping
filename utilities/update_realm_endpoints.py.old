
#!/usr/bin/env python3

import argparse
import base64
import json
import re
from pathlib import Path
from urllib.parse import urlparse


URL_PATTERN = re.compile(r"https?://[^\s\"'<>]+")


def normalize_url(url):
    return url.rstrip("/")


def extract_urls(data):
    """Recursively extract URLs from all JSON string values."""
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


def decode_issuer_from_callback(callback_url):
    """
    Extract and decode the issuer embedded in a PingFederate
    OIDC callback URI:

    https://PF_ENGINE/sp/<base64-issuer-json>/cb.openid
    """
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

        issuer_data = json.loads(decoded)

        return issuer_data.get("iss")

    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def extract_keycloak_base(issuer):
    """Convert Keycloak issuer URL into its base URL."""
    if not issuer:
        return None

    match = re.match(
        r"^(https?://[^/]+(?:/[^/]+)*?)/realms/[^/]+/?$",
        issuer
    )

    if match:
        return normalize_url(match.group(1))

    return None



def discover_endpoints(realm):
    """
    Discover actual Keycloak and PingFederate endpoints.

    Ignore documentation URLs such as www.keycloak.org.
    Prefer Keycloak issuer URLs and PingFederate OIDC callbacks.
    """

    urls = extract_urls(realm)

    keycloak_urls = set()
    pf_engine_urls = set()

    for url in urls:

        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        path = parsed.path or ""

        # Detect Keycloak realm issuer URLs only.
        if "/realms/" in path:

            if (
                "keycloak" in host
                or "openshiftapps.com" in host
            ):
                base = normalize_url(
                    f"{parsed.scheme}://{parsed.netloc}"
                )

                # Preserve Keycloak context path if present.
                realm_path = path.split("/realms/")[0]

                if realm_path:
                    base += realm_path

                keycloak_urls.add(base)

        # Detect PingFederate OIDC callback URLs.
        if re.search(
            r"/sp/[^/]+/cb\.openid$",
            path
        ):

            pf_base = normalize_url(
                f"{parsed.scheme}://{parsed.netloc}"
            )

            pf_engine_urls.add(pf_base)

            # Extract Keycloak issuer from encoded callback.
            issuer = decode_issuer_from_callback(url)

            issuer_base = extract_keycloak_base(issuer)

            if issuer_base:
                keycloak_urls.add(issuer_base)

        # Detect PingFederate engine hostnames.
        if "pingfederate-engine" in host:

            pf_engine_urls.add(
                normalize_url(
                    f"{parsed.scheme}://{parsed.netloc}"
                )
            )

    if not keycloak_urls:
        raise ValueError(
            "Unable to discover Keycloak deployment endpoint."
        )

    if not pf_engine_urls:
        raise ValueError(
            "Unable to discover PingFederate engine endpoint."
        )

    if len(keycloak_urls) != 1:
        raise ValueError(
            "Multiple Keycloak deployment endpoints detected: "
            + ", ".join(sorted(keycloak_urls))
        )

    if len(pf_engine_urls) != 1:
        raise ValueError(
            "Multiple PingFederate engine endpoints detected: "
            + ", ".join(sorted(pf_engine_urls))
        )

    return (
        next(iter(keycloak_urls)),
        next(iter(pf_engine_urls))
    )

def encode_keycloak_issuer(issuer):
    """Generate the URL-safe encoded issuer JSON."""
    issuer_json = json.dumps(
        {"iss": issuer},
        separators=(",", ":")
    )

    # Preserve escaped-slash formatting.
    issuer_json = issuer_json.replace("/", r"\/")

    encoded = base64.urlsafe_b64encode(
        issuer_json.encode("utf-8")
    ).decode("utf-8")

    return encoded.rstrip("=")


def replace_endpoints(data, replacements):
    """Recursively replace endpoint references in JSON."""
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
            data = data.replace(old, new)

        return data

    return data


def update_identity_broker(
    realm,
    keycloak_url,
    pf_engine_url
):
    """Regenerate the PingFederate OIDC callback URI."""
    realm_name = realm.get("realm")

    if not realm_name:
        raise ValueError(
            "Realm name is missing from the JSON backup."
        )

    issuer = (
        f"{keycloak_url}/realms/{realm_name}"
    )

    encoded_issuer = encode_keycloak_issuer(issuer)

    callback_uri = (
        f"{pf_engine_url}/sp/"
        f"{encoded_issuer}/cb.openid"
    )

    clients = realm.get("clients", [])

    broker_clients = [
        client for client in clients
        if client.get("clientId") == "identity-broker"
    ]

    if len(broker_clients) != 1:
        raise ValueError(
            "Expected exactly one 'identity-broker' client; "
            f"found {len(broker_clients)}."
        )

    broker = broker_clients[0]

    existing_uris = broker.get("redirectUris", [])

    updated_uris = []
    callback_replaced = False

    for uri in existing_uris:

        if (
            "/sp/" in uri
            and uri.endswith("/cb.openid")
        ):
            if not callback_replaced:
                updated_uris.append(callback_uri)
                callback_replaced = True
        else:
            updated_uris.append(uri)

    if not callback_replaced:
        updated_uris.append(callback_uri)

    # Remove duplicate redirect URIs while preserving order.
    broker["redirectUris"] = list(dict.fromkeys(updated_uris))

    print("\nUpdated identity-broker client")
    print("--------------------------------")
    print("Client ID   :", broker["clientId"])
    print("New issuer  :", issuer)
    print("Callback URI:", callback_uri)


def main():

    parser = argparse.ArgumentParser(
        description=(
            "Automatically discover and update Keycloak "
            "and PingFederate endpoints in a Keycloak "
            "realm export."
        )
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Input Keycloak realm JSON backup"
    )

    parser.add_argument(
        "--output",
        required=True,
        help="Output updated realm JSON"
    )

    parser.add_argument(
        "--keycloak-url",
        required=True,
        help="New Keycloak base URL"
    )

    parser.add_argument(
        "--pf-engine-url",
        required=True,
        help="New PingFederate engine base URL"
    )

    args = parser.parse_args()

    input_file = Path(args.input)
    output_file = Path(args.output)

    if not input_file.is_file():
        raise FileNotFoundError(input_file)

    keycloak_url = normalize_url(args.keycloak_url)
    pf_engine_url = normalize_url(args.pf_engine_url)

    # Load original realm export.
    with input_file.open(
        "r",
        encoding="utf-8"
    ) as file:
        realm = json.load(file)

    # Automatically discover old endpoints.
    old_keycloak_url, old_pf_engine_url = (
        discover_endpoints(realm)
    )

    print("\nDiscovered existing endpoints")
    print("--------------------------------")
    print("Old Keycloak URL :", old_keycloak_url)
    print("Old PF Engine URL:", old_pf_engine_url)

    print("\nTarget environment")
    print("--------------------------------")
    print("New Keycloak URL :", keycloak_url)
    print("New PF Engine URL:", pf_engine_url)

    # Prevent accidental no-op or ambiguous replacement.
    if keycloak_url == old_keycloak_url:
        print("\nKeycloak endpoint is unchanged.")

    if pf_engine_url == old_pf_engine_url:
        print("PingFederate endpoint is unchanged.")

    replacements = {
        old_keycloak_url: keycloak_url,
        old_pf_engine_url: pf_engine_url
    }

    # Replace old endpoints throughout the realm.
    realm = replace_endpoints(
        realm,
        replacements
    )

    # Regenerate special PingFederate callback URI.
    update_identity_broker(
        realm,
        keycloak_url,
        pf_engine_url
    )

    # Validate serialized JSON.
    serialized = json.dumps(
        realm,
        indent=2,
        ensure_ascii=False
    )

    json.loads(serialized)

    # Create output directory if required.
    output_file.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    output_file.write_text(
        serialized + "\n",
        encoding="utf-8"
    )

    print("\n================================")
    print("Realm endpoint migration completed")
    print("================================")
    print("Input :", input_file)
    print("Output:", output_file)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        raise SystemExit(
            f"\nERROR: {error}"
        )

