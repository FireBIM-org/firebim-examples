# FireBIM API examples

Small, working examples of calling the FireBIM API from your own software. FireBIM uses standard OAuth 2.0 and
OpenID Connect, so each example uses a well-known library for its language and nothing FireBIM-specific. Copy what
you need: the code is under the [MIT No Attribution](LICENSE) licence.

## Which example to start from

| You are building | Example | Flow | Language |
| --- | --- | --- | --- |
| A web app that runs only in the browser | [web-frontend](web-frontend/) | Authorization code with PKCE, public client | TypeScript, oidc-client-ts |
| A web app with its own backend | [server-web-app](server-web-app/) | Authorization code with PKCE, confidential client | Python, Flask and Authlib |
| A desktop app or a plugin for desktop software | [desktop-loopback](desktop-loopback/) | Authorization code with PKCE on a loopback redirect | C#, Duende.IdentityModel.OidcClient |
| A command-line tool, or anything used over SSH | [cli-device](cli-device/) | Device flow, with a saved login | Python, Authlib |
| An unattended script or server | [script-secret](script-secret/) | Client credentials with a client secret | Python, Authlib |
| The same, without a shared secret | [script-key-pair](script-key-pair/) | Client credentials with a key pair (`private_key_jwt`) | Python, Authlib |

The first four act as a signed-in user and see what that user sees. The two scripts act as a service account. Every
example calls only light, read-only endpoints: the signed-in user (`GET /users/me`) and their IFC models
(`GET /ifc-models`). The first four also call `GET /demo/approved`, a demonstration endpoint that needs the
approval-required scope `demo:approved`: an unapproved app sees the API refuse it. Once your app is approved for that
scope, add it to `FIREBIM_SCOPE` and the call succeeds.

## Before you start: register your app

Every app needs its own registration. Sign in to the FireBIM web app, open **Developer** and create an app (for the
first four examples) or a service account (for the scripts). Each example's README lists the values to enter. You get
a client id, and for confidential apps and secret-based service accounts also a secret, shown once.

Put these values in a `.env` file next to the example; each folder has a `.env.example` to copy. Never commit
`.env`, a secret or a private key: the repository's `.gitignore` excludes them. A browser, desktop or command-line
app has no secret at all, because anything shipped to users can be read by them.

## Environments

Every example reads its addresses from environment variables and uses production unless told otherwise. The
endpoints themselves come from the issuer's discovery document (`<issuer>/.well-known/openid-configuration`), so no
example contains an endpoint path.

| Variable | Production (default) | Staging |
| --- | --- | --- |
| `FIREBIM_ISSUER` | `https://auth.firebim.org/realms/firebim` | `https://auth.staging.firebim.org/realms/firebim` |
| `FIREBIM_API_URL` | `https://api.firebim.org` | `https://api.staging.firebim.org` |
| Web app with the developer page | `https://app.firebim.org` | `https://app.staging.firebim.org` |

Staging is a separate system with its own accounts and apps: register there too if you want to test against it. In
the web frontend example the variables start with `VITE_` (for example `VITE_FIREBIM_ISSUER`).

## Scopes

A scope is a permission your app asks for, such as `models:read`. The user sees them on the consent screen. Ask only
for what your app needs. The full list, with a description of each, is on the developer page.

Each scope belongs to one of three tiers:

- **Open:** any registered app can ask for it. Almost every scope is open.
- **Approval required:** only apps that FireBIM has approved can get it.
- **First-party only:** only the official FireBIM web app can get it, for example administration. No other app can
  obtain these, even with the user's consent.

If your app asks for a scope it may not have, the whole sign-in or token request fails with `invalid_scope`. FireBIM
does not quietly leave the scope out, so check the scopes in your request against the ones your app has.

## Unapproved and approved apps

A new app works at once, with limits:

| | Unapproved app | Approved app |
| --- | --- | --- |
| Scopes | Open scopes only | Open scopes, plus the approval-required scopes granted in the review |
| Users | A limited number of users | No limit |
| Consent screen | Shows an "unverified app" warning | No warning |

To lift the limits, ask for approval on your app's page under **Developer**. FireBIM reviews it by hand. You give
your app's name, logo, homepage, privacy policy and support and security contacts, a sentence on why the app needs
each approval-required scope, and accept the API terms. Redirect URIs must be HTTPS without wildcards (loopback
addresses for desktop apps excepted). Adding approval-required scopes later starts a new review.

## Errors your app should handle

Access tokens last about 5 minutes. Each example shows how to handle these cases:

