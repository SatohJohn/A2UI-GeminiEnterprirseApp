"""Deploy the Drive debug agent (debug_agent.py) to Vertex AI Agent Engine
and register it with Gemini Enterprise as a separate agent.

Creates a NEW reasoning engine unless DEBUG_REASONING_ENGINE_RESOURCE is set.
"""

import json
import os
import sys

# Run from this file's directory so `extra_packages=["debug_agent.py"]` and
# `import debug_agent` resolve regardless of where the script is invoked from.
_HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(_HERE)
sys.path.insert(0, _HERE)

from a2a.types import AgentSkill
import debug_agent
from dotenv import load_dotenv
from google.auth import default
from google.auth.transport.requests import Request
from google.genai import types
import httpx
import requests
import vertexai
from vertexai.preview.reasoning_engines import A2aAgent
from vertexai.preview.reasoning_engines.templates.a2a import create_agent_card

load_dotenv()


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Environment variable {name} is required.")
    return value


PROJECT_ID = _require_env("GOOGLE_CLOUD_PROJECT")
LOCATION = os.environ.get("REASONING_ENGINE_LOCATION", "us-central1")
STAGING_BUCKET = os.environ.get(
    "STAGING_BUCKET", f"gs://{PROJECT_ID}-agent-engine-staging"
)
GE_APP_ID = _require_env("GE_APP_ID")
AGENT_NAME = "drive_debug_agent"
DISPLAY_NAME = "Drive Debug Agent (A2A Agent Engine)"
DESCRIPTION = (
    "Debug agent to verify Gemini Enterprise -> Agent Engine OAuth token"
    " forwarding and Google Drive file saving."
)


def _bearer_token() -> str:
    credentials, _ = default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    credentials.refresh(Request())
    return credentials.token


def _register_on_gemini_enterprise(agent_card_json: str) -> dict:
    endpoint = (
        f"https://discoveryengine.googleapis.com/v1alpha/projects/{PROJECT_ID}/"
        f"locations/global/collections/default_collection/engines/{GE_APP_ID}/"
        "assistants/default_assistant/agents"
    )
    headers = {
        "Authorization": f"Bearer {_bearer_token()}",
        "Content-Type": "application/json",
        "X-Goog-User-Project": PROJECT_ID,
    }

    print("Checking for existing agents...")
    existing_agent_name = None
    list_resp = requests.get(endpoint, headers=headers)
    if list_resp.status_code == 200:
        for ge_agent in list_resp.json().get("agents", []):
            if ge_agent.get("displayName") == DISPLAY_NAME:
                existing_agent_name = ge_agent.get("name")
                break
    else:
        print(f"⚠ Failed to list existing agents ({list_resp.status_code}): {list_resp.text}")

    payload: dict = {
        "displayName": DISPLAY_NAME,
        "description": DESCRIPTION,
        "a2aAgentDefinition": {"jsonAgentCard": agent_card_json},
    }

    agent_authorization = os.environ.get("DEBUG_AGENT_AUTHORIZATION")
    if agent_authorization:
        payload["authorizationConfig"] = {
            "agentAuthorization": agent_authorization,
            "toolAuthorizations": [agent_authorization],
        }
        print(f"✓ Using AGENT_AUTHORIZATION: {agent_authorization}")
    else:
        print("⚠ AGENT_AUTHORIZATION not set — GE will likely get 401 calling Agent Engine.")

    if existing_agent_name:
        payload["name"] = existing_agent_name
        print(f"Found existing agent: {existing_agent_name}. Updating it...")
        patch_url = f"https://discoveryengine.googleapis.com/v1alpha/{existing_agent_name}"
        params = {
            "updateMask": "a2aAgentDefinition,displayName,description,authorizationConfig"
        }
        resp = requests.patch(patch_url, headers=headers, json=payload, params=params)
    else:
        payload["name"] = AGENT_NAME
        print("No existing agent found. Registering a new one...")
        resp = requests.post(endpoint, headers=headers, json=payload)

    if resp.status_code == 200:
        print("✓ Agent registered/updated with Gemini Enterprise.")
        return resp.json()
    print(f"✗ Registration failed ({resp.status_code}): {resp.text}")
    resp.raise_for_status()
    return {}


