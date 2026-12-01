"""The chat provider: Anthropic Sonnet through the `anthropic` SDK (ADR 0025, homeowner P4).

The key comes from the ANTHROPIC_API_KEY environment variable only: not from `.env`, not from
a file, never logged, never in an error message, never stored. Errors carry the status or the
class name, never the request or the client. Unit tests inject a fake client; nothing here is
imported to reach the network unless a real client is built.
"""

import os
from typing import Any, Protocol

MODEL = "claude-sonnet-5-5"
MAX_TOKENS = 1024
TOOL_NAME = "edit_ops"
KEY_VARIABLE = "ANTHROPIC_API_KEY"
TIMEOUT_S = 30.0


class ProviderUnavailable(Exception):
    """No key is set, so chat is off. The message names the variable, never its value."""


class ProviderError(Exception):
    """The provider did not give a usable answer. Carries no request data."""


class ChatProvider(Protocol):
    def edit_ops(self, payload: dict) -> dict:
        """Send ``payload`` and return the input of the `edit_ops` tool call."""
        ...


def key_available() -> bool:
    return bool(os.environ.get(KEY_VARIABLE))


def tool_input(response: Any) -> dict:
    """The `input` of the single `edit_ops` tool_use block of a Messages response."""
    data = response.model_dump() if hasattr(response, "model_dump") else response
    blocks = [
        b
        for b in (data.get("content") or [])
        if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == TOOL_NAME
    ]
    if len(blocks) != 1 or not isinstance(blocks[0].get("input"), dict):
        raise ProviderError("The chat service did not return an edit (no_tool_use).")
    return blocks[0]["input"]


class AnthropicProvider:
    def __init__(self, client: Any | None = None) -> None:
        if client is None:
            key = os.environ.get(KEY_VARIABLE)
            if not key:
                raise ProviderUnavailable(
                    f"Chat is off: set the {KEY_VARIABLE} environment variable."
                )
            try:
                import anthropic
            except ImportError as err:
                raise ProviderUnavailable("Chat is off: the anthropic package is missing.") from err
            client = anthropic.Anthropic(api_key=key, timeout=TIMEOUT_S, max_retries=1)
        self._client = client

    def edit_ops(self, payload: dict) -> dict:
        try:
            response = self._client.messages.create(**payload)
        except Exception as err:  # noqa: BLE001  any SDK or transport failure, reported without data
            status = getattr(err, "status_code", None)
            raise ProviderError(
                f"The chat service did not answer ({status or type(err).__name__})."
            ) from None
        return tool_input(response)
