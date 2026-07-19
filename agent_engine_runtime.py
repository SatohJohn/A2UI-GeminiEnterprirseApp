"""Executor builder used by Vertex AI Agent Engine's A2aAgent wrapper.

The deployed `A2aAgent` instance calls `build_executor()` once at startup to
obtain an A2A `AgentExecutor`. We assemble:

- A fresh `Runner` over `root_agent` (LlmAgent + AgentTool(maps_lookup) +
  SendA2uiToClientToolset, defined in `agent.py`).
- ADK's `A2aAgentExecutor` configured with `StaticCatalogA2uiEventConverter`
  so the A2UI toolset's function_response is converted into proper
  `application/json+a2ui` DataParts.
- `use_legacy=True` because Gemini Enterprise sends the new ADK A2A
  integration extension by default, which would otherwise route through
  `_A2aAgentExecutor` and bypass our custom event_converter.
"""

import a2a_compat  # noqa: F401
from typing import Optional

from a2ui.adk.send_a2ui_to_client_toolset import A2uiPartConverter
from google.adk.a2a.converters import part_converter
from google.adk.a2a.executor.a2a_agent_executor import A2aAgentExecutor
from google.adk.a2a.executor.config import A2aAgentExecutorConfig
from google.adk.artifacts.in_memory_artifact_service import InMemoryArtifactService
from google.adk.memory.in_memory_memory_service import InMemoryMemoryService
from google.adk.runners import Runner
from google.adk.sessions.in_memory_session_service import InMemorySessionService

from agent import a2ui_catalog, root_agent


class StaticCatalogA2uiEventConverter:
    """Variant of A2uiEventConverter that uses a fixed catalog instead of
    reading from session state."""

    def __init__(self, catalog):
        self._converter = A2uiPartConverter(catalog).convert

    def __call__(
        self,
        event,
        invocation_context,
        task_id: Optional[str] = None,
        context_id: Optional[str] = None,
        part_converter_func=part_converter.convert_genai_part_to_a2a_part,
    ):
        from google.adk.a2a.converters.event_converter import (
            convert_event_to_a2a_events,
        )

        return convert_event_to_a2a_events(
            event,
            invocation_context,
            task_id,
            context_id,
            self._converter,
        )


def build_executor() -> A2aAgentExecutor:
    runner = Runner(
        app_name="travel_planner",
        agent=root_agent,
        artifact_service=InMemoryArtifactService(),
        session_service=InMemorySessionService(),
        memory_service=InMemoryMemoryService(),
    )
    config = A2aAgentExecutorConfig(
        event_converter=StaticCatalogA2uiEventConverter(a2ui_catalog),
    )
    return A2aAgentExecutor(runner=runner, config=config, use_legacy=True)
