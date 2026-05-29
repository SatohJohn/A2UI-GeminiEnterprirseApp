#!/bin/bash
set -e

if [[ "$#" -lt 2 ]]; then
    echo "Usage: $0 <PROJECT_ID> <SERVICE_NAME> [MODEL_NAME]"
    echo "MODEL_NAME can be 'gemini-2.5-pro' or 'gemini-2.5-flash' (default)."
    exit 1
fi

PROJECT_ID=$1
SERVICE_NAME=$2
MODEL_NAME=${3:-"gemini-2.5-pro"}

if [[ "$MODEL_NAME" != "gemini-2.5-pro" && "$MODEL_NAME" != "gemini-2.5-flash" ]]; then
    echo "Invalid model name. Use 'gemini-2.5-pro' or 'gemini-2.5-flash'."
    exit 1
fi

REGION="us-central1"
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

echo "Done. Agent URL: ${SERVICE_URL}"


curl -X POST -H "Authorization: Bearer $(gcloud auth print-access-token)" \
-H "Content-Type: application/json" https://discoveryengine.googleapis.com/v1alpha/projects/PROJECT_NUMBER/locations/LOCATION/collections/default_collection/engines/ENGINE_ID/assistants/default_assistant/agents \
-d '{
"name": "travel-planner-agent",
"displayName": "Travel Planner (A2UI Cloud Run)",
"description": ".",
"a2aAgentDefinition": {
  "jsonAgentCard": "{\"protocolVersion\": \"0.3.0\", \"name\": \"travel-planner-agent\", \"description\": \"This is a test agent which lists the contacts.\", \"url\": \"AGENT_URL\", \"version\": \"1.0.0\", \"capabilities\": {\"streaming\": true, \"extensions\": [{\"uri\": \"https://a2ui.org/a2a-extension/a2ui/v0.8\", \"description\": \"Ability to render A2UI\", \"required\": false, \"params\": {\"supportedCatalogIds\": [\"https://a2ui.org/specification/v0_8/standard_catalog_definition.json\"]}}]}, \"skills\": [], \"defaultInputModes\": [\"text/plain\"], \"defaultOutputModes\": [\"text/plain\"]}"
}
}'