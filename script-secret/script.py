# /// script
# requires-python = ">=3.11"
# dependencies = ["authlib>=1.6", "requests>=2.32"]
# ///
"""Call the FireBIM API as a service account that authenticates with a client secret (OAuth client credentials)."""

import os
import sys

import requests
from authlib.integrations.requests_client import OAuth2Session, OAuthError

ISSUER = os.environ.get("FIREBIM_ISSUER", "https://auth.firebim.org/realms/firebim")
API_URL = os.environ.get("FIREBIM_API_URL", "https://api.firebim.org")
CLIENT_ID = os.environ["FIREBIM_CLIENT_ID"]
CLIENT_SECRET = os.environ["FIREBIM_CLIENT_SECRET"]
SCOPE = os.environ.get("FIREBIM_SCOPE", "models:read")


def get_token(client: OAuth2Session) -> None:
    try:
        client.fetch_token()
    except OAuthError as error:
        if error.error == "invalid_scope":
            sys.exit(f"Scope refused: {error.description}. Ask only for scopes the service account has.")
        if error.error in ("invalid_client", "unauthorized_client"):
            sys.exit(
                f"Client refused: {error.description}. Check the client id and secret: the secret may have "
                "been rotated, or the service account suspended or deleted."
            )
        raise


def api_get(client: OAuth2Session, path: str):
    response = client.get(f"{API_URL}{path}", timeout=30)
    if response.status_code == 401:
        # Refused before it expired by our clock (for example, revoked): get a new token and try once more.
        get_token(client)
        response = client.get(f"{API_URL}{path}", timeout=30)
    if response.status_code == 403:
        # The token lacks a scope this endpoint needs, or the service account may not see this data.
        print(f"GET {path} refused: {response.json()['detail']}")
        return None
    response.raise_for_status()
    return response.json()


def main() -> None:
    discovery = requests.get(f"{ISSUER}/.well-known/openid-configuration", timeout=10)
    discovery.raise_for_status()
    metadata = discovery.json()
    # With the token endpoint and grant type set, Authlib fetches a new token by itself once the current one has
    # expired (after about 5 minutes), so a long-running script needs no extra code for it.
    client = OAuth2Session(
        CLIENT_ID,
        CLIENT_SECRET,
        scope=SCOPE,
        token_endpoint=metadata["token_endpoint"],
        grant_type="client_credentials",
    )
    get_token(client)

    if me := api_get(client, "/users/me"):
        print(f"Acting as {me['username']} with the scopes {me['scopes']}")
    if (models := api_get(client, "/ifc-models")) is not None:
        print(f"{len(models)} IFC models: {[model['filename'] for model in models]}")


if __name__ == "__main__":
    main()
