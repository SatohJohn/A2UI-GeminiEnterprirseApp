"""Creates the authorization resource used by the Cloud Run agent registration.

Reads the OAuth client from client_secret.json and registers a Discovery
Engine authorization. A separate resource is needed because one authorization
resource can only be attached to one GE agent.

Run:
    GOOGLE_CLOUD_PROJECT=... GOOGLE_CLOUD_PROJECT_NUMBER=... \
        uv run python debug/create_cloudrun_auth.py
"""

import json
import os
import subprocess
import urllib.error
import urllib.request

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Environment variable {name} is required.")
    return value


PROJECT_NUMBER = _require_env("GOOGLE_CLOUD_PROJECT_NUMBER")
PROJECT_ID = _require_env("GOOGLE_CLOUD_PROJECT")
AUTH_ID = os.environ.get("CLOUDRUN_AUTH_ID", "travel-planner-cloudrun-auth")

secret = json.load(open(os.path.join(_REPO_ROOT, "client_secret.json")))["web"]
token = subprocess.check_output(["gcloud", "auth", "print-access-token"]).decode().strip()

body = {
    "name": f"projects/{PROJECT_NUMBER}/locations/global/authorizations/{AUTH_ID}",
    "serverSideOauth2": {
        "clientId": secret["client_id"],
        "clientSecret": secret["client_secret"],
        "authorizationUri": (
            "https://accounts.google.com/o/oauth2/v2/auth"
            "?response_type=code&access_type=offline&prompt=consent"
        ),
        "tokenUri": "https://oauth2.googleapis.com/token",
        "scopes": [
            "openid",
            "email",
            "profile",
            "https://www.googleapis.com/auth/cloud-platform",
            "https://www.googleapis.com/auth/drive",
        ],
    },
    "displayName": "Travel Planner CloudRun OAuth Config",
}

req = urllib.request.Request(
    f"https://discoveryengine.googleapis.com/v1alpha/projects/{PROJECT_NUMBER}"
    f"/locations/global/authorizations?authorizationId={AUTH_ID}",
    data=json.dumps(body).encode(),
    headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Goog-User-Project": PROJECT_ID,
    },
    method="POST",
)
try:
    resp = urllib.request.urlopen(req)
    created = json.loads(resp.read())
    created.get("serverSideOauth2", {}).pop("clientSecret", None)
    print("✓ Authorization created:")
    print(json.dumps(created, indent=2))
except urllib.error.HTTPError as e:
    print(f"✗ Failed ({e.code}): {e.read().decode()}")