| What happens | How you see it | What to do |
| --- | --- | --- |
| The access token has expired | The API answers 401 | Get a new one with the refresh token (users) or a new token request (service accounts), then retry once. The libraries do most of this |
| A scope is refused | `invalid_scope` from the sign-in or the token endpoint | Ask only for the scopes your app has; for approval-required scopes, ask for approval |
| The API needs a scope your token lacks | The API answers 403 with the code `INSUFFICIENT_SCOPE` and `WWW-Authenticate: Bearer error="insufficient_scope"` | Tell the user that part is not available, or ask for the scope at the next sign-in |
| Your app is suspended, or has reached the user limit of unapproved apps | The API answers 403 with another code, such as `CLIENT_SUSPENDED` or `APP_USER_CAP_REACHED` | Show the user the API's `detail`; signing in again does not help |
| The user's sign-in through their company is more than 24 hours old | The API answers 401 with the code `REAUTH_REQUIRED` | See [Company sign-ins last a day](#company-sign-ins-last-a-day) |
| The user withdrew your app's access, or their session ended | Refreshing fails with `invalid_grant` | Drop the saved tokens and ask the user to sign in again; they will see the consent screen again |
| The user declined on the consent screen | `access_denied` at the redirect | Tell the user the app cannot work without it |

The API's error responses are JSON with a `detail` for people and a `code` for your program, for example
`{"detail": "This app is suspended", "code": "CLIENT_SUSPENDED"}`.

Users see the apps they have allowed under **Apps you have approved** in the account menu of the FireBIM web app,
and can withdraw access there at any time.

## Company sign-ins last a day

When a user signed in through their company's sign-in, FireBIM accepts their tokens for 24 hours after that sign-in,
in every app. After that every API call answers:

```
401
WWW-Authenticate: Bearer error="insufficient_user_authentication", error_description="A more recent sign-in through your company is required", max_age="86400"
{"detail": "...", "code": "REAUTH_REQUIRED", "max_age": 86400}
```

Refreshing the token does not help, and a saved login (`offline_access`) also works only for those 24 hours. Send
the user through the authorization request again with `max_age` from the answer and `login_hint` set to the user's
address (the `email` claim of the ID token). Without `login_hint` the user lands on a password page they cannot pass.
While they are still signed in at their company, this shows no page.

| Kind of app | What it does |
| --- | --- |
| Web app in the browser, web app with a backend, desktop app | Signs the user in again with `max_age` and `login_hint` |
| Command-line tool (device flow) | The device flow cannot ask for a fresh sign-in. The tool asks the user to sign in again in their browser, for example by opening the FireBIM web app, and then to repeat the device sign-in in that browser |
| Script or server with a service account | Not affected: client credentials have no user sign-in. Use a service account for anything unattended |

## Without a library: client credentials with curl

For a language without an example here, this is the whole protocol for a service account with a secret. It needs
`curl` and `jq`.

```bash
ISSUER=https://auth.firebim.org/realms/firebim
API=https://api.firebim.org

# 1. Find the token endpoint in the discovery document.
TOKEN_ENDPOINT=$(curl -s "$ISSUER/.well-known/openid-configuration" | jq -r .token_endpoint)

# 2. Get an access token. The client id and secret go in HTTP Basic authentication.
ACCESS_TOKEN=$(curl -s -u "${FIREBIM_CLIENT_ID}:${FIREBIM_CLIENT_SECRET}" \
  -d grant_type=client_credentials -d scope=models:read \
  "$TOKEN_ENDPOINT" | jq -r .access_token)

# 3. Call the API with it. When it expires (expires_in, in seconds), repeat step 2.
curl -s -H "Authorization: Bearer $ACCESS_TOKEN" "$API/users/me"
```

If step 2 fails, the response is JSON with `error` and `error_description`, for example `invalid_client` for a wrong
secret or `invalid_scope` for a scope the service account does not have.

## Planned: CI jobs without a secret

Workload identity federation will let a CI job or a Kubernetes workload use the token its platform already issues
instead of a stored secret. It is planned, and an example will follow when it exists. Until then, use an organization
service account with a [key pair](script-key-pair/) or a [secret](script-secret/) kept in your CI system's secret
store.

## Testing against a local FireBIM stack

This is for FireBIM's own developers. A local stack at `https://*.firebim.localhost:8443` uses a self-signed
certificate. Set the issuer and API address to the local ones, and point Python at the certificate. Browsers and .NET
use the operating system's certificate store instead, so the certificate must be trusted there; on macOS, .NET needs
it trusted for all uses, not only for SSL.

```bash
export FIREBIM_ISSUER=https://auth.firebim.localhost:8443/realms/firebim
export FIREBIM_API_URL=https://api.firebim.localhost:8443
export SSL_CERT_FILE=/path/to/firebim-localhost.crt REQUESTS_CA_BUNDLE=/path/to/firebim-localhost.crt
```
