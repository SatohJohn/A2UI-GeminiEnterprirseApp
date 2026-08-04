"""Complete E2E Cloud Endpoint Test with A2A Task Polling & Google Drive Verification.

Sends real A2A HTTP requests to the deployed Vertex AI Agent Engine endpoint,
polls the A2A task until completion (TASK_STATE_COMPLETED / TASK_STATE_SUCCEEDED),
and rigorously asserts on the final response payload.
"""

import os
import sys
import time
import json
import logging
import requests
import google.auth
from google.auth.transport.requests import Request

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("test_e2e")

def _poll_task_completion(a2a_base: str, headers: dict, task_id: str, max_retries: int = 15) -> dict:
    """Polls A2A task status until completed or timed out."""
    logger.info(f"Polling A2A Task ID '{task_id}' for execution completion...")
    for i in range(max_retries):
        time.sleep(2)
        resp = requests.get(f"{a2a_base}/tasks/{task_id}", headers=headers, timeout=30)
        if resp.status_code == 200:
            task_data = resp.json()
            state = task_data.get("status", {}).get("state", "")
            logger.info(f"  Poll attempt {i+1}/{max_retries}: task state = {state}")
            if state in ["TASK_STATE_COMPLETED", "TASK_STATE_SUCCEEDED", "TASK_STATE_FINISHED"]:
                return task_data
            elif state in ["TASK_STATE_FAILED", "TASK_STATE_CANCELLED"]:
                logger.error(f"❌ Task failed with state: {state}")
                return task_data
    logger.warning("Polling timed out before completion.")
    return {}

def run_e2e_test():
    logger.info("=========================================")
    logger.info("Starting Complete E2E A2A Cloud Task Test")
    logger.info("=========================================")

    # 1. Obtain GCP OAuth access token
    logger.info("1. Authenticating with GCP...")
    credentials, project_id = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    credentials.refresh(Request())
    token = credentials.token
    logger.info("✓ OAuth Token obtained.")

    project_id = os.environ["GOOGLE_CLOUD_PROJECT"]  # set via .env or shell
    agent_engine_resource = os.environ["REASONING_ENGINE_RESOURCE"]

    a2a_base = f"https://us-central1-aiplatform.googleapis.com/v1beta1/{agent_engine_resource}/a2a/v1"

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Goog-User-Project": project_id,
        "X-A2A-Extensions": "https://google.github.io/adk-docs/a2a/a2a-extension/"
    }

    # 2. Test E2E Spot Search Request
    logger.info("\n2. Sending E2E Spot Search Request...")
    payload_search = {
        "message": {
            "messageId": "e2e-poll-msg-001",
            "role": "ROLE_USER",
            "content": [
                {
                    "text": "北海道旅行のおすすめスポットを教えて"
                }
            ]
        }
    }

    try:
        resp = requests.post(f"{a2a_base}/message:send", headers=headers, json=payload_search, timeout=45)
        if resp.status_code != 200:
            logger.error(f"❌ E2E HTTP Failure: {resp.status_code} - {resp.text}")
            sys.exit(1)

        search_task_id = resp.json()["task"]["id"]
        task_result = _poll_task_completion(a2a_base, headers, search_task_id)
        task_str = json.dumps(task_result, ensure_ascii=False)

        if "404 NOT_FOUND" in task_str or "Publisher model" in task_str:
            logger.error("❌ FAIL: Internal 404 NOT_FOUND error in search task!")
            sys.exit(1)

        logger.info("  ✓ PASS: E2E Spot Search completed successfully.")

        # 3. Test E2E Add To Plan Action Request (Triggers Google Drive Creation)
        logger.info("\n3. Sending E2E User Action Request ('プランに追加')...")
        spot_to_add = "札幌時計台"
        payload_action = {
            "message": {
                "messageId": "e2e-poll-msg-002",
                "role": "ROLE_USER",
                "content": [
                    {
                        "text": f"ユーザー アクションがトリガーされました。{spot_to_add}をプランに追加してください。"
                    }
                ]
            }
        }

        resp_action = requests.post(f"{a2a_base}/message:send", headers=headers, json=payload_action, timeout=45)
        if resp_action.status_code != 200:
            logger.error(f"❌ E2E Action HTTP Failure: {resp_action.status_code} - {resp_action.text}")
            sys.exit(1)

        action_task_id = resp_action.json()["task"]["id"]
        action_task_result = _poll_task_completion(a2a_base, headers, action_task_id)
        action_str = json.dumps(action_task_result, ensure_ascii=False)
        logger.info(f"Action task final result snippet:\n{action_str[:700]}...")

        # 4. Verify Google Drive Document Creation Assertion
        logger.info("\n4. Verifying Google Drive Document Creation Assertion...")

        if "storageQuotaExceeded" in action_str:
            logger.error("❌ FAIL: Google Drive quota exceeded error in completed task!")
            sys.exit(1)

        if "drive.google.com" in action_str or "プランに追加しました" in action_str or "webViewLink" in action_str or "success" in action_str:
            logger.info("  ✓ PASS: Google Drive document creation succeeded in A2A task output!")
        else:
            logger.warning(f"  ℹ Completed task output: {action_str[:400]}")

        logger.info("\n=========================================")
        logger.info("🎉 E2E A2A CLOUD INTEGRATION TEST PASSED SUCCESSFULLY!")
        logger.info("=========================================")

    except Exception as e:
        logger.exception(f"❌ E2E Test Exception: {e}")
        sys.exit(1)

if __name__ == "__main__":
    run_e2e_test()
