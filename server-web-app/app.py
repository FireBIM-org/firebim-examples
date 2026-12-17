# /// script
# requires-python = ">=3.11"
# dependencies = ["authlib>=1.6", "flask>=3.1", "requests>=2.32"]
# ///
"""A server-side web app that signs users in with FireBIM (authorization code with PKCE, as a confidential client)
and calls the FireBIM API for them. The tokens stay on the server; the browser only gets a session cookie."""

import os
import secrets
import threading
import time

import requests
from authlib.integrations.flask_client import OAuth, OAuthError
from flask import Flask, redirect, render_template_string, session, url_for

ISSUER = os.environ.get("FIREBIM_ISSUER", "https://auth.firebim.org/realms/firebim")
API_URL = os.environ.get("FIREBIM_API_URL", "https://api.firebim.org")
SCOPE = os.environ.get("FIREBIM_SCOPE", "openid models:read")

app = Flask(__name__)
app.secret_key = os.environ["FLASK_SECRET_KEY"]

# Tokens by session id. Kept in memory so the example stays small; a real app keeps them in its database or cache,
# encrypted, so they survive a restart and work with more than one server process.
TOKENS: dict[str, dict] = {}
# One lock per session, so that two requests of one session never refresh at the same time. With more than one server
# process, use a lock they share instead, for example a row lock in the database that holds the tokens.
LOCKS: dict[str, threading.Lock] = {}


def current_token() -> dict | None:
    return TOKENS.get(session.get("sid", ""))


def forget_tokens() -> None:
    sid = session.pop("sid", "")
    TOKENS.pop(sid, None)
    LOCKS.pop(sid, None)


oauth = OAuth(app)
oauth.register(
    "firebim",
    client_id=os.environ["FIREBIM_CLIENT_ID"],
    client_secret=os.environ["FIREBIM_CLIENT_SECRET"],
    server_metadata_url=f"{ISSUER}/.well-known/openid-configuration",
    client_kwargs={"scope": SCOPE, "code_challenge_method": "S256"},
)

PAGE = """<!doctype html>
<title>FireBIM server-side example</title>
<h1>FireBIM server-side example</h1>
{% if message %}<p><strong>{{ message }}</strong></p>{% endif %}
{% if me %}
  <p>Signed in as {{ me.username }} with the scopes {{ me.scopes | join(", ") }}.</p>
  {% if models is none %}<p>This app may not read your IFC models.</p>
  {% else %}<p>{{ models | length }} IFC models: {{ models | map(attribute="filename") | join(", ") }}</p>{% endif %}
  {% if demo is none %}<p>The approved-apps demo needs the scope demo:approved, which only approved apps can get.</p>
  {% else %}<p>Approved apps only: {{ demo.message }}</p>{% endif %}
{% endif %}
{% if signed_in %}
  <form method="post" action="{{ url_for('logout') }}"><button>Sign out</button></form>
{% else %}
  <p><a href="{{ url_for('login') }}">Sign in with FireBIM</a></p>
{% endif %}
"""


def signed_out_page(message: str):
    forget_tokens()
    return render_template_string(PAGE, message=message)


class SignInAgain(Exception):
    """The user's tokens no longer work: they withdrew this app's access, or their FireBIM session ended."""


class CompanySignInExpired(Exception):
    """The user signed in through their company more than a day ago; refreshing does not help (see the README)."""

    def __init__(self, max_age: int):
        self.max_age = max_age


class Refused(Exception):
    """The API refused the request (403), for example because this app is suspended or has reached its user limit."""

    def __init__(self, detail: str, code: str | None):
        super().__init__(detail)
        self.code = code


