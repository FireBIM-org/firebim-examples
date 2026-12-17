# Desktop app with a loopback redirect

A desktop app that signs the user in through the system browser and calls the FireBIM API as that user:
authorization code with PKCE on a loopback redirect, as RFC 8252 describes for native apps. C# on .NET 10 with
[Duende.IdentityModel.OidcClient](https://github.com/DuendeSoftware/foss) (Apache 2.0), formerly
`IdentityModel.OidcClient`.

The app opens the user's browser at FireBIM's sign-in page and listens on `http://127.0.0.1` on a free port. After
sign-in the browser comes back to that address with a code, which the library exchanges for tokens. The same
approach works for plugins in desktop software such as Revit. The example is a console app so that it runs on any
system; a GUI app does the same in its sign-in button.

Use the system browser, not an embedded web view: the user's existing FireBIM session and password manager work
there, and the app cannot read what the user types.

## Register your app

1. Sign in at [app.firebim.org](https://app.firebim.org) and open **Developer**.
2. Create an app of the type **Public** with the scopes it needs, for example `models:read`, and
   - redirect URI: `http://127.0.0.1/callback/`
   - post-logout redirect URI: `http://127.0.0.1/callback/`

   Leave the port out: FireBIM accepts any port on a loopback redirect URI.
3. Copy the client id. A desktop app has no secret: anyone can read one out of the program, so never put one in it.

## Run it

```bash
cp .env.example .env        # then fill in FIREBIM_CLIENT_ID
set -a && . ./.env && set +a
dotnet run
```

In PowerShell, set the variable with `$env:FIREBIM_CLIENT_ID = "..."` before `dotnet run`.

## What it shows

| Situation | What the app does |
| --- | --- |
| The access token expires (after about 5 minutes) | The library's handler gets a 401, refreshes the token and sends the request again |
| The user withdrew the app's access, or the session ended | The refresh fails, the API still answers 401; the app asks the user to sign in again |
| A scope is refused (`invalid_scope`) | It says so; ask only for scopes your app has been granted |
| The user declines on the consent screen (`access_denied`) | It says so |
| The API answers 403, for example for `GET /demo/approved` in an unapproved app | It says the data is not available to this app |
| The user's company sign-in is more than 24 hours old (401 `REAUTH_REQUIRED`) | It signs the user in again through the browser with `max_age` and `login_hint` |
| Sign out (`q`) | It ends the session at FireBIM through the browser |

The example keeps the tokens in memory, so the user signs in again each time the app starts. To keep the login, store
the refresh token with the operating system's protection (the Windows Data Protection API or the macOS keychain),
never in a plain file next to the app.
