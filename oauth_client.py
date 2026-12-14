
#!/usr/bin/env python3

"""
PingFederate OAuth Client Export / Create-if-missing

Behavior:
  - Discover namespace and PingFederate Admin route using oc.
  - GET the OAuth client.
  - If it exists, export it without modifying it.
  - If it does not exist (HTTP 404), create it only when --create-from
    supplies a valid JSON client definition.
  - GET the client again and export the verified result.

Required environment variables:
  PF_ADMIN_USER
  PF_ADMIN_PASSWORD

Optional environment variables:
  NAMESPACE       Defaults to the current oc project.
  CLIENT_ID       Defaults to customer-portal-pf.
  OUTPUT_FILE     Defaults to <CLIENT_ID>-export.json.
  PF_VERIFY_SSL   Defaults to false, matching curl -k in the Bash script.
"""

import argparse
import base64
import json
import os
import re
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path


CLIENT_ID = os.getenv("CLIENT_ID", "customer-portal-pf")
OUTPUT_FILE = os.getenv("OUTPUT_FILE", f"{CLIENT_ID}-export.json")
NAMESPACE = os.getenv("NAMESPACE")
PF_ADMIN_USER = os.getenv("PF_ADMIN_USER")
PF_ADMIN_PASSWORD = os.getenv("PF_ADMIN_PASSWORD")
PF_VERIFY_SSL = os.getenv("PF_VERIFY_SSL", "false").lower() in (
    "true", "1", "yes"
)

BASE_API_PATH = "/pf-admin-api/v1/oauth/clients"


def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def run_oc(args):
    try:
        result = subprocess.run(
            ["oc"] + args,
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()
    except FileNotFoundError:
        fail("'oc' command not found. Install the OpenShift CLI.")
    except subprocess.CalledProcessError as exc:
        fail(exc.stderr.strip() or "OpenShift command failed.")


def discover_namespace():
    if NAMESPACE:
        return NAMESPACE

    namespace = run_oc(["project", "-q"])
    if not namespace:
        fail("Unable to determine current OpenShift namespace.")
    return namespace


def discover_pf_admin_host(namespace):
    route_json = run_oc([
        "get", "routes", "-n", namespace, "-o", "json"
    ])

    try:
        routes = json.loads(route_json).get("items", [])
    except json.JSONDecodeError:
        fail("OpenShift returned invalid route JSON.")

    pattern = re.compile(
        r"pf-admin|pingfederate-admin|pfadmin", re.IGNORECASE
    )

    matches = []
    for route in routes:
        metadata_name = route.get("metadata", {}).get("name", "")
        host = route.get("spec", {}).get("host", "")

        if host and pattern.search(f"{metadata_name} {host}"):
            matches.append(host)

    # Remove duplicate hostnames while preserving order.
    matches = list(dict.fromkeys(matches))

    if not matches:
        fail("PingFederate Admin route not found in namespace "
             f"'{namespace}'.")

    if len(matches) > 1:
        fail(
            "Multiple PingFederate Admin routes found. "
            "Please resolve the ambiguity before continuing: "
            + ", ".join(matches)
        )

    return matches[0]


def build_opener():
    if PF_VERIFY_SSL:
        context = ssl.create_default_context()
    else:
        context = ssl._create_unverified_context()

    return urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=context)
    )


def api_request(opener, method, url, payload=None):
    credentials = base64.b64encode(
        f"{PF_ADMIN_USER}:{PF_ADMIN_PASSWORD}".encode()
    ).decode()

    headers = {
        "Authorization": f"Basic {credentials}",
        "X-XSRF-Header": "PingFederate",
        "Accept": "application/json",
    }

    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=data,
        headers=headers,
        method=method,
    )

    try:
        with opener.open(request, timeout=60) as response:
            body = response.read().decode("utf-8", errors="replace")
            return response.status, body

    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return exc.code, body

    except urllib.error.URLError as exc:
        fail(f"Unable to connect to PingFederate Admin API: {exc}")


def parse_json_response(body, description):
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        fail(f"{description} returned invalid JSON:\n{body}")


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
        file.write("\n")

    path.chmod(0o600)


