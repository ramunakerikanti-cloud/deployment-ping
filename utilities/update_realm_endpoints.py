
#!/usr/bin/env python3

import argparse
import base64
import json
import re
from pathlib import Path


# Existing OpenShift endpoints in your uploaded realm backup
OLD_KEYCLOAK_URL = (
    "https://keycloak-nakerikantiramu45-dev."
    "apps.rm3.7wse.p1.openshiftapps.com"
)

OLD_PF_ENGINE_URL = (
    "https://pingfederate-engine-nakerikantiramu45-dev."
    "apps.rm3.7wse.p1.openshiftapps.com"
)


def normalize_url(url):
    return url.rstrip("/")


def encode_keycloak_issuer(issuer):
    """
    Generate the URL-safe encoded issuer JSON used in the
    PingFederate OIDC callback URI.
    """
    issuer_json = json.dumps(
        {"iss": issuer},
        separators=(",", ":")
    )

    # Preserve the escaped-slash format in the existing backup.
    issuer_json = issuer_json.replace("/", r"\/")

    encoded = base64.urlsafe_b64encode(
        issuer_json.encode("utf-8")
    ).decode("utf-8")

    return encoded.rstrip("=")


def replace_endpoints(data, replacements):
    """Recursively replace old endpoint strings in the realm JSON."""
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


def update_identity_broker(realm, keycloak_url, pf_engine_url):
    realm_name = realm.get("realm")

    if not realm_name:
        raise ValueError("Realm name is missing from the JSON backup")

    issuer = f"{keycloak_url}/realms/{realm_name}"

    encoded_issuer = encode_keycloak_issuer(issuer)

    callback_uri = (
        f"{pf_engine_url}/sp/{encoded_issuer}/cb.openid"
    )

    clients = realm.get("clients", [])

    broker_clients = [
        client for client in clients
        if client.get("clientId") == "identity-broker"
    ]

    if len(broker_clients) != 1:
        raise ValueError(
            "Expected exactly one 'identity-broker' client; "
            f"found {len(broker_clients)}"
        )

    broker = broker_clients[0]

    # Replace the generated PingFederate callback URI.
    existing_uris = broker.get("redirectUris", [])

    updated_uris = []
    callback_replaced = False

    for uri in existing_uris:
        if "/sp/" in uri and uri.endswith("/cb.openid"):
            if not callback_replaced:
                updated_uris.append(callback_uri)
                callback_replaced = True
        else:
            updated_uris.append(uri)

    if not callback_replaced:
        updated_uris.append(callback_uri)

    broker["redirectUris"] = updated_uris

    print("\nUpdated identity-broker client:")
    print("Client ID:", broker["clientId"])
    print("Redirect URI:", callback_uri)


def main():
    parser = argparse.ArgumentParser(
        description="Update Keycloak and PingFederate endpoints "
                    "in a Keycloak realm export."
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Input Keycloak realm JSON backup"
    )

    parser.add_argument(
        "--output",
        required=True,
        help="Output JSON file"
    )

    parser.add_argument(
        "--keycloak-url",
        required=True,
        help="New Keycloak base URL, without /realms/<realm>"
    )

    parser.add_argument(
        "--pf-engine-url",
        required=True,
        help="New PingFederate engine base URL"
    )

    parser.add_argument(
        "--old-keycloak-url",
        default=OLD_KEYCLOAK_URL
    )

    parser.add_argument(
        "--old-pf-engine-url",
        default=OLD_PF_ENGINE_URL
    )

    args = parser.parse_args()

    input_file = Path(args.input)
    output_file = Path(args.output)

    if not input_file.is_file():
        raise FileNotFoundError(input_file)

    keycloak_url = normalize_url(args.keycloak_url)
    pf_engine_url = normalize_url(args.pf_engine_url)

    old_keycloak_url = normalize_url(args.old_keycloak_url)
    old_pf_engine_url = normalize_url(args.old_pf_engine_url)

    with input_file.open("r", encoding="utf-8") as file:
        realm = json.load(file)

    replacements = {
        old_keycloak_url: keycloak_url,
        old_pf_engine_url: pf_engine_url
    }

    # Replace old endpoint references throughout the realm export.
    realm = replace_endpoints(realm, replacements)

    # Regenerate the special PingFederate OIDC callback URI.
    update_identity_broker(
        realm,
        keycloak_url,
        pf_engine_url
    )

    # Validate the generated JSON before writing.
    serialized = json.dumps(
        realm,
        indent=2,
        ensure_ascii=False
    )

    json.loads(serialized)

    output_file.write_text(
        serialized + "\n",
        encoding="utf-8"
    )

    print("\nEndpoint update completed.")
    print("Input :", input_file)
    print("Output:", output_file)
    print("Keycloak:", keycloak_url)
    print("PingFederate Engine:", pf_engine_url)


if __name__ == "__main__":
    main()

