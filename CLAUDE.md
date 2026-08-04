# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

Dependency management uses `uv` (see `uv.lock`); `.mise.toml` auto-loads the repo-root `.env`.

```bash
uv sync                 # install/sync deps
uv run pytest test/     # integration tests (need GOOGLE_CLOUD_PROJECT etc. from .env)
bash deploy.sh          # deploy to Cloud Run + register with Gemini Enterprise
uv run python deploy.py # deploy to Agent Engine + register with Gemini Enterprise
```

Environment: copy `.env.example` to `.env`. `client_secret.json` (OAuth client, gitignored) is required by `debug/create_*_auth.py` scripts that create Gemini Enterprise authorization resources.

## Architecture

A Google ADK agent that renders **A2UI** (v0.8 / v0.9.1) rich UI inside Gemini Enterprise App chat, connected via the **A2A protocol**. Two hosting targets share the same agent code:

- **Cloud Run** (`main.py`, `deploy.sh`) — `to_a2a()` server. Gemini Enterprise sends the end-user OAuth token in the `Authorization` header (its own ID token goes in `X-Serverless-Authorization` for IAM), so user-delegated tools like Google Drive work here.
- **Agent Engine / Agent Runtime** (`deploy.py`) — A2A endpoint is the Vertex AI API; the `Authorization` header is consumed by the API layer and replaced with a platform JWT, so **the user's OAuth token never reaches the agent**. Drive-style user-delegated tools do NOT work on this path (verified — see `debug/auth-flow.md`).

Key wiring:

- `agent.py` — `root_agent` (LlmAgent + `SendA2uiToClientToolset` + `AgentTool(maps_agent)` + `create_google_drive_doc`). Also defines the shared A2A executor: `StaticCatalogA2uiEventConverter` (converts the A2UI toolset's function_response into `application/json+a2ui` DataParts and filters non-A2UI tool responses) and `HeaderCapturingA2aExecutor` (copies incoming HTTP headers from `call_context.state['headers']` into `drive_tools.CURRENT_REQUEST_HEADERS`).
- `drive_tools.py` — reads the user's `ya29.` access token from the captured `Authorization` header (contextvar) and writes to the user's My Drive. Rejects non-`ya29.` values (platform JWTs). Uses non-resumable upload so a 401 surfaces instead of raising `RefreshError`.
- `prompt_builder.py` — role/workflow/ui prompt strings. The model must emit A2UI only via the `send_a2ui_json_to_client` tool call, copying `examples/` templates verbatim and changing only `dataModelUpdate` contents.
- `examples/0.8`, `examples/0.9.1` — Few-Shot A2UI templates (`spot_list`, `spot_card`, `action_confirmation`), schema-validated at startup (`validate=True`).
- `debug/` — minimal Drive-debug agent used to verify the token-forwarding behavior above; keep it as the reproduction environment.

Gemini Enterprise registration notes:

- One authorization resource can only be attached to ONE agent. `AGENT_AUTHORIZATION` (Agent Engine) and `CLOUDRUN_AGENT_AUTHORIZATION` (Cloud Run) must be different resources.
- The Agent Card must declare the A2UI extensions (`https://a2ui.org/a2a-extension/a2ui/v0.8` / `v0.9.1`); `deploy.py` injects them into the auto-generated card, `deploy.sh` writes them directly.
- Never commit `.env` / `client_secret.json`, and never hard-code project IDs/numbers or resource names — pass them via environment variables (this repo is public).
