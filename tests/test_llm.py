"""The chat provider: key handling and the request it builds. A fake client, never the network."""

import json
import logging
from pathlib import Path

import pytest

from slopepack.sources import llm

KEY = "sk-ant-test-DO-NOT-LOG"
FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "chat" / "remove_deck.json").read_text())


class Client:
    def __init__(self, response=None, error: Exception | None = None) -> None:
        self.calls: list[dict] = []
        self.response, self.error = response, error
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def test_the_request_names_the_model_and_forces_the_tool() -> None:
    client = Client(FIXTURE)
    out = llm.AnthropicProvider(client).edit_ops({"model": llm.MODEL, "tool_choice": 1})
    assert out == {"ops": [{"op": "remove_object", "ref": "deck-1"}]}
    assert client.calls == [{"model": "claude-sonnet-5-5", "tool_choice": 1}]


def test_a_reply_without_the_tool_call_is_an_error() -> None:
    for response in ({"content": []}, {"content": [{"type": "text", "text": "hi"}]}):
        with pytest.raises(llm.ProviderError):
            llm.AnthropicProvider(Client(response)).edit_ops({})


def test_a_failure_never_carries_the_key_or_the_request(monkeypatch, caplog) -> None:
    monkeypatch.setenv(llm.KEY_VARIABLE, KEY)
    err = RuntimeError(f"bad request with {KEY} and my yard")
    err.status_code = 429  # type: ignore[attr-defined]
    caplog.set_level(logging.DEBUG)
    with pytest.raises(llm.ProviderError) as raised:
        llm.AnthropicProvider(Client(error=err)).edit_ops({"messages": "my yard"})
    shown = str(raised.value) + repr(raised.value.__cause__) + caplog.text
    assert str(raised.value) == "The chat service did not answer (429)."
    assert KEY not in shown and "my yard" not in shown


def test_no_key_means_chat_is_off_and_the_message_names_only_the_variable(monkeypatch) -> None:
    monkeypatch.delenv(llm.KEY_VARIABLE, raising=False)
    assert not llm.key_available()
    with pytest.raises(llm.ProviderUnavailable) as raised:
        llm.AnthropicProvider()
    assert llm.KEY_VARIABLE in str(raised.value)


def test_the_key_comes_from_the_environment_only_not_a_dotenv_file(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv(llm.KEY_VARIABLE, raising=False)
    (tmp_path / ".env").write_text(f"{llm.KEY_VARIABLE}={KEY}\n")
    monkeypatch.chdir(tmp_path)
    assert not llm.key_available()
    with pytest.raises(llm.ProviderUnavailable):
        llm.AnthropicProvider()


def test_the_key_is_not_written_anywhere_in_the_repository() -> None:
    root = Path(__file__).parent.parent
    hits = [
        str(p)
        for pattern in ("src/**/*.py", "tests/**/*.py", "tests/fixtures/chat/*", "docs/**/*.md")
        for p in root.glob(pattern)
        if p.is_file() and "sk-ant-" in p.read_text() and p.name != "test_llm.py"
    ]
    assert hits == []
