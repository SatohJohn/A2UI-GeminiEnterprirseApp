"""Deploy the travel planner to Vertex AI Agent Engine and register with Gemini Enterprise."""

import json
import os

from google.protobuf import json_format as _json_format

_orig_message_to_json = _json_format.MessageToJson
_orig_message_to_dict = _json_format.MessageToDict


def _message_to_json_patched(message, *args, **kwargs):
    if hasattr(message, "model_dump_json"):
        return message.model_dump_json()
    return _orig_message_to_json(message, *args, **kwargs)


def _message_to_dict_patched(message, *args, **kwargs):
    if hasattr(message, "model_dump"):
        return message.model_dump(mode="json", exclude_none=True)
    return _orig_message_to_dict(message, *args, **kwargs)


_json_format.MessageToJson = _message_to_json_patched
_json_format.MessageToDict = _message_to_dict_patched

from a2a.types import AgentSkill
import agent_engine_runtime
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
        raise RuntimeError(
            f"Environment variable {name} is required. Set it via .env or shell."
        )
    return value


PROJECT_ID = _require_env("GOOGLE_CLOUD_PROJECT")
LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1")
STAGING_BUCKET = os.environ.get(
    "STAGING_BUCKET", f"gs://{PROJECT_ID}-agent-engine-staging"
)
GE_APP_ID = _require_env("GE_APP_ID")
AGENT_NAME = "a2ui_travel_planner_agent"
DISPLAY_NAME = "Travel Planner (A2UI Agent Engine)"
DESCRIPTION = (
    "Japan travel planner with A2UI v0.8 rendering, hosted on Vertex AI"
    " Agent Engine."
)


