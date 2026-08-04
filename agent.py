"""Japan travel planner — split into:

- `maps_agent`: an LlmAgent that only carries the `google_maps_grounding`
  built-in tool. Gemini forbids mixing built-in tools with function-declaration
  tools, so grounding lives in its own agent.
- `root_agent`: the renderer/orchestrator. It exposes `SendA2uiToClientToolset`
  (function-declaration tool) and uses `maps_agent` as an `AgentTool` to
  obtain grounded spot info before emitting the A2UI surface.
"""

import os

from a2ui.adk.send_a2ui_to_client_toolset import (
    SendA2uiToClientToolset,
)
from a2ui.basic_catalog.provider import BasicCatalog
from a2ui.schema.common_modifiers import remove_strict_validation
from a2ui.schema.constants import VERSION_0_8, VERSION_0_9_1
from a2ui.schema.manager import A2uiSchemaManager
import dotenv
from google.adk.agents.llm_agent import LlmAgent
from google.adk.tools import google_maps_grounding
from google.adk.tools.agent_tool import AgentTool

from prompt_builder import (
    ROLE_DESCRIPTION,
    UI_DESCRIPTION,
    WORKFLOW_DESCRIPTION,
)

dotenv.load_dotenv()

PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT")
MODEL = os.getenv("MODEL", "gemini-3.5-flash-lite")
# Note: Vertex AI Agent Engine platform forces GOOGLE_CLOUD_LOCATION to us-central1 (deployment region).
# We explicitly set location='global' in client_kwargs so gemini-3.5-flash-lite uses the global endpoint.
from google.adk.models.google_llm import Gemini

gemini_model = Gemini(
    model=MODEL,
    client_kwargs={
        "location": os.getenv("MODEL_INFERENCE_LOCATION", "global"),
        "project": PROJECT_ID,
        "vertexai": True,
    },
)

# ---- Sub-agent: Maps grounding ----
maps_agent = LlmAgent(
    model=gemini_model,
    name="maps_lookup",
    description=(
        "Looks up real-world places in Japan via Google Maps grounding."
        " Use this to find candidate spots, opening hours, ratings, and"
        " addresses. Input: a natural-language query about places in"
        " Japan. Output: a short factual summary."
    ),
    instruction=(
        "You are a Google Maps grounded lookup helper. Given a user query"
        " about places in Japan, return a concise factual summary with"
        " place names, areas, categories, ratings, and one-line"
        " descriptions. Do NOT produce UI markup, JSON, or formatting."
    ),
    tools=[google_maps_grounding],
)

# ---- A2UI schema / examples ----
schema_manager = A2uiSchemaManager(
    version=VERSION_0_8,
    catalogs=[
        BasicCatalog.get_config(
            version=VERSION_0_8,
            examples_path=os.path.join(
                os.path.dirname(__file__), "examples", VERSION_0_8
            ),
        ),
        BasicCatalog.get_config(
            version=VERSION_0_9_1,
            examples_path=os.path.join(
                os.path.dirname(__file__), "examples", VERSION_0_9_1
            ),
        ),
    ],
    schema_modifiers=[remove_strict_validation],
)

a2ui_catalog = schema_manager.get_selected_catalog()
a2ui_examples = schema_manager.load_examples(a2ui_catalog, validate=True)

instruction = schema_manager.generate_system_prompt(
    role_description=ROLE_DESCRIPTION,
    workflow_description=WORKFLOW_DESCRIPTION,
    ui_description=UI_DESCRIPTION,
    include_schema=False,
    include_examples=True,
    validate_examples=False,
)

from drive_tools import create_google_drive_doc

a2ui_toolset = SendA2uiToClientToolset(
    a2ui_enabled=True,
    a2ui_catalog=a2ui_catalog,
    a2ui_examples=a2ui_examples,
)

# ---- Root orchestrator ----
root_agent = LlmAgent(
    model=gemini_model,
    name="travel_planner",
    description="Japan travel planning agent with A2UI rendering and Maps grounding.",
    instruction=instruction,
    tools=[AgentTool(agent=maps_agent), a2ui_toolset, create_google_drive_doc],
)


