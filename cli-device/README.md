# Command-line tool with the device flow

A command-line tool that signs the user in with the OAuth device flow (RFC 8628), keeps the login between runs and
calls the FireBIM API as that user. Python with [Authlib](https://docs.authlib.org/).

The tool prints a link and a short code. The user opens the link in any browser, on any device, signs in and allows
access. This works over SSH and on machines without a browser, and the tool never sees the user's password.

Authlib does the token requests, the refresh and the revocation. Python has no widely used library that also runs the
device-flow polling for any OAuth server, so the example does that itself in one short loop, following RFC 8628
section 3.5. It sends only the standard parameters and reads every endpoint from the issuer's discovery document.

## Register your app

1. Sign in at [app.firebim.org](https://app.firebim.org) and open **Developer**.
2. Create an app of the type **Public** with **Device flow** turned on and the scopes it needs, for example
   `models:read`. It needs no redirect URI.
3. Copy the client id. A public app has no secret: anyone can read a client id out of a program, so it is not one.

## Run it

```bash
cp .env.example .env        # then fill in FIREBIM_CLIENT_ID
uv run --env-file .env firebim_cli.py           # signs in the first time, then shows your user and IFC models
uv run --env-file .env firebim_cli.py           # the second run uses the saved login
uv run --env-file .env firebim_cli.py logout    # signs out
```

Without [uv](https://docs.astral.sh/uv/): `pip install authlib requests`, set the variables from `.env.example` in
your environment and run `python firebim_cli.py`.

The login is saved in `~/.config/firebim-example/token.json`, readable only by you; `FIREBIM_TOKEN_FILE` moves it. A
real tool can keep it in the system keychain instead, for example with the [keyring](https://pypi.org/project/keyring/)
package. The `offline_access` scope lets the saved login outlive the browser session.

## What it shows

| Situation | What the tool does |
| --- | --- |
| The access token expires (after about 5 minutes) | Authlib refreshes it before the next request and the new tokens are saved |
| The API answers 401 all the same | It refreshes and retries once |
| The user withdrew the app's access, or the login was unused for too long | The refresh fails with `invalid_grant`; it deletes the saved login and asks the user to sign in again |
| A scope is refused (`invalid_scope`) | It stops and says so; ask only for scopes your app has been granted |
| The user cancels in the browser, or the code expires | It stops and says so |
| The API answers 403, for example for `GET /demo/approved` in an unapproved app | It prints the reason: the token lacks a scope the endpoint needs |
| The user's company sign-in is more than 24 hours old (401 `REAUTH_REQUIRED`) | It deletes the saved login and asks the user to sign in again in their browser first, then to run it again. The device flow cannot ask for a fresh sign-in itself |
| `logout` | It revokes the refresh token at FireBIM and deletes the saved login. It says whether FireBIM confirmed the revocation; the saved login is deleted either way |

Users see and withdraw the apps they have allowed under **Apps you have approved** in the account menu of the FireBIM
web app.
