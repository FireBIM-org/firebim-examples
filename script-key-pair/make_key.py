# /// script
# requires-python = ">=3.11"
# dependencies = ["joserfc>=1.0"]
# ///
"""Create a signing key pair: the private key goes to private-key.json, the public key is printed for registration."""

import json
import os
import sys
from pathlib import Path

from joserfc.jwk import ECKey

path = Path(sys.argv[1] if len(sys.argv) > 1 else "private-key.json")
if path.exists():
    sys.exit(f"{path} exists already; move it away first if you really want a new key.")

key = ECKey.generate_key("P-256", parameters={"alg": "ES256", "use": "sig"}, auto_kid=True)
# Readable by you only.
with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
    json.dump(key.as_dict(private=True), file)

print(f"Private key written to {path}. Keep it secret.\n")
print("Public key to paste on the developer page:\n")
print(json.dumps({"keys": [key.as_dict(private=False)]}, indent=2))