def load_client_template(path):
    template_path = Path(path)

    if not template_path.is_file():
        fail(f"Client template file not found: {template_path}")

    try:
        with template_path.open(encoding="utf-8") as file:
            client = json.load(file)
    except json.JSONDecodeError as exc:
        fail(f"Invalid JSON in client template: {exc}")

    if not isinstance(client, dict):
        fail("Client template must contain a JSON object.")

    if client.get("clientId") != CLIENT_ID:
        fail(
            f"Template clientId must be '{CLIENT_ID}', "
            f"but found '{client.get('clientId')}'."
        )

    return client


def export_existing_client(opener, client_url, output_file):
    status, body = api_request(opener, "GET", client_url)

    if status != 200:
        fail(
            f"OAuth client export failed. HTTP {status}\n{body}"
        )

    client = parse_json_response(body, "OAuth client export")

    if client.get("clientId") != CLIENT_ID:
        fail(
            "Returned clientId does not match the requested clientId. "
            f"Expected '{CLIENT_ID}', got '{client.get('clientId')}'."
        )

    save_json(output_file, client)
    return client


def print_summary(client):
    fields = [
        "clientId",
        "name",
        "description",
        "enabled",
        "grantTypes",
        "redirectUris",
        "restrictedScopes",
        "defaultAccessTokenManagerRef",
        "clientAuth",
    ]

    summary = {
        field: client[field]
        for field in fields
        if field in client
    }

    print("\nExported client summary:")
    print(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser(
        description="Export a PingFederate OAuth client, "
                    "or create it if missing."
    )
    parser.add_argument(
        "--create-from",
        metavar="JSON_FILE",
        help="Create the OAuth client from this JSON template "
             "only if the client does not already exist.",
    )
    args = parser.parse_args()

    if not PF_ADMIN_USER or not PF_ADMIN_PASSWORD:
        fail("Set PF_ADMIN_USER and PF_ADMIN_PASSWORD.")

    namespace = discover_namespace()
    admin_host = discover_pf_admin_host(namespace)

    admin_url = f"https://{admin_host}"
    client_url = f"{admin_url}{BASE_API_PATH}/{CLIENT_ID}"
    collection_url = f"{admin_url}{BASE_API_PATH}"

    print(f"Namespace : {namespace}")
    print(f"PF Admin  : {admin_url}")
    print(f"Client ID : {CLIENT_ID}")

    opener = build_opener()

    # Step 1: Check whether the client already exists.
    print("\nChecking OAuth client existence...")
    status, body = api_request(opener, "GET", client_url)

    if status == 200:
        print("OAuth client already exists. Skipping creation.")

        client = parse_json_response(body, "OAuth client lookup")
        if client.get("clientId") != CLIENT_ID:
            fail("Returned clientId does not match the requested clientId.")

    elif status == 404:
        print("OAuth client does not exist.")

        if not args.create_from:
            fail(
                "Client is missing. To create it, rerun with "
                f"--create-from <client-template.json>."
            )

        # Step 2: Load and validate the client definition.
        new_client = load_client_template(args.create_from)

        print("Creating OAuth client from supplied template...")
        create_status, create_body = api_request(
            opener,
            "POST",
            collection_url,
            new_client,
        )

        if create_status not in (200, 201, 202):
            # A concurrent process may have created it after our GET.
            if create_status == 409:
                print(
                    "Create returned HTTP 409 (client may have been "
                    "created concurrently). Checking the client again..."
                )
            else:
                fail(
                    f"OAuth client creation failed. "
                    f"HTTP {create_status}\n{create_body}"
                )
        else:
            print(f"OAuth client creation accepted. HTTP {create_status}")

        # Step 3: Read the client back from PingFederate.
        status, body = api_request(opener, "GET", client_url)

        if status != 200:
            fail(
                "Client creation was submitted, but verification failed. "
                f"HTTP {status}\n{body}"
            )

        client = parse_json_response(body, "Created client verification")

        if client.get("clientId") != CLIENT_ID:
            fail("Created clientId does not match the requested clientId.")

        print("OAuth client creation verified.")

    else:
        fail(
            f"OAuth client existence check failed. HTTP {status}\n{body}"
        )

    # Step 4: Export the existing or newly created client.
    save_json(OUTPUT_FILE, client)

    print("\nSUCCESS: OAuth client exported")
    print(f"File: {OUTPUT_FILE}")
    print_summary(client)


if __name__ == "__main__":
    main()

