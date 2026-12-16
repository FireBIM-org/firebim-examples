# Script with a client secret

An unattended script that calls the FireBIM API as a service account. It gets its access token with the OAuth client
credentials grant, authenticating with a client secret. Python with [Authlib](https://docs.authlib.org/).

Use this for a nightly job or a server that runs without a person present. If a person runs the script on their own
computer, use the [command-line example](../cli-device/) instead, so the script acts as that person. If you can keep a
private key safer than a secret, use the [key-pair example](../script-key-pair/).

## Register a service account

1. Sign in at [app.firebim.org](https://app.firebim.org), open **Developer**, then **Service accounts**.
2. Create a service account with the authentication method **Client secret** and the scopes the script needs, for
   example `models:read`.
3. Copy the client id and the secret. The secret is shown only once; if you lose it, rotate it on the same page.

**Personal or organization service account.** A personal service account acts as you: it sees what you see and stops
working when your account is disabled or you leave the organization. An organization service account belongs to the
organization, has only the roles the organization gives it, and keeps working when people leave. Use an organization
service account for anything the organization depends on.

## Run it

```bash
cp .env.example .env        # then fill in FIREBIM_CLIENT_ID and FIREBIM_CLIENT_SECRET
uv run --env-file .env script.py
```

Without [uv](https://docs.astral.sh/uv/): `pip install authlib requests`, set the variables from `.env.example` in your
environment and run `python script.py`.

Keep the secret out of your code and out of git: in an environment variable, a secrets manager or your CI system's
secret store. The repository's `.gitignore` already excludes `.env`.

## What it shows

| Situation | What the script does |
| --- | --- |
| The access token expires (after about 5 minutes) | Authlib fetches a new one before the next request |
| The API answers 401 all the same | It fetches a new token and retries once |
| A scope is refused at the token endpoint (`invalid_scope`) | It stops and says so; ask only for scopes the service account has |
| The secret was rotated, or the account suspended or deleted (`invalid_client`) | It stops and says so |
| The API answers 403 | It prints the reason: the token lacks a scope the endpoint needs |
