
#!/usr/bin/env python3
"""
PingFederate OAuth Client JSON Environment Migration

Reads an existing OAuth client JSON file from the local directory,
discovers the current OpenShift routes, updates environment-specific
URLs, and generates a new JSON file for OAuth client creation.

No PingFederate REST API communication is performed.

Required:
    oc CLI
    Python 3

Usage:
    python3 migrate_oauth_client.py --input customer-portal-pf-export.json

    python3 migrate_oauth_client.py \
        --input customer-portal-pf-export.json \
        --output customer-portal-pf-create.json

Environment:
    NAMESPACE       Optional; defaults to active oc project.
    CLIENT_ID       Optional; defaults to customer-portal-pf.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse


# ============================================================
# CONFIGURATION
# ============================================================

CLIENT_ID = os.getenv("CLIENT_ID", "customer-portal-pf")
NAMESPACE = os.getenv("NAMESPACE")

ADMIN_PATTERN = re.compile(
    r"pf-admin|pingfederate-admin|pfadmin",
    re.IGNORECASE
)

PORTAL_PATTERN = re.compile(
    r"customer-portal",
    re.IGNORECASE
)

EXCLUDE_PORTAL_PATTERN = re.compile(
    r"(^|[-_.])(?:api|backend)([-_.]|$)",
    re.IGNORECASE
)

URL_PATTERN = re.compile(
    r"https?://[A-Za-z0-9.-]+(?::\d+)?",
    re.IGNORECASE
)


# ============================================================
# GENERAL UTILITIES
# ============================================================

def print_section(message):
    print("\n" + "=" * 68)
    print(message)
    print("=" * 68)


def run_oc(arguments):
    """Execute OpenShift CLI commands."""

    try:
        result = subprocess.run(
            ["oc"] + arguments,
            capture_output=True,
            text=True,
            timeout=30,
            check=True
        )
        return result.stdout.strip()

    except FileNotFoundError:
        raise RuntimeError(
            "OpenShift CLI 'oc' is not installed."
        )

    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"oc {' '.join(arguments)} failed: "
            f"{exc.stderr.strip() or exc.stdout.strip()}"
        )


def discover_namespace():
    """Discover active OpenShift namespace."""

    if NAMESPACE:
        return NAMESPACE

    namespace = run_oc(["project", "-q"])

    if not namespace:
        raise RuntimeError(
            "Could not determine active OpenShift namespace."
        )

    return namespace


def load_routes(namespace):
    """Retrieve routes from the selected OpenShift namespace."""

    raw = run_oc([
        "get",
        "routes",
        "-n",
        namespace,
        "-o",
        "json"
    ])

    try:
        return json.loads(raw).get("items", [])

    except json.JSONDecodeError:
        raise RuntimeError(
            "Invalid JSON returned by oc get routes."
        )


# ============================================================
# ROUTE DISCOVERY
# ============================================================

def discover_admin_route(routes):
    """Discover the PingFederate Admin route."""

    matches = []

    for route in routes:
        metadata = route.get("metadata", {})
        spec = route.get("spec", {})

        name = metadata.get("name", "")
        host = spec.get("host", "")
        service = spec.get("to", {}).get("name", "")

        searchable = f"{name} {host} {service}"

        if ADMIN_PATTERN.search(searchable) and host:
            matches.append((name, host))

    if len(matches) != 1:
        details = "\n".join(
            f"  {name} -> {host}"
            for name, host in matches
        )

        raise RuntimeError(
            "PingFederate Admin route missing or ambiguous.\n"
            f"Matching routes:\n{details or 'None found'}"
        )

    return matches[0][1]


def discover_portal_route(routes):
    """Discover the Customer Portal frontend route."""

    matches = []

    for route in routes:
        metadata = route.get("metadata", {})
        spec = route.get("spec", {})

        name = metadata.get("name", "")
        host = spec.get("host", "")
        service = spec.get("to", {}).get("name", "")

        searchable = f"{name} {host} {service}"

        if not PORTAL_PATTERN.search(searchable):
            continue

        if EXCLUDE_PORTAL_PATTERN.search(searchable):
            continue

        if host:
            matches.append((name, host))

    # Remove duplicate hostnames while preserving order.
    unique_matches = {}
    for name, host in matches:
        unique_matches.setdefault(host, name)

    if len(unique_matches) != 1:
        details = "\n".join(
            f"  {name} -> {host}"
            for host, name in unique_matches.items()
        )

        raise RuntimeError(
            "Customer Portal frontend route missing or ambiguous.\n"
            f"Matching routes:\n{details or 'None found'}"
        )

    return next(iter(unique_matches))


# ============================================================
# LOCAL JSON FILE OPERATIONS
# ============================================================

def load_source_json(input_file):
    """Read OAuth client configuration from local JSON."""

    path = Path(input_file)

    if not path.is_file():
        raise RuntimeError(
            f"Input JSON file does not exist: {path.resolve()}"
        )

    try:
        with path.open(encoding="utf-8") as file:
            data = json.load(file)

    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Invalid JSON in {path}: {exc}"
        )

    if not isinstance(data, dict):
        raise RuntimeError(
            "OAuth client JSON must contain a JSON object."
        )

    return data


def write_json(output_file, data):
    """Write output JSON with restricted permissions."""

    path = Path(output_file)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            indent=2,
            ensure_ascii=False
        )
        file.write("\n")

    path.chmod(0o600)

    return path


# ============================================================
# SOURCE VALIDATION
# ============================================================


def validate_source_client(client, final=False):
    """Validate source or migrated OAuth client configuration."""

    if client.get("clientId") != CLIENT_ID:
        raise RuntimeError(
            f"Client ID mismatch. Expected '{CLIENT_ID}', "
            f"received '{client.get('clientId')}'."
        )

    if not isinstance(client.get("redirectUris"), list):
        raise RuntimeError(
            "redirectUris must be a JSON array."
        )

    oidc_policy = client.get("oidcPolicy")

    if not isinstance(oidc_policy, dict):
        raise RuntimeError(
            "oidcPolicy must be a JSON object."
        )

    # The source may not contain postLogoutRedirectUris.
    # The migration script generates it from the target route.
    if final and not isinstance(
        oidc_policy.get("postLogoutRedirectUris"), list
    ):
        raise RuntimeError(
            "Generated postLogoutRedirectUris must be a JSON array."
        )



# ============================================================
# ENVIRONMENT URL DISCOVERY FROM SOURCE JSON
# ============================================================

def extract_hosts_from_values(values):
    """Extract URL hostnames from a list of URL strings."""

    hosts = set()

    for value in values:
        parsed = urlparse(value)

        if parsed.hostname:
            hosts.add(parsed.hostname)

    return hosts


def collect_admin_hosts(value):
    """
    Recursively identify old PF Admin hostnames from URLs
    containing the PingFederate Admin API path or admin hostname.
    """

    hosts = set()

    if isinstance(value, dict):
        for item in value.values():
            hosts.update(collect_admin_hosts(item))

    elif isinstance(value, list):
        for item in value:
            hosts.update(collect_admin_hosts(item))

    elif isinstance(value, str):
        for match in URL_PATTERN.findall(value):
            parsed = urlparse(match)
            hostname = parsed.hostname or ""

            if (
                "/pf-admin-api/" in parsed.path.lower()
                or ADMIN_PATTERN.search(hostname)
            ):
                hosts.add(hostname)

    return hosts


# ============================================================
# RECURSIVE URL REPLACEMENT
# ============================================================

def replace_string_urls(value, replacements):
    """
    Replace only known old hostnames in string values.
    Preserve URL schemes, paths, query strings and fragments.
    """

    if isinstance(value, dict):
        return {
            key: replace_string_urls(item, replacements)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [
            replace_string_urls(item, replacements)
            for item in value
        ]

    if isinstance(value, str):
        result = value

        for old_host, new_host in replacements.items():
            # Match the hostname as a URL authority component.
            result = re.sub(
                r"(?<=://)" + re.escape(old_host) + r"(?=[:/]|$)",
                new_host,
                result,
                flags=re.IGNORECASE
            )

        return result

    return value


# ============================================================
# OAUTH CLIENT ENVIRONMENT MIGRATION
# ============================================================

def prepare_updated_client(
    source_client,
    admin_host,
    portal_host
):
    """
    Convert source OAuth client JSON into target-environment JSON.

    Changes:
      1. Old portal hosts -> current portal host.
      2. Old PF Admin hosts -> current PF Admin host.
      3. redirectUris -> current portal wildcard URI.
      4. postLogoutRedirectUris -> current portal root URI.

    Other configuration values remain unchanged.
    """

    updated = json.loads(json.dumps(source_client))

    old_portal_hosts = extract_hosts_from_values(
        source_client.get("redirectUris", [])
        + source_client.get("oidcPolicy", {}).get(
            "postLogoutRedirectUris", []
        )
    )

    old_admin_hosts = collect_admin_hosts(source_client)

    replacements = {}

    for old_host in old_portal_hosts:
        if old_host.lower() != portal_host.lower():
            replacements[old_host] = portal_host

    for old_host in old_admin_hosts:
        if old_host.lower() != admin_host.lower():
            replacements[old_host] = admin_host

    updated = replace_string_urls(
        updated,
        replacements
    )

    portal_url = f"https://{portal_host}"

    updated["redirectUris"] = [
        f"{portal_url}/*"
    ]

    updated["oidcPolicy"]["postLogoutRedirectUris"] = [
        f"{portal_url}/"
    ]

    return updated, replacements


# ============================================================
# MIGRATION SUMMARY
# ============================================================

def display_client(client):
    """Display important OAuth client settings."""

    summary = {
        "clientId": client.get("clientId"),
        "name": client.get("name"),
        "enabled": client.get("enabled"),
        "grantTypes": client.get("grantTypes"),
        "redirectUris": client.get("redirectUris"),
        "restrictedScopes": client.get("restrictedScopes"),
        "defaultAccessTokenManagerRef":
            client.get("defaultAccessTokenManagerRef"),
        "clientAuthentication":
            client.get("clientAuthentication"),
        "oidcPolicy": {
            "policyGroup":
                client.get("oidcPolicy", {}).get("policyGroup"),
            "logoutMode":
                client.get("oidcPolicy", {}).get("logoutMode"),
            "postLogoutRedirectUris":
                client.get("oidcPolicy", {}).get(
                    "postLogoutRedirectUris"
                )
        }
    }

    print(json.dumps(summary, indent=2, ensure_ascii=False))


# ============================================================
# MAIN
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description=(
            "Migrate a local PingFederate OAuth client JSON "
            "to the currently selected OpenShift environment."
        )
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Existing local OAuth client JSON file."
    )

    parser.add_argument(
        "--output",
        help="Output JSON file. Defaults to <input-name>-updated.json."
    )

    args = parser.parse_args()

    input_file = Path(args.input)

    output_file = (
        Path(args.output)
        if args.output
        else input_file.with_name(
            f"{input_file.stem}-updated.json"
        )
    )

    print_section(
        "PingFederate OAuth Client Local JSON Migration"
    )

    # --------------------------------------------------------
    # 1. Discover namespace
    # --------------------------------------------------------

    namespace = discover_namespace()

    print(f"Namespace : {namespace}")
    print(f"Client ID : {CLIENT_ID}")
    print(f"Input     : {input_file}")
    print(f"Output    : {output_file}")

    # --------------------------------------------------------
    # 2. Read local source JSON
    # --------------------------------------------------------

    print_section("[1/5] Reading local OAuth client JSON")

    source_client = load_source_json(input_file)

    validate_source_client(source_client)

    print("Source JSON loaded successfully.")
    print(f"Client ID: {source_client['clientId']}")

    # --------------------------------------------------------
    # 3. Discover current OpenShift routes
    # --------------------------------------------------------

    print_section("[2/5] Discovering current OpenShift routes")

    routes = load_routes(namespace)

    admin_host = discover_admin_route(routes)
    portal_host = discover_portal_route(routes)

    print(f"PF Admin Host     : {admin_host}")
    print(f"Customer Portal   : {portal_host}")

    # --------------------------------------------------------
    # 4. Convert environment-specific URLs
    # --------------------------------------------------------

    print_section("[3/5] Replacing old environment URLs")

    updated, replacements = prepare_updated_client(
        source_client,
        admin_host,
        portal_host
    )

    if replacements:
        for old_host, new_host in sorted(replacements.items()):
            print(f"  {old_host} -> {new_host}")
    else:
        print("No additional old host references detected.")

    print_section("[4/5] Applying target OAuth redirect URIs")

    print("redirectUris:")
    for uri in updated["redirectUris"]:
        print(f"  {uri}")

    print("\npostLogoutRedirectUris:")
    for uri in updated["oidcPolicy"]["postLogoutRedirectUris"]:
        print(f"  {uri}")

    # Validate final structure and client ID.
    validate_source_client(updated)

    # --------------------------------------------------------
    # 5. Generate output JSON
    # --------------------------------------------------------

    print_section("[5/5] Generating OAuth client creation JSON")

    write_json(output_file, updated)

    display_client(updated)

    print_section("SUCCESS: Environment JSON Generated")

    print(f"Source file : {input_file.resolve()}")
    print(f"Output file : {output_file.resolve()}")

    print("\nNo PingFederate API calls were made.")
    print("No existing PingFederate client was modified.")
    print("The generated JSON is ready for review and creation.")


if __name__ == "__main__":

    try:
        main()

    except KeyboardInterrupt:
        print(
            "\nOperation cancelled.",
            file=sys.stderr
        )
        sys.exit(130)

    except Exception as exc:
        print(
            f"\nERROR: {exc}",
            file=sys.stderr
        )
        sys.exit(1)

