#!/bin/bash
set -e

if [ -f .env ]; then
    source .env
fi

PROJECT_ID=${1:-${GOOGLE_CLOUD_PROJECT}}
SERVICE_NAME=${2:-"a2ui-travel-planner-cloudrun"}
MODEL_NAME=${3:-"gemini-3.5-flash-lite"}

if [ -z "$PROJECT_ID" ]; then
    echo "Error: PROJECT_ID is required. Set GOOGLE_CLOUD_PROJECT in .env or pass as 1st argument."
    exit 1
fi

ENGINE_ID=${GE_APP_ID}
if [ -z "$ENGINE_ID" ]; then
    echo "Error: GE_APP_ID is required. Set GE_APP_ID in .env or shell."
    exit 1
fi

# Cloud Run region. Do NOT reuse GOOGLE_CLOUD_LOCATION here — that is set to
# "global" for the Gemini model endpoint, which is not a Cloud Run region.
REGION=${CLOUDRUN_REGION:-"us-central1"}
MEMORY="1Gi"

echo "Deploying '$SERVICE_NAME' to project '$PROJECT_ID' (region $REGION, model $MODEL_NAME)..."

gcloud run deploy "$SERVICE_NAME" \
  --source . \
  --project "$PROJECT_ID" \
  --region "$REGION" \
  --memory "$MEMORY" \
  --no-allow-unauthenticated \
  --set-env-vars=GOOGLE_CLOUD_PROJECT="$PROJECT_ID",GOOGLE_CLOUD_LOCATION="$REGION",GOOGLE_GENAI_USE_VERTEXAI=TRUE,MODEL="$MODEL_NAME",GOOGLE_PYTHON_PACKAGE_MANAGER=uv

SERVICE_URL=$(gcloud run services describe "$SERVICE_NAME" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --format='value(status.url)')

echo "Updating AGENT_URL=$SERVICE_URL"
gcloud run services update "$SERVICE_NAME" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --update-env-vars=AGENT_URL="$SERVICE_URL"

echo "Done Cloud Run Deployment. Agent URL: ${SERVICE_URL}"

TOKEN=$(gcloud auth print-access-token)
ENDPOINT="https://discoveryengine.googleapis.com/v1alpha/projects/${PROJECT_ID}/locations/global/collections/default_collection/engines/${ENGINE_ID}/assistants/default_assistant/agents"

CARD_JSON=$(cat <<EOF
{
  "protocolVersion": "0.3.0",
  "name": "travel-planner-cloudrun-agent",
  "description": "Plans Japan travel by grounding spot information in Google Maps and rendering A2UI cards.",
  "url": "${SERVICE_URL}",
  "version": "1.0.0",
  "capabilities": {
    "streaming": true,
    "extensions": [
      {
        "uri": "https://a2ui.org/a2a-extension/a2ui/v0.8",
        "description": "Ability to render A2UI v0.8",
        "required": false,
        "params": {
          "supportedCatalogIds": [
            "https://a2ui.org/specification/v0_8/standard_catalog_definition.json"
          ]
        }
      },
      {
        "uri": "https://a2ui.org/a2a-extension/a2ui/v0.9.1",
        "description": "Ability to render A2UI v0.9.1",
        "required": false,
        "params": {
          "supportedCatalogIds": [
            "https://a2ui.org/specification/v0_9_1/standard_catalog_definition.json"
          ]
        }
      }
    ]
  },
  "skills": [
    {
      "id": "plan_travel",
      "name": "Japan Travel Planner",
      "description": "Find Japanese travel spots via Google Maps grounding and render rich A2UI cards with their details.",
      "tags": ["travel", "japan", "sightseeing", "maps"],
      "examples": [
        "Find temples in Kyoto",
        "Sightseeing in Tokyo",
        "Tell me about Fushimi Inari Shrine"
      ]
    }
  ],
  "defaultInputModes": ["text/plain"],
  "defaultOutputModes": ["text/plain"]
}
EOF
)

# Export variables for python subshell
export TOKEN ENDPOINT CARD_JSON PROJECT_ID AGENT_AUTHORIZATION CLOUDRUN_AGENT_AUTHORIZATION

echo "Registering / Updating Agent with Gemini Enterprise..."
python3 -c '
import os, json, requests
token = os.environ["TOKEN"]
endpoint = os.environ["ENDPOINT"]
card_json = os.environ["CARD_JSON"]
project_id = os.environ["PROJECT_ID"]
# One authorization resource can only be attached to one GE agent, so the
# Cloud Run agent needs its own (AGENT_AUTHORIZATION is used by the Agent
# Engine registration).
auth = os.environ.get("CLOUDRUN_AGENT_AUTHORIZATION", "")

headers = {
    "Authorization": f"Bearer {token}",
    "Content-Type": "application/json",
    "X-Goog-User-Project": project_id,
}

display_name = "Travel Planner (A2UI Cloud Run)"
description = "Japan travel planner hosted on Cloud Run."

list_resp = requests.get(endpoint, headers=headers)
existing_agent_name = None
if list_resp.status_code == 200:
    for agent in list_resp.json().get("agents", []):
        if agent.get("displayName") == display_name:
            existing_agent_name = agent.get("name")
            break

payload = {
    "displayName": display_name,
    "description": description,
    "a2aAgentDefinition": {"jsonAgentCard": card_json},
}
if auth:
    payload["authorizationConfig"] = {
        "agentAuthorization": auth,
        "toolAuthorizations": [auth]
    }

if existing_agent_name:
    patch_url = f"https://discoveryengine.googleapis.com/v1alpha/{existing_agent_name}"
    resp = requests.patch(patch_url, headers=headers, json=payload, params={"updateMask": "a2aAgentDefinition,displayName,description,authorizationConfig"})
    print("✓ Cloud Run Agent updated with Gemini Enterprise:", resp.status_code, resp.text)
else:
    payload["name"] = "a2ui_cloudrun_agent"
    resp = requests.post(endpoint, headers=headers, json=payload)
    print("✓ Cloud Run Agent registered with Gemini Enterprise:", resp.status_code, resp.text)
'