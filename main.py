"""Cloud Run A2A entry point — uses ADK's to_a2a() helper with a custom
event converter that injects the A2UI catalog into part conversion."""

import logging
import os
from typing import Optional

from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentExtension,
    AgentSkill,
)
from a2ui.schema.constants import VERSION_0_8, VERSION_0_9_1
from google.adk.a2a.utils.agent_to_a2a import to_a2a
from agent import build_executor, root_agent

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", 8080))
BASE_URL = os.environ.get("AGENT_URL", f"http://{HOST}:{PORT}")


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
                    description="Ability to render A2UI v0.8.",
                    required=False,
                    params={
                        "supportedCatalogIds": [
                            f"https://a2ui.org/specification/v{VERSION_0_8}/standard_catalog_definition.json"
                        ]
                    },
                ),
                AgentExtension(
                    uri=f"https://a2ui.org/a2a-extension/a2ui/v{VERSION_0_9_1}",
                    description="Ability to render A2UI v0.9.1.",
                    required=False,
                    params={
                        "supportedCatalogIds": [
                            f"https://a2ui.org/specification/v{VERSION_0_9_1}/standard_catalog_definition.json"
                        ]
                    },
                ),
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


app = to_a2a(
    root_agent,
    host=HOST,
    port=PORT,
    protocol="https" if BASE_URL.startswith("https://") else "http",
    agent_card=_agent_card(),
    agent_executor_factory=build_executor,
)


def serve() -> None:
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT)


if __name__ == "__main__":
    serve()
