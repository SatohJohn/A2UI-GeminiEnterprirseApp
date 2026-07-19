"""Cloud Run A2A entry point — uses ADK's to_a2a() helper with a custom
event converter that injects the A2UI catalog into part conversion."""

import a2a_compat  # noqa: F401
import logging
import os
from typing import Optional

from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentExtension,
    AgentSkill,
)
from a2ui.adk.send_a2ui_to_client_toolset import A2uiPartConverter
from a2ui.schema.constants import VERSION_0_8
from google.adk.a2a.executor.a2a_agent_executor import A2aAgentExecutor
from google.adk.a2a.executor.config import A2aAgentExecutorConfig
from google.adk.a2a.utils.agent_to_a2a import to_a2a
from google.adk.a2a.converters import part_converter

from agent import a2ui_catalog, root_agent

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", 8080))
BASE_URL = os.environ.get("AGENT_URL", f"http://{HOST}:{PORT}")


class StaticCatalogA2uiEventConverter:
    """Variant of A2uiEventConverter that uses a fixed catalog instead of
    reading from session state. We don't run a custom _prepare_session, so
    state isn't populated; injecting the catalog directly keeps the toolset
    output converting into proper A2UI DataParts."""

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


def _agent_card() -> AgentCard:
    return AgentCard(
        name="Japan Travel Planner",
        description=(
            "Plans Japan travel by grounding spot information in Google Maps"
            " and rendering A2UI cards."
        ),
        url=BASE_URL,
        version="1.0.0",
        default_input_modes=["text", "text/plain"],
        default_output_modes=["text", "text/plain"],
        capabilities=AgentCapabilities(
            streaming=True,
            extensions=[
                AgentExtension(
                    uri=f"https://a2ui.org/a2a-extension/a2ui/v{VERSION_0_8}",
                    description="Ability to render A2UI.",
                    required=False,
                    params={
                        "supportedCatalogIds": [
                            f"https://a2ui.org/specification/v{VERSION_0_8}/standard_catalog_definition.json"
                        ]
                    },
                )
            ],
        ),
        preferred_transport="JSONRPC",
        skills=[
            AgentSkill(
                id="plan_travel",
                name="Japan Travel Planner",
                description=(
                    "Find Japanese travel spots via Google Maps grounding and"
                    " render rich A2UI cards with their details."
                ),
                tags=["travel", "japan", "sightseeing", "maps"],
                examples=[
                    "Find temples in Kyoto",
                    "Sightseeing in Tokyo",
                    "Tell me about Fushimi Inari Shrine",
                ],
            )
        ],
    )


executor_config = A2aAgentExecutorConfig(
    event_converter=StaticCatalogA2uiEventConverter(a2ui_catalog),
)


def _executor_factory(runner):
    # use_legacy=True forces the legacy execute() path. GE sends a
    # _NEW_A2A_ADK_INTEGRATION_EXTENSION header that otherwise routes
    # requests through _A2aAgentExecutor, which bypasses our custom
    # event_converter and prevents A2UI DataPart conversion.
    return A2aAgentExecutor(runner=runner, config=executor_config, use_legacy=True)


app = to_a2a(
    root_agent,
    host=HOST,
    port=PORT,
    protocol="https" if BASE_URL.startswith("https://") else "http",
    agent_card=_agent_card(),
    agent_executor_factory=_executor_factory,
)


def serve() -> None:
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT)


if __name__ == "__main__":
    serve()
