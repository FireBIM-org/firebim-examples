# /// script
# requires-python = ">=3.11"
# dependencies = ["authlib>=1.6", "flask>=3.1", "requests>=2.32"]
# ///
"""A server-side web app that signs users in with FireBIM (authorization code with PKCE, as a confidential client)
and calls the FireBIM API for them. The tokens stay on the server; the browser only gets a session cookie."""

import os
import secrets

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


def current_token() -> dict | None:
    return TOKENS.get(session.get("sid", ""))


def save_token(token: dict, **_) -> None:
    TOKENS[session["sid"]] = token


oauth = OAuth(app)
oauth.register(
    "firebim",
    client_id=os.environ["FIREBIM_CLIENT_ID"],
    client_secret=os.environ["FIREBIM_CLIENT_SECRET"],
    server_metadata_url=f"{ISSUER}/.well-known/openid-configuration",
    client_kwargs={"scope": SCOPE, "code_challenge_method": "S256"},
    # Authlib refreshes an expired token before a request and hands the new one to update_token. FireBIM rotates
    # refresh tokens: each works once, so always store the new token and use it from then on.
    update_token=save_token,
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
    TOKENS.pop(session.pop("sid", ""), None)
    return render_template_string(PAGE, message=message)


class SignInAgain(Exception):
    """The user's tokens no longer work: they withdrew this app's access, or their FireBIM session ended."""


class Refused(Exception):
    """The API refused the request (403), for example because this app is suspended or has reached its user limit."""

    def __init__(self, detail: str, code: str | None):
        super().__init__(detail)
        self.code = code


def api_get(path: str):
    """The response body. Raises SignInAgain or Refused when the API refuses the request."""
    try:
        # Pass the stored token each time, so that a call after a refresh uses the new refresh token.
        response = oauth.firebim.get(f"{API_URL}{path}", token=current_token(), timeout=30)
    except OAuthError as error:
        if error.error == "invalid_grant":
            raise SignInAgain from error
        raise
    if response.status_code == 401:
        raise SignInAgain
    if response.status_code == 403:
        # Every refusal from the API has a JSON body with "detail" and a "code" that says why.
        error = response.json() if "json" in response.headers.get("Content-Type", "") else {}
        raise Refused(error.get("detail", response.reason), error.get("code"))
    response.raise_for_status()
    return response.json()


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
    except Refused as error:
        # For example "This app is suspended": signing in again does not help, so show what the API said.
        return render_template_string(PAGE, message=f"FireBIM refused this app: {error}", signed_in=True)
    return render_template_string(PAGE, me=me, models=models, demo=demo, signed_in=True)


@app.route("/login")
def login():
    return oauth.firebim.authorize_redirect(url_for("callback", _external=True))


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
    save_token(token)
    return redirect(url_for("index"))


@app.post("/logout")
def logout():
    token = current_token()
    TOKENS.pop(session.pop("sid", ""), None)
    if not token:
        return redirect(url_for("index"))
    # Also end the session at FireBIM, then come back here.
    return oauth.firebim.logout_redirect(url_for("index", _external=True), id_token_hint=token["id_token"])


if __name__ == "__main__":
    # Flask's development server. In production, run the app behind HTTPS with a production WSGI server.
    app.run(port=int(os.environ.get("PORT", "5001")))