# ---- A2A Executor Builder & Converter ----
import logging
from typing import Optional

from a2ui.adk.send_a2ui_to_client_toolset import A2uiPartConverter
from google.adk.a2a.converters import part_converter
from google.adk.a2a.executor.a2a_agent_executor import A2aAgentExecutor
from google.adk.a2a.executor.config import A2aAgentExecutorConfig
from google.adk.artifacts.in_memory_artifact_service import InMemoryArtifactService
from google.adk.memory.in_memory_memory_service import InMemoryMemoryService
from google.adk.runners import Runner
from google.adk.sessions.in_memory_session_service import InMemorySessionService


class StaticCatalogA2uiEventConverter:
    """Variant of A2uiEventConverter that uses a fixed catalog instead of
    reading from session state. Supports both legacy (`event_converter`) and
    new (`adk_event_converter`) ADK A2A executor signatures."""

    def __init__(self, catalog):
        base_converter = A2uiPartConverter(catalog).convert

        def filtered_converter(part):
            # Skip sending non-A2UI tool function_responses (e.g. create_google_drive_doc) to client UI
            if part.function_response and part.function_response.name != "send_a2ui_json_to_client":
                return []
            if part.text and '{"validated_a2ui_json":' in part.text:
                return []
            return base_converter(part)

        self._converter = filtered_converter

    def __call__(
        self,
        event,
        context_or_artifact=None,
        task_id: Optional[str] = None,
        context_id: Optional[str] = None,
        part_converter_func=part_converter.convert_genai_part_to_a2a_part,
    ):
        if isinstance(context_or_artifact, dict):
            from google.adk.a2a.converters.from_adk_event import (
                convert_event_to_a2a_events as convert_event_to_a2a_events_impl,
            )

            return convert_event_to_a2a_events_impl(
                event,
                context_or_artifact,
                task_id,
                context_id,
                self._converter,
            )
        else:
            from google.adk.a2a.converters.event_converter import (
                convert_event_to_a2a_events,
            )

            return convert_event_to_a2a_events(
                event,
                context_or_artifact,
                task_id,
                context_id,
                self._converter,
            )


logger = logging.getLogger(__name__)


class HeaderCapturingA2aExecutor(A2aAgentExecutor):
    """Captures the incoming A2A request's HTTP headers (exposed by the a2a
    SDK as `call_context.state['headers']`) into
    `drive_tools.CURRENT_REQUEST_HEADERS` so tools can use the end-user OAuth
    token that Gemini Enterprise sends in the Authorization header."""

    async def execute(self, context, event_queue):
        headers: dict = {}
        try:
            call_context = getattr(context, "call_context", None)
            state = dict(getattr(call_context, "state", None) or {}) if call_context else {}
            headers = dict(state.get("headers") or {})
            auth = headers.get("authorization", "")
            logger.info(
                "A2A request headers captured: %s (authorization prefix=%r)",
                sorted(headers.keys()),
                auth[:19] if auth else None,
            )
        except Exception:
            logger.exception("Failed to capture A2A request headers")

        from drive_tools import CURRENT_REQUEST_HEADERS

        CURRENT_REQUEST_HEADERS.set(headers)
        return await super().execute(context, event_queue)


def build_executor(runner: Optional[Runner] = None) -> A2aAgentExecutor:
    if runner is None:
        runner = Runner(
            app_name="travel_planner",
            agent=root_agent,
            artifact_service=InMemoryArtifactService(),
            session_service=InMemorySessionService(),
            memory_service=InMemoryMemoryService(),
        )
    event_converter = StaticCatalogA2uiEventConverter(a2ui_catalog)
    part_converter = A2uiPartConverter(a2ui_catalog).convert
    config = A2aAgentExecutorConfig(
        gen_ai_part_converter=part_converter,
        event_converter=event_converter,
        adk_event_converter=event_converter,
    )
    return HeaderCapturingA2aExecutor(runner=runner, config=config)