def register_only() -> None:
    """Fetches the card of the already-deployed debug engine and registers it
    with Gemini Enterprise, without redeploying."""
    runtime_name = _require_env("DEBUG_REASONING_ENGINE_RESOURCE")
    api_endpoint = f"{LOCATION}-aiplatform.googleapis.com"
    a2a_endpoint = f"https://{api_endpoint}/v1beta1/{runtime_name}/a2a/v1/card"
    headers = {
        "Authorization": f"Bearer {_bearer_token()}",
        "Content-Type": "application/json",
    }
    resp = httpx.get(a2a_endpoint, headers=headers, timeout=30)
    resp.raise_for_status()
    card_str = json.dumps(resp.json())
    print("✓ Agent card fetched from Agent Engine.")
    enterprise_agent = _register_on_gemini_enterprise(card_str)
    print(json.dumps(enterprise_agent, indent=2))


def main() -> None:
    api_endpoint = f"{LOCATION}-aiplatform.googleapis.com"
    vertexai.init(
        project=PROJECT_ID,
        location=LOCATION,
        api_endpoint=api_endpoint,
        staging_bucket=STAGING_BUCKET,
    )
    print(f"✓ Vertex AI initialized ({PROJECT_ID} / {LOCATION})")

    client = vertexai.Client(
        project=PROJECT_ID,
        location=LOCATION,
        http_options=types.HttpOptions(api_version="v1beta1"),
    )

    skill = AgentSkill(
        id="save_to_drive",
        name="Save text to Google Drive",
        description="Saves text content as a file on the user's Google Drive and reports auth debug info.",
        tags=["drive", "debug", "oauth"],
        examples=[
            "このメモをGoogle Driveに保存して",
            "What headers did you receive?",
        ],
    )

    base_agent_card = create_agent_card(
        agent_name="Drive Debug Agent",
        description=DESCRIPTION,
        skills=[skill],
        streaming=False,
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
    )

    a2a_agent = A2aAgent(
        agent_card=base_agent_card,
        agent_executor_builder=debug_agent.build_executor,
    )
    print("✓ Local A2aAgent constructed.")

    config = {
        "display_name": DISPLAY_NAME,
        "description": DESCRIPTION,
        "agent_framework": "google-adk",
        "staging_bucket": STAGING_BUCKET,
        "gcs_dir_name": "drive_debug_agent",
        "requirements": [
            "google-cloud-aiplatform[agent_engines,adk]",
            "google-adk>=2.5.0",
            "google-genai>=1.27.0",
            "python-dotenv>=1.1.0",
            "uvicorn",
            "a2a-sdk[http-server]>=0.3.25,<0.4.0",
            "cloudpickle>=3.1.2",
            "pydantic",
            "sse-starlette",
            "google-api-python-client",
        ],
        "http_options": {"api_version": "v1beta1"},
        "max_instances": 1,
        "extra_packages": ["debug_agent.py"],
        "env_vars": {
            "NUM_WORKERS": "1",
            "MODEL": os.environ.get("MODEL", "gemini-3.5-flash-lite"),
            "GOOGLE_CLOUD_LOCATION": os.environ.get("GOOGLE_CLOUD_LOCATION", "global"),
            "GOOGLE_GENAI_USE_VERTEXAI": "TRUE",
        },
    }

    existing = os.environ.get("DEBUG_REASONING_ENGINE_RESOURCE")
    if existing:
        client.agent_engines.update(name=existing, agent=a2a_agent, config=config)
        runtime_name = existing
        print(f"✓ Updated existing debug Agent Engine: {runtime_name}")
    else:
        remote_agent = client.agent_engines.create(agent=a2a_agent, config=config)
        runtime_name = remote_agent.api_resource.name
        print(f"✓ Debug Agent Engine deployed: {runtime_name}")
        print(f"  (set DEBUG_REASONING_ENGINE_RESOURCE={runtime_name} in .env for updates)")

    a2a_endpoint = f"https://{api_endpoint}/v1beta1/{runtime_name}/a2a/v1/card"
    headers = {
        "Authorization": f"Bearer {_bearer_token()}",
        "Content-Type": "application/json",
    }
    resp = httpx.get(a2a_endpoint, headers=headers, timeout=30)
    resp.raise_for_status()
    card = resp.json()
    card_str = json.dumps(card)
    print("✓ Agent card fetched from Agent Engine.")

    enterprise_agent = _register_on_gemini_enterprise(card_str)
    print("=" * 80)
    print(json.dumps(enterprise_agent, indent=2))


if __name__ == "__main__":
    if "--register-only" in sys.argv:
        register_only()
    else:
        main()