def access_token() -> str:
    """An access token of this session that has not expired, refreshed first when needed. FireBIM rotates refresh
    tokens: each works once, and sending one a second time ends the sign-in. So refresh under the session's lock, and
    read the stored token only once holding it: another request may have refreshed it meanwhile."""
    sid = session.get("sid", "")
    with LOCKS.setdefault(sid, threading.Lock()):
        token = TOKENS.get(sid)
        if token is None:
            raise SignInAgain
        if token["expires_at"] < time.time() + 30:
            try:
                new = oauth.firebim.fetch_access_token(grant_type="refresh_token", refresh_token=token["refresh_token"])
            except OAuthError as error:
                if error.error == "invalid_grant":
                    raise SignInAgain from error
                raise
            # Keep what the refresh response leaves out, such as the user's details from the sign-in.
            token = TOKENS[sid] = {**token, **new}
        return token["access_token"]


def api_get(path: str):
    """The response body. Raises SignInAgain, CompanySignInExpired, or Refused when the API refuses the request."""
    response = requests.get(f"{API_URL}{path}", headers={"Authorization": f"Bearer {access_token()}"}, timeout=30)
    if response.status_code not in (401, 403):
        response.raise_for_status()
        return response.json()
    # Every refusal from the API has a JSON body with "detail" and a "code" that says why.
    error = response.json() if "json" in response.headers.get("Content-Type", "") else {}
    if response.status_code == 401 and error.get("code") == "REAUTH_REQUIRED":
        raise CompanySignInExpired(error.get("max_age", 86400))
    if response.status_code == 401:
        raise SignInAgain
    raise Refused(error.get("detail", response.reason), error.get("code"))


def api_get_if_allowed(path: str):
    """Like api_get, but None when the token lacks a scope this endpoint needs: that part of the app is not available.
    Any other refusal concerns the whole app or account, and is raised."""
    try:
        return api_get(path)
    except Refused as error:
        if error.code == "INSUFFICIENT_SCOPE":
            return None
        raise


@app.route("/")
def index():
    if not current_token():
        return render_template_string(PAGE)
    try:
        me = api_get("/users/me")
        models = api_get_if_allowed("/ifc-models")
        demo = api_get_if_allowed("/demo/approved")
    except SignInAgain:
        return signed_out_page("Your FireBIM session has ended. Please sign in again.")
    except CompanySignInExpired as error:
        # Authorize again with max_age, and with the user's address as login_hint: without it the user lands on a
        # password page instead of their company's sign-in. While they are signed in at their company, there is no page.
        session["fresh_sign_in"] = {"max_age": error.max_age, "login_hint": current_token()["userinfo"].get("email")}
        return signed_out_page("FireBIM needs a more recent sign-in through your company. Please sign in again.")
    except Refused as error:
        # For example "This app is suspended": signing in again does not help, so show what the API said.
        return render_template_string(PAGE, message=f"FireBIM refused this app: {error}", signed_in=True)
    return render_template_string(PAGE, me=me, models=models, demo=demo, signed_in=True)


@app.route("/login")
def login():
    # After a refused company sign-in, ask for a fresh one (max_age and login_hint, set in index).
    return oauth.firebim.authorize_redirect(url_for("callback", _external=True), **session.pop("fresh_sign_in", {}))


@app.route("/callback")
def callback():
    try:
        token = oauth.firebim.authorize_access_token()
    except OAuthError as error:
        if error.error == "access_denied":
            return signed_out_page("You did not allow this app to use your FireBIM account.")
        if error.error == "invalid_scope":
            # This app asked for a scope it has not been granted (for example, one that needs approval).
            return signed_out_page(f"FireBIM refused a scope this app asked for: {error.description}")
        raise
    session["sid"] = secrets.token_urlsafe(32)
    TOKENS[session["sid"]] = token
    return redirect(url_for("index"))


@app.post("/logout")
def logout():
    token = current_token()
    forget_tokens()
    if not token:
        return redirect(url_for("index"))
    # Also end the session at FireBIM, then come back here.
    return oauth.firebim.logout_redirect(url_for("index", _external=True), id_token_hint=token["id_token"])


if __name__ == "__main__":
    # Flask's development server. In production, run the app behind HTTPS with a production WSGI server.
    app.run(port=int(os.environ.get("PORT", "5001")))
