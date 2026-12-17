# /// script
# requires-python = ">=3.11"
# dependencies = ["authlib>=1.6", "requests>=2.32"]
# ///
"""A command-line tool that signs in with the device flow (RFC 8628), keeps the login between runs and calls the
FireBIM API as the signed-in user.

    firebim_cli.py           sign in if needed, then show who you are and your IFC models
    firebim_cli.py logout    sign out: revoke the login and delete it from this computer
"""

import json
import os
import sys
import time
from pathlib import Path

import requests
from authlib.integrations.requests_client import OAuth2Session, OAuthError

ISSUER = os.environ.get("FIREBIM_ISSUER", "https://auth.firebim.org/realms/firebim")
API_URL = os.environ.get("FIREBIM_API_URL", "https://api.firebim.org")
CLIENT_ID = os.environ["FIREBIM_CLIENT_ID"]
# offline_access keeps the login valid after the browser session ends; the user can withdraw it at any time.
SCOPE = os.environ.get("FIREBIM_SCOPE", "openid offline_access models:read")
TOKEN_FILE = Path(os.environ.get("FIREBIM_TOKEN_FILE", Path.home() / ".config" / "firebim-example" / "token.json"))
DEVICE_CODE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"


class SignInAgain(Exception):
    """The saved login no longer works: the user withdrew the app's access, or the login expired."""


class CompanySignInExpired(Exception):
    """The user signed in through their company more than a day ago; refreshing does not help (see the README)."""


def company_sign_in_expired(response: requests.Response) -> bool:
    json = response.headers.get("Content-Type", "").startswith("application/json")
    return response.status_code == 401 and json and response.json().get("code") == "REAUTH_REQUIRED"


def save_token(token: dict, **_) -> None:
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    # Readable by you only. A real tool can keep it in the system keychain instead (for example with `keyring`).
    with os.fdopen(os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        json.dump(token, file)


def load_token() -> dict | None:
    return json.loads(TOKEN_FILE.read_text()) if TOKEN_FILE.exists() else None


def sign_in(client: OAuth2Session, metadata: dict) -> None:
    response = client.post(
        metadata["device_authorization_endpoint"],
        withhold_token=True,
        data={"client_id": CLIENT_ID, "scope": SCOPE},
        timeout=10,
    )
    if response.status_code in (400, 401):
        error = response.json()
        if error.get("error") == "invalid_scope":
            sys.exit(f"Scope refused: {error.get('error_description')}. Ask only for scopes your app has been granted.")
        # For example unauthorized_client: the device flow is not turned on for this app.
        sys.exit(f"Sign-in could not start: {error.get('error')}: {error.get('error_description')}")
    response.raise_for_status()
    device = response.json()
    print(f"To sign in, open {device['verification_uri_complete']}")
    print(f"or open {device['verification_uri']} and enter the code {device['user_code']}")

    interval = device.get("interval", 5)
    while True:
        time.sleep(interval)
        try:
            token = client.fetch_token(grant_type=DEVICE_CODE_GRANT, device_code=device["device_code"])
            break
        except OAuthError as error:
            if error.error == "authorization_pending":
                continue
            if error.error == "slow_down":
                interval += 5
                continue
            if error.error == "access_denied":
                sys.exit("Sign-in was cancelled in the browser.")
            if error.error == "expired_token":
                sys.exit("The code expired before sign-in finished. Run the command again.")
            raise
    save_token(token)
    print("Signed in.")


def api_get(client: OAuth2Session, path: str):
    try:
        # Authlib refreshes an expired access token before sending, and saves the new one through save_token.
        response = client.get(f"{API_URL}{path}", timeout=30)
        if response.status_code == 401 and not company_sign_in_expired(response):
            # Refused before it expired by our clock (for example, revoked): refresh and try once more.
            client.refresh_token()
            response = client.get(f"{API_URL}{path}", timeout=30)
    except OAuthError as error:
        if error.error == "invalid_grant":
            raise SignInAgain from error
        raise
    if company_sign_in_expired(response):
        raise CompanySignInExpired
    if response.status_code == 401:
        raise SignInAgain
    if response.status_code == 403:
        # The token lacks a scope this endpoint needs, or the user may not see this data.
        print(f"GET {path} refused: {response.json()['detail']}")
        return None
    response.raise_for_status()
    return response.json()


def sign_out(client: OAuth2Session, metadata: dict) -> None:
    if not client.token:
        print("Not signed in.")
        return
    revoked = False
    try:
        # Revoking the refresh token ends this app's login at FireBIM, not only on this computer.
        response = client.revoke_token(metadata["revocation_endpoint"], token_type_hint="refresh_token", timeout=10)
        revoked = response.ok
        if not revoked:
            print(f"FireBIM did not revoke the login: HTTP {response.status_code} {response.text}")
    except requests.RequestException as error:
        print(f"Could not reach FireBIM to revoke the login: {error}")
    finally:
        # Whatever happened at FireBIM, delete the login from this computer.
        TOKEN_FILE.unlink(missing_ok=True)
    if revoked:
        print("Signed out: FireBIM revoked the login, and it is deleted from this computer.")
    else:
        print(
            "Signed out on this computer only. To end the login at FireBIM too, remove this app under "
            "Apps you have approved in the FireBIM web app."
        )


def main() -> None:
    discovery = requests.get(f"{ISSUER}/.well-known/openid-configuration", timeout=10)
    discovery.raise_for_status()
    metadata = discovery.json()
    # A public client: no secret, the client id is sent in the request body.
    client = OAuth2Session(
        CLIENT_ID,
        scope=SCOPE,
        token=load_token(),
        token_endpoint_auth_method="none",
        token_endpoint=metadata["token_endpoint"],
        update_token=save_token,
    )
    if sys.argv[1:] == ["logout"]:
        sign_out(client, metadata)
        return
    if not client.token:
        sign_in(client, metadata)

    try:
        if me := api_get(client, "/users/me"):
            print(f"Signed in as {me['username']} with the scopes {me['scopes']}")
        if (models := api_get(client, "/ifc-models")) is not None:
            print(f"{len(models)} IFC models: {[model['filename'] for model in models]}")
        # Needs demo:approved, a scope only approved apps can get: an unapproved app sees the refusal.
        if (demo := api_get(client, "/demo/approved")) is not None:
            print(f"Approved apps only: {demo['message']}")
    except SignInAgain:
        # Typically the user removed this app's access, or the login was unused for too long.
        TOKEN_FILE.unlink(missing_ok=True)
        sys.exit("Your saved login no longer works. Run the command again to sign in.")
    except CompanySignInExpired:
        # The device flow cannot ask for a fresh sign-in: a device sign-in takes the sign-in of the browser it is
        # approved in. So the user signs in again in that browser first, then repeats the device sign-in.
        TOKEN_FILE.unlink(missing_ok=True)
        sys.exit(
            "FireBIM needs a more recent sign-in through your company. Sign in again in your browser, for example by "
            "opening the FireBIM web app, then run this command again and approve it in the same browser."
        )


if __name__ == "__main__":
    main()
