"""Gemini Enterprise Direct API Integration Test.

Tests sending a message directly to the registered agent on Gemini Enterprise via A2A endpoint.
"""

import os
import sys
import json
import logging
import requests
import google.auth
from google.auth.transport.requests import Request

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("test_gemini_enterprise")

def test_gemini_enterprise():
    logger.info("=========================================")
    logger.info("Testing Gemini Enterprise Agent Endpoint")
    logger.info("=========================================")

    # Obtain GCP access token
    credentials, project = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    credentials.refresh(Request())
    token = credentials.token

    project_id = os.environ["GOOGLE_CLOUD_PROJECT"]  # set via .env or shell
    agent_engine_resource = os.environ["REASONING_ENGINE_RESOURCE"]

    # A2A Endpoint on Agent Engine as registered in Gemini Enterprise
    a2a_url = f"https://us-central1-aiplatform.googleapis.com/v1beta1/{agent_engine_resource}/a2a/v1/message:send"

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Goog-User-Project": project_id,
        "X-A2A-Extensions": "https://google.github.io/adk-docs/a2a/a2a-extension/"
    }

    # Prepare standard A2A message payload
    payload = {
        "message": {
            "message_id": "msg-test-ge-101",
            "role": "user",
            "parts": [
                {
                    "text": "京都の有名な寺院を1つ教えて"
                }
            ]
        }
    }

    logger.info(f"Sending A2A request to Agent Engine (Gemini Enterprise integration endpoint)...")
    logger.info(f"URL: {a2a_url}")

    try:
        resp = requests.post(a2a_url, headers=headers, json=payload, timeout=30)
        logger.info(f"HTTP Status: {resp.status_code}")
        
        if resp.status_code == 200:
            logger.info("✓ Success! Received response from Agent Engine.")
            resp_data = resp.json()
            logger.info(f"Response snippet:\n{json.dumps(resp_data, indent=2, ensure_ascii=False)[:800]}")
            
            # Check for A2UI extension data
            has_a2ui = "json+a2ui" in json.dumps(resp_data) or "a2ui" in json.dumps(resp_data).lower()
            if has_a2ui:
                logger.info("  ✓ PASS: A2UI capability extensions detected in response!")
            else:
                logger.info("  ℹ Standard response received.")
        else:
            logger.error(f"❌ Gemini Enterprise A2A call failed: {resp.status_code} - {resp.text}")
            sys.exit(1)

    except Exception as e:
        logger.exception(f"❌ Test Failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    test_gemini_enterprise()
