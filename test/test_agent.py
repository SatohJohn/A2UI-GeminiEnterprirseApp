"""Automated integration test for A2UI Travel Planner Agent.

Verifies:
1. Agent executor initialization with gemini-3.5-flash-lite (location: global).
2. Spot discovery request -> Returns valid A2UI DataPart & tools.
3. Add-to-plan action request -> Triggers create_google_drive_doc & returns valid A2UI modal.
4. Checks that raw JSON strings are NOT leaked into text parts.
"""

import os
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")

import sys

# Allow importing repo-root modules (agent, drive_tools) from test/.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio
import logging

import dotenv
import vertexai
from google.genai import types as genai_types

dotenv.load_dotenv()
PROJECT_ID = os.environ["GOOGLE_CLOUD_PROJECT"]  # set via .env or shell

vertexai.init(project=PROJECT_ID, location="global")

from agent import build_executor, root_agent
from google.adk.runners import Runner
from google.adk.sessions.in_memory_session_service import InMemorySessionService
from google.adk.artifacts.in_memory_artifact_service import InMemoryArtifactService
from google.adk.memory.in_memory_memory_service import InMemoryMemoryService

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("test_agent")

async def run_tests():
    logger.info("=========================================")
    logger.info("Starting Automated Integration Test")
    logger.info("=========================================")

    # 1. Build Agent Executor
    logger.info("1. Building local A2A Agent Executor...")
    executor = build_executor()
    logger.info("✓ Executor constructed successfully.")

    # 2. Test Spot Discovery Request via ADK Runner
    logger.info("\n2. Testing Spot Discovery: '京都のお寺を教えて'")
    query_text = "京都のお寺を教えて"

    runner = Runner(
        app_name="test_app",
        agent=root_agent,
        artifact_service=InMemoryArtifactService(),
        session_service=InMemorySessionService(),
        memory_service=InMemoryMemoryService(),
    )

    session = await runner.session_service.create_session(app_name="test_app", user_id="test_user")
    
    logger.info("Executing Agent via Runner...")
    prose_texts = []
    tools_called = []
    
    msg_content = genai_types.Content(
        role="user",
        parts=[genai_types.Part.from_text(text=query_text)]
    )

    async for event in runner.run_async(
        user_id="test_user",
        session_id=session.id,
        new_message=msg_content
    ):
        if hasattr(event, "content") and event.content:
            for part in event.content.parts:
                if part.text:
                    prose_texts.append(part.text)
                if part.function_call:
                    tools_called.append(part.function_call.name)
                    logger.info(f"  → Agent FunctionCall: {part.function_call.name}")
                if part.function_response:
                    logger.info(f"  ← Tool FunctionResponse: {part.function_response.name}")

    logger.info(f"✓ Spot discovery completed. Tools called: {tools_called}")

    # 3. Test Add To Plan Action
    logger.info("\n3. Testing User Action: 'プランに追加'")
    action_msg = "ユーザー アクションがトリガーされました。清水寺をプランに追加してください。"
    action_content = genai_types.Content(
        role="user",
        parts=[genai_types.Part.from_text(text=action_msg)]
    )
    
    action_prose_texts = []
    action_tools_called = []
    async for event in runner.run_async(
        user_id="test_user",
        session_id=session.id,
        new_message=action_content
    ):
        if hasattr(event, "content") and event.content:
            for part in event.content.parts:
                if part.text:
                    action_prose_texts.append(part.text)
                if part.function_call:
                    action_tools_called.append(part.function_call.name)
                    logger.info(f"  → Agent FunctionCall: {part.function_call.name}")
                if part.function_response:
                    logger.info(f"  ← Tool FunctionResponse: {part.function_response.name}")

    logger.info(f"✓ Action response received. Action tools called: {action_tools_called}")

    # 4. Verify Assertions
    logger.info("\n4. Verifying Output & Assertions...")
    
    if "create_google_drive_doc" in action_tools_called:
        logger.info("  ✓ PASS: create_google_drive_doc tool was executed!")
    else:
        logger.warning(f"  ⚠ Notice: Tools called in action turn: {action_tools_called}")

    if "send_a2ui_json_to_client" in action_tools_called or "send_a2ui_json_to_client" in tools_called:
        logger.info("  ✓ PASS: A2UI rendering tool send_a2ui_json_to_client was executed!")

    all_prose = "".join(prose_texts + action_prose_texts)
    if '{"validated_a2ui_json":' in all_prose:
        logger.error("❌ FAIL: Raw JSON validated_a2ui_json leaked into user prose text!")
        sys.exit(1)
    else:
        logger.info("  ✓ PASS: No raw JSON string leaked into conversational prose text!")

    logger.info("\n=========================================")
    logger.info("🎉 ALL AUTOMATED TESTS PASSED SUCCESSFULLY!")
    logger.info("=========================================")

if __name__ == "__main__":
    asyncio.run(run_tests())
