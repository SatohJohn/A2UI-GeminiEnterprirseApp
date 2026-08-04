"""Minimal A2A × Agent Engine debug agent.

Purpose:
1. Verify whether Gemini Enterprise's user OAuth token reaches the agent
   container (HTTP headers / call_context / message metadata / session state).
2. Try saving a text file to the user's Google Drive with whatever token is
   found.

Everything interesting is logged with a "GE-DEBUG" prefix (token values are
masked to prefix + length).
"""

import contextvars
import datetime
import io
import logging
import os
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT")
MODEL = os.getenv("MODEL", "gemini-3.5-flash-lite")

# Populated per-request by DebugHeaderExecutor before the runner starts.
CURRENT_REQUEST_INFO: contextvars.ContextVar[Optional[Dict[str, Any]]] = (
    contextvars.ContextVar("current_request_info", default=None)
)


def _mask(value: Any) -> str:
    """Masks potentially sensitive strings: keep prefix, report length."""
    s = value if isinstance(value, str) else repr(value)
    if len(s) <= 16:
        return s
    return f"{s[:16]}...(len={len(s)})"


def _mask_mapping(mapping: Any) -> Dict[str, str]:
    try:
        return {str(k): _mask(v) for k, v in dict(mapping).items()}
    except Exception:
        return {"_unmaskable": _mask(mapping)}


# ---------------------------------------------------------------------------
# Token discovery
# ---------------------------------------------------------------------------

def _find_user_token() -> Dict[str, Any]:
    """Looks for a Google OAuth access token in the captured request info.

    Returns a dict with `token` (or None) and `source` describing where it
    was found, so the verification result is unambiguous.
    """
    info = CURRENT_REQUEST_INFO.get() or {}

    headers = info.get("headers") or {}
    for key, value in headers.items():
        lk = key.lower()
        if lk in ("authorization", "x-goog-user-token", "x-serverless-authorization"):
            raw = value.split(" ", 1)[1] if value.lower().startswith("bearer ") else value
            if raw.startswith("ya29.") or raw.startswith("1//"):
                return {"token": raw, "source": f"http_header:{key}"}
            # Even if it doesn't look like ya29, report it as a candidate.
            return {"token": raw, "source": f"http_header:{key} (non-ya29)"}

    metadata = info.get("metadata") or {}
    for key, value in metadata.items():
        if isinstance(value, str) and (value.startswith("ya29.") or value.startswith("1//")):
            return {"token": value, "source": f"message_metadata:{key}"}
        if isinstance(value, dict):
            for k2, v2 in value.items():
                if isinstance(v2, str) and (v2.startswith("ya29.") or v2.startswith("1//")):
                    return {"token": v2, "source": f"message_metadata:{key}.{k2}"}

    state = info.get("call_context_state") or {}
    for key, value in state.items():
        if isinstance(value, str) and (value.startswith("ya29.") or value.startswith("1//")):
            return {"token": value, "source": f"call_context_state:{key}"}

    return {"token": None, "source": "not_found"}


def _scan_session_state(tool_context) -> Dict[str, str]:
    """Returns masked session-state entries (GE injects tokens here for
    ADK-registered agents; we log it to rule the path in or out)."""
    try:
        state = tool_context.state.to_dict() if hasattr(tool_context.state, "to_dict") else dict(tool_context.state)
        return {k: _mask(v) for k, v in state.items()}
    except Exception as e:
        return {"_error": str(e)}


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

def inspect_request(tool_context=None) -> Dict[str, Any]:
    """Returns debug info about the current request: which HTTP headers,
    metadata and session state the agent received, and whether a Google OAuth
    token was found. Use when the user asks about the request, headers,
    token, or authentication status."""
    info = CURRENT_REQUEST_INFO.get() or {}
    found = _find_user_token()
    result = {
        "http_header_keys": sorted((info.get("headers") or {}).keys()),
        "http_headers_masked": _mask_mapping(info.get("headers") or {}),
        "call_context_state_keys": sorted((info.get("call_context_state") or {}).keys()),
        "message_metadata_masked": _mask_mapping(info.get("metadata") or {}),
        "session_state_masked": _scan_session_state(tool_context) if tool_context else {},
        "oauth_token_found": found["token"] is not None,
        "oauth_token_source": found["source"],
        "oauth_token_masked": _mask(found["token"]) if found["token"] else None,
    }
    logger.info("GE-DEBUG inspect_request result: %s", result)
    return result