def _bearer_token() -> str:
    credentials, _ = default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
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

    # Check if an agent with the same DISPLAY_NAME already exists
    print("Checking for existing agents...")
    existing_agent_name = None
    list_resp = requests.get(endpoint, headers=headers)
    if list_resp.status_code == 200:
        agents = list_resp.json().get("agents", [])
        for agent in agents:
            if agent.get("displayName") == DISPLAY_NAME:
                existing_agent_name = agent.get("name")
                break
    else:
        print(f"⚠ Failed to list existing agents ({list_resp.status_code}): {list_resp.text}")

    payload: dict = {
        "displayName": DISPLAY_NAME,
        "description": DESCRIPTION,
        "a2aAgentDefinition": {"jsonAgentCard": agent_card_json},
    }

    agent_authorization = os.environ.get("AGENT_AUTHORIZATION")
    if agent_authorization:
        # `agentAuthorization` (singular) is required for Agent Engine A2A
        # endpoints because Vertex AI rejects pure service-account calls
        # from GE. (`toolAuthorizations` is for tools the agent calls
        # on behalf of the user — a separate concern.)
        payload["authorizationConfig"] = {
            "agentAuthorization": agent_authorization,
            "toolAuthorizations": [agent_authorization]
        }
        print(f"✓ Using AGENT_AUTHORIZATION: {agent_authorization}")
    else:
        print(
            "⚠ AGENT_AUTHORIZATION env var not set. GE will likely receive 401"
            " when invoking the Agent Engine A2A endpoint."
        )

    if existing_agent_name:
        payload["name"] = existing_agent_name
        print(f"Found existing agent: {existing_agent_name}. Updating it...")
        patch_url = f"https://discoveryengine.googleapis.com/v1alpha/{existing_agent_name}"
        params = {
            "updateMask": "a2aAgentDefinition,displayName,description,authorizationConfig"
        }
        resp = requests.patch(patch_url, headers=headers, json=payload, params=params)
        if resp.status_code == 200:
            print("✓ Agent updated with Gemini Enterprise.")
            return resp.json()
        print(f"✗ Update failed ({resp.status_code}): {resp.text}")
        resp.raise_for_status()
    else:
        payload["name"] = AGENT_NAME
        print("No existing agent found. Registering a new one...")
        resp = requests.post(endpoint, headers=headers, json=payload)
        if resp.status_code == 200:
            print("✓ Agent registered with Gemini Enterprise.")
            return resp.json()
        print(f"✗ Registration failed ({resp.status_code}): {resp.text}")
        resp.raise_for_status()
    return {}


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
        id="plan_travel",
        name="Japan Travel Planner",
        description=(
            "Find Japanese travel spots via Google Maps grounding and render"
            " rich A2UI cards with their details."
        ),
        tags=["travel", "japan", "sightseeing", "maps"],
        examples=[
            "Find temples in Kyoto",
            "Sightseeing in Tokyo",
            "Tell me about Fushimi Inari Shrine",
        ],
    )

    base_agent_card = create_agent_card(
        agent_name="Japan Travel Planner",
        description=(
            "Plans Japan travel by grounding spot information in Google Maps"
            " and rendering A2UI cards."
        ),
        skills=[skill],
        streaming=False,
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
    )

    a2ui_agent = A2aAgent(
        agent_card=base_agent_card,
        agent_executor_builder=agent_engine_runtime.build_executor,
    )
    # a2ui_agent.set_up()  # set_up is called remotely on Agent Engine runtime
    print("✓ Local A2aAgent constructed.")

    config = {
        "display_name": DISPLAY_NAME,
        "description": DESCRIPTION,
        "agent_framework": "google-adk",
        "staging_bucket": STAGING_BUCKET,
        "gcs_dir_name": "travel_planner",
        "requirements": [
            "google-cloud-aiplatform[agent_engines,adk]",
            "google-adk>=1.28.0",
            "google-genai>=1.27.0",
            "python-dotenv>=1.1.0",
            "uvicorn",
            "a2a-sdk[http-server]>=0.3.25,<0.4.0",
            "cloudpickle>=3.1.2",
            "pydantic",
            "jsonschema>=4.0.0",
            "a2ui-agent-sdk>=0.4.0",
            "sse-starlette",
            "google-api-python-client",
        ],
        "http_options": {"api_version": "v1beta1"},
        "max_instances": 1,
        "extra_packages": [
            "a2a_compat.py",
            "agent.py",
            "agent_engine_runtime.py",
            "prompt_builder.py",
            "drive_tools.py",
            "examples",
        ],
        "env_vars": {
            "NUM_WORKERS": "1",
            "MODEL": os.environ.get("MODEL", "gemini-2.5-pro"),
            "GOOGLE_GENAI_USE_VERTEXAI": "TRUE",
        },
    }

    existing = os.environ.get("REASONING_ENGINE_RESOURCE")
    if existing:
        remote_agent = client.agent_engines.update(
            name=existing, agent=a2ui_agent, config=config
        )
        runtime_name = existing
        print(f"✓ Updated existing Agent Engine: {runtime_name}")
    else:
        remote_agent = client.agent_engines.create(agent=a2ui_agent, config=config)
        runtime_name = remote_agent.api_resource.name
        print(f"✓ Agent Engine deployed: {runtime_name}")

    a2a_endpoint = (
        f"https://{api_endpoint}/v1beta1/{runtime_name}/a2a/v1/card"
    )
    headers = {
        "Authorization": f"Bearer {_bearer_token()}",
        "Content-Type": "application/json",
    }
    resp = httpx.get(a2a_endpoint, headers=headers, timeout=30)
    resp.raise_for_status()
    card = resp.json()

    # Agent Engine's auto-generated card does not include A2UI capabilities yet;
    # inject them so Gemini Enterprise routes the request via A2UI v0.8.
    card["capabilities"] = {
        "streaming": False,
        "extensions": [
            {
                "uri": "https://a2ui.org/a2a-extension/a2ui/v0.8",
                "description": "Ability to render A2UI",
                "required": False,
                "params": {
                    "supportedCatalogIds": [
                        "https://a2ui.org/specification/v0_8/standard_catalog_definition.json"
                    ]
                },
            }
        ],
    }
    card_str = json.dumps(card)
    print("✓ A2UI extension injected into agent card.")

    enterprise_agent = _register_on_gemini_enterprise(card_str)
    print("=" * 80)
    print(json.dumps(enterprise_agent, indent=2))


if __name__ == "__main__":
    main()
