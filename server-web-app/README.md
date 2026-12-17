# Server-side web app

A web app with its own backend that signs users in with FireBIM and calls the FireBIM API for them: authorization
code with PKCE as a confidential client. Python with [Flask](https://flask.palletsprojects.com/) and
[Authlib](https://docs.authlib.org/).

The tokens stay on the server. The browser only gets a session cookie, and the client secret never leaves the server.
This is the safest choice for a web app that has a backend anyway.

## Register your app

1. Sign in at [app.firebim.org](https://app.firebim.org) and open **Developer**.
2. Create an app of the type **Confidential** with the scopes it needs, for example `models:read`, and
   - redirect URI: `http://localhost:5001/callback`
   - post-logout redirect URI: `http://localhost:5001/`

   Plain `http` is accepted only for `localhost` and `127.0.0.1`, for development. In production these are your site's
   HTTPS addresses, for example `https://example.com/callback`.
3. Copy the client id and the secret. The secret is shown only once.

## Run it

```bash
cp .env.example .env        # then fill in the client id, the secret and FLASK_SECRET_KEY
uv run --env-file .env app.py
```

Then open <http://localhost:5001>. Without [uv](https://docs.astral.sh/uv/): `pip install authlib flask requests`, set
the variables from `.env.example` in your environment and run `python app.py`.

The example keeps tokens in a dictionary in memory, so they are lost when it restarts. A real app stores them in its
database or cache, encrypted, and runs behind HTTPS with a production web server. FireBIM rotates refresh tokens: each
one works once, and using an old one again ends that sign-in. So the example stores the new tokens after each refresh,
and refreshes under a lock per session, so that two requests of one user never refresh at the same time. With more
than one server process, that lock must be one they share, for example in the database that holds the tokens.

## What it shows

| Situation | What the app does |
| --- | --- |
| The access token expires (after about 5 minutes) | The app refreshes it before the next API call, one refresh per session at a time, and stores the new tokens |
| The user withdrew the app's access, or the session at FireBIM ended | The refresh fails with `invalid_grant`, or the API answers 401; the app forgets the tokens and asks the user to sign in again |
| A scope is refused (`invalid_scope`) | The sign-in returns with that error and the app says so |
| The user declines on the consent screen (`access_denied`) | It says so |
| The API answers 403 `INSUFFICIENT_SCOPE`, for example for `GET /demo/approved` in an unapproved app | It says the data is not available to this app |
| The API answers 403 with another code, for example because the app is suspended | It shows the API's reason and stops |
| The user's company sign-in is more than 24 hours old (401 `REAUTH_REQUIRED`) | It asks the user to sign in again; that sign-in sends `max_age` and `login_hint` |
| Sign out | It forgets the tokens and ends the session at FireBIM |
