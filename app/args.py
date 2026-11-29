"""Extract tool arguments from whatever envelope the caller uses.

Napster's tool-call payload format is not documented in the hackathon guide, so
accept arguments under `arguments` (object or JSON string), `args`, `parameters`,
`params`, `input`, a nested `data` object, an OpenAI-style `function` object, or
as bare top-level fields.
"""

from __future__ import annotations

import json
from typing import Any

ENVELOPE_KEYS = ("arguments", "args", "parameters", "params", "input", "tool_input")
NESTED_KEYS = ("data", "function", "tool_call", "toolCall", "function_call", "functionCall", "payload", "body")
META_KEYS = {
    "name", "tool", "tool_name", "toolName", "function_name", "functionName", "id", "call_id", "callId",
    "tool_call_id", "toolCallId", "type", "agent_id", "agentId", "companion_id", "companionId", "session",
    "conversation_id", "conversationId", "connection_id", "connectionId", "timestamp", "flow", "user_id", "userId",
    "metadata", "meta",
}


def _maybe_json(value: Any) -> Any:
    if isinstance(value, (str, bytes)):
        text = value.decode() if isinstance(value, bytes) else value
        text = text.strip()
        if text.startswith("{"):
            try:
                return json.loads(text)
            except ValueError:
                return value
    return value


def extract_args(payload: Any, _depth: int = 0) -> dict:
    payload = _maybe_json(payload)
    if not isinstance(payload, dict) or _depth > 4:
        return {}

    for key in ENVELOPE_KEYS:
        if key in payload:
            value = _maybe_json(payload[key])
            if isinstance(value, dict):
                # An envelope may itself wrap another envelope.
                inner = extract_args(value, _depth + 1) if _looks_like_envelope(value) else value
                return dict(inner)

    for key in NESTED_KEYS:
        value = _maybe_json(payload.get(key))
        if isinstance(value, dict):
            inner = extract_args(value, _depth + 1)
            if inner:
                return inner

    return {k: v for k, v in payload.items() if k not in META_KEYS and k not in NESTED_KEYS}


def extract_trusted_session(payload: Any) -> str | None:
    """Session id our backend attached to the Napster connection (externalClientProfile).

    Napster forwards it in the call's `metadata`; the model cannot set it.
    """
    payload = _maybe_json(payload)
    if not isinstance(payload, dict):
        return None
    meta = payload.get("metadata") or payload.get("meta")
    if not isinstance(meta, dict):
        return None
    profile = meta.get("external_client_profile") or meta.get("externalClientProfile")
    profile = _maybe_json(profile)
    if isinstance(profile, dict):
        sid = profile.get("session_id") or profile.get("sessionId")
        if sid:
            return str(sid)
    return None


def _looks_like_envelope(value: dict) -> bool:
    keys = set(value)
    return bool(keys & set(ENVELOPE_KEYS) or keys & set(NESTED_KEYS)) and keys <= (
        set(ENVELOPE_KEYS) | set(NESTED_KEYS) | META_KEYS
    )
