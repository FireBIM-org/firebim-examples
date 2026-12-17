# Script with a key pair

An unattended script that calls the FireBIM API as a service account, authenticating with a key pair instead of a
secret (client credentials with `private_key_jwt`, RFC 7523). Python with [Authlib](https://docs.authlib.org/) and
[joserfc](https://jose.authlib.org/).

FireBIM only ever holds your public key. Each token request carries a short-lived JWT signed with the private key, so
nothing reusable crosses the network. Prefer this over a [client secret](../script-secret/) when the script runs
somewhere you control, such as your own server.

## Create a key and register a service account

1. Create the key pair:

   ```bash
   uv run make_key.py
   ```

   It writes the private key to `private-key.json`, readable only by you, and prints the public key.
2. Sign in at [app.firebim.org](https://app.firebim.org), open **Developer**, then **Service accounts**.
3. Create a service account with the authentication method **Key pair**, paste the printed public key and choose the
   scopes the script needs, for example `models:read`.
4. Copy the client id.

To change keys without downtime, create a second key with `uv run make_key.py private-key-2.json`. Use **Replace
keys** on the service account with a JWKS that holds both public keys (both entries in one `keys` list), point
`FIREBIM_PRIVATE_KEY_FILE` at the new file, then replace the keys again with only the new one.

**Personal or organization service account.** A personal service account acts as you: it sees what you see and stops
working when your account is disabled or you leave the organization. An organization service account belongs to the
organization, has only the roles the organization gives it, and keeps working when people leave. Use an organization
service account for anything the organization depends on.

## Run it

```bash
cp .env.example .env        # then fill in FIREBIM_CLIENT_ID
uv run --env-file .env script.py
```

Without [uv](https://docs.astral.sh/uv/): `pip install authlib joserfc requests`, set the variables from
`.env.example` in your environment and run `python script.py`.

Never commit the private key or paste it anywhere. The repository's `.gitignore` excludes `private-key*.json`, `*.pem`
and `.env`.

## What it shows

| Situation | What the script does |
| --- | --- |
| The access token expires (after about 5 minutes) | Authlib signs a new assertion and fetches a new token before the next request |
| The API answers 401 all the same | It fetches a new token and retries once |
| A scope is refused at the token endpoint (`invalid_scope`) | It stops and says so; ask only for scopes the service account has |
| The key is not registered, or the account is suspended or deleted (`invalid_client`) | It stops and says so |
| The API answers 403 | It prints the reason: the token lacks a scope the endpoint needs |