def save_text_to_drive(filename: str, content: str, tool_context=None) -> Dict[str, Any]:
    """Saves the given text content as a file on the user's Google Drive.
    Use when the user asks to save a note/text/file to Google Drive.

    Args:
        filename: Name for the file (without extension is fine).
        content: The text content to save.
    """
    logger.info("GE-DEBUG save_text_to_drive called: filename=%r", filename)
    logger.info("GE-DEBUG session state (masked): %s", _scan_session_state(tool_context) if tool_context else {})

    found = _find_user_token()
    logger.info(
        "GE-DEBUG token discovery: found=%s source=%s token=%s",
        found["token"] is not None, found["source"],
        _mask(found["token"]) if found["token"] else None,
    )

    if not found["token"]:
        info = CURRENT_REQUEST_INFO.get() or {}
        return {
            "status": "no_token",
            "detail": (
                "No Google OAuth token reached the agent. This confirms that"
                " Gemini Enterprise's user token is NOT forwarded to A2A"
                " agents hosted on Agent Engine."
            ),
            "http_header_keys": sorted((info.get("headers") or {}).keys()),
            "call_context_state_keys": sorted((info.get("call_context_state") or {}).keys()),
        }

    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaIoBaseUpload

        creds = Credentials(token=found["token"])
        service = build("drive", "v3", credentials=creds)
        created_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        media = MediaIoBaseUpload(
            io.BytesIO(content.encode("utf-8")), mimetype="text/plain"
        )
        file = (
            service.files()
            .create(
                body={"name": filename},
                media_body=media,
                fields="id, name, webViewLink",
            )
            .execute()
        )
        logger.info("GE-DEBUG Drive upload OK: %s", file)
        return {
            "status": "success",
            "token_source": found["source"],
            "file_name": file.get("name"),
            "web_view_link": file.get("webViewLink"),
            "created_at": created_at,
        }
    except Exception as e:
        logger.exception("GE-DEBUG Drive upload failed")
        return {
            "status": "drive_error",
            "token_source": found["source"],
            "error": str(e),
        }


# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------

from google.adk.agents.llm_agent import LlmAgent
from google.adk.models.google_llm import Gemini

gemini_model = Gemini(
    model=MODEL,
    client_kwargs={
        "location": os.getenv("MODEL_INFERENCE_LOCATION", "global"),
        "project": PROJECT_ID,
        "vertexai": True,
    },
)

root_agent = LlmAgent(
    model=gemini_model,
    name="drive_debug_agent",
    description=(
        "Debug agent that saves text files to the user's Google Drive and"
        " reports what authentication information it received."
    ),
    instruction=(
        "You are a debug assistant for verifying Google Drive integration.\n"
        "- If the user asks to save text/notes to Google Drive, call"
        " save_text_to_drive with a sensible filename and the content.\n"
        "- If the user asks about the request, headers, token, or"
        " authentication, call inspect_request and present the result as a"
        " readable summary.\n"
        "- Always report tool results faithfully, including error details"
        " and the oauth_token_source field, so the user can see exactly"
        " where (or whether) a token was found."
    ),
    tools=[save_text_to_drive, inspect_request],
)


# ---------------------------------------------------------------------------
# Executor with request introspection
# ---------------------------------------------------------------------------

from typing import Optional as _Optional

from google.adk.a2a.executor.a2a_agent_executor import A2aAgentExecutor
from google.adk.artifacts.in_memory_artifact_service import InMemoryArtifactService
from google.adk.memory.in_memory_memory_service import InMemoryMemoryService
from google.adk.runners import Runner
from google.adk.sessions.in_memory_session_service import InMemorySessionService


class DebugHeaderExecutor(A2aAgentExecutor):
    """Captures HTTP headers / call context / message metadata of each A2A
    request into a contextvar and logs them (masked) before delegating to the
    normal ADK executor."""

    async def execute(self, context, event_queue):
        info: Dict[str, Any] = {
            "headers": {},
            "call_context_state": {},
            "metadata": {},
        }
        try:
            cc = getattr(context, "call_context", None)
            if cc is not None:
                state = dict(getattr(cc, "state", None) or {})
                info["call_context_state"] = state
                info["headers"] = dict(state.get("headers") or {})
                logger.info(
                    "GE-DEBUG call_context.state keys: %s", sorted(state.keys())
                )
                logger.info(
                    "GE-DEBUG http headers (masked): %s",
                    _mask_mapping(info["headers"]),
                )
                logger.info("GE-DEBUG call_context.user: %r", getattr(cc, "user", None))
                logger.info(
                    "GE-DEBUG requested_extensions: %r",
                    getattr(cc, "requested_extensions", None),
                )
            msg = getattr(context, "message", None)
            meta = getattr(msg, "metadata", None) if msg is not None else None
            if meta:
                info["metadata"] = dict(meta)
                logger.info("GE-DEBUG message.metadata (masked): %s", _mask_mapping(meta))
            params_meta = getattr(context, "metadata", None)
            if params_meta:
                info["metadata"].update(dict(params_meta))
                logger.info(
                    "GE-DEBUG request params metadata (masked): %s",
                    _mask_mapping(params_meta),
                )
        except Exception:
            logger.exception("GE-DEBUG request introspection failed")

        CURRENT_REQUEST_INFO.set(info)
        return await super().execute(context, event_queue)


def build_executor(runner: _Optional[Runner] = None) -> DebugHeaderExecutor:
    if runner is None:
        runner = Runner(
            app_name="drive_debug_agent",
            agent=root_agent,
            artifact_service=InMemoryArtifactService(),
            session_service=InMemorySessionService(),
            memory_service=InMemoryMemoryService(),
        )
    return DebugHeaderExecutor(runner=runner)
