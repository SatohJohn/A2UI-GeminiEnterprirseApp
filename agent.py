"""Japan travel planner — split into:

- `maps_agent`: an LlmAgent that only carries the `google_maps_grounding`
  built-in tool. Gemini forbids mixing built-in tools with function-declaration
  tools, so grounding lives in its own agent.
- `root_agent`: the renderer/orchestrator. It exposes `SendA2uiToClientToolset`
  (function-declaration tool) and uses `maps_agent` as an `AgentTool` to
  obtain grounded spot info before emitting the A2UI surface.
"""

import a2a_compat  # noqa: F401
import os

from a2ui.adk.send_a2ui_to_client_toolset import (
    SendA2uiToClientToolset,
)
from a2ui.basic_catalog.provider import BasicCatalog
from a2ui.schema.common_modifiers import remove_strict_validation
from a2ui.schema.constants import VERSION_0_8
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

MODEL = os.getenv("MODEL", "gemini-2.5-pro")

# ---- Sub-agent: Maps grounding ----
maps_agent = LlmAgent(
    model=MODEL,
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
        )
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
    model=MODEL,
    name="travel_planner",
    description="Japan travel planning agent with A2UI rendering and Maps grounding.",
    instruction=instruction,
    tools=[AgentTool(agent=maps_agent), a2ui_toolset, create_google_drive_doc],
)
