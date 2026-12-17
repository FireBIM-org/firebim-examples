# Web frontend in the browser

A single-page app that signs the user in and calls the FireBIM API straight from the browser: authorization code with
PKCE as a public client. TypeScript with [oidc-client-ts](https://github.com/authts/oidc-client-ts) and
[Vite](https://vite.dev/) for the development server.

Use this when your app has no backend of its own. If it has one, the [server-side example](../server-web-app/) keeps
the tokens off the browser, which is safer.

## Register your app

1. Sign in at [app.firebim.org](https://app.firebim.org) and open **Developer**.
2. Create an app of the type **Public** with the scopes it needs, for example `models:read`, and
   - redirect URI: `http://localhost:5173/callback`
   - post-logout redirect URI: `http://localhost:5173/`
   - web origin: `http://localhost:5173`

   In production these are your site's HTTPS addresses. The web origin lets the browser call FireBIM from your site.
3. Copy the client id. A browser app has no secret: anything in it can be read by its users.

## Run it

```bash
cp .env.example .env        # then fill in VITE_FIREBIM_CLIENT_ID
npm install
npm run dev
```

Then open <http://localhost:5173>.

The tokens are held in memory only, never in `localStorage`, so after a reload the user signs in again; while the
FireBIM session lasts that is a quick redirect without a password. When you host the app, serve `index.html` for
`/callback` too.

## What it shows

| Situation | What the app does |
| --- | --- |
| The access token is about to expire (after about 5 minutes) | It refreshes the token before the next API call, one refresh at a time |
| The API answers 401 all the same | It refreshes and retries once |
| The user withdrew the app's access, or the FireBIM session ended | The refresh fails with `invalid_grant`; the app drops the tokens and asks the user to sign in again |
| A scope is refused (`invalid_scope`) | The sign-in returns with that error and the app says so |
| The user declines on the consent screen (`access_denied`) | It says so |
| The API answers 403 `INSUFFICIENT_SCOPE`, for example for `GET /demo/approved` in an unapproved app | It says the data is not available to this app |
| The API answers 403 with another code, for example because the app is suspended | It shows the API's reason and stops |
| The user's company sign-in is more than 24 hours old (401 `REAUTH_REQUIRED`) | It asks the user to sign in again; that sign-in sends `max_age` and `login_hint` |
| Sign out | It ends the session at FireBIM and comes back |
