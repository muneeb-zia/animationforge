"""Claude as the story writer, against a fake Anthropic client: no network, no cost.

What must hold: the request is the one the design says (cached Director prompt, structured output in the engine's
vocabulary, adaptive thinking, server-side refusal fallback); the story review's notes go back for a revision in the
same, append-only conversation; every failure becomes a ``ProviderInvocationError`` so the router falls back to
Ollama and the template; and switched off, the provider never touches the network.
"""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace
from typing import Any

import jsonschema
import pytest

from core.errors import ProviderInvocationError
from forge_gateway.providers.claude import FALLBACK_BETA, ClaudeStoryProvider, usage_cost
from services.motion.vocabulary import ACTION_WORDS
from services.story.director import EXAMPLE, storyboard_schema, system_prompt
from services.story.schemas import CAMERAS, EMOTIONS, SHOT_SIZES

pytestmark = pytest.mark.unit

BRIEF = {"brief": "A proud chef drops his soup in front of a food critic; she shares her bread.", "voice": True}


def message(board: dict[str, Any] | None, *, stop: str = "end_turn", text: str | None = None) -> Any:
    body = text if text is not None else json.dumps(board)
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=body)],
        stop_reason=stop, stop_details=SimpleNamespace(category="cyber") if stop == "refusal" else None,
        model="claude-opus-5-5",
        usage=SimpleNamespace(model_dump=lambda: {"input_tokens": 1000, "output_tokens": 2000,
                                                  "cache_read_input_tokens": 3000, "server_tool_use": None}))


class FakeClient:
    """``client.beta.messages.stream(**kw)`` -> async context manager -> ``get_final_message()``."""

    def __init__(self, replies: list[Any]) -> None:
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))
        self.models = SimpleNamespace(retrieve=self._retrieve)

    async def _retrieve(self, model: str) -> Any:
        return SimpleNamespace(id=model)

    def _stream(self, **kw: Any) -> Any:
        self.calls.append(copy.deepcopy({k: v for k, v in kw.items() if k != "messages"}) | {
            "messages": list(kw["messages"])})
        reply = self.replies.pop(0)
        client = self

        class Stream:
            async def __aenter__(self) -> Any:
                return self

            async def __aexit__(self, *exc: Any) -> None:
                return None

            async def get_final_message(self) -> Any:
                if isinstance(reply, Exception):
                    raise reply
                return reply

        del client
        return Stream()


def flat_board() -> dict[str, Any]:
    """A draft a head of story would send back: one framing throughout, nothing handled, everyone just talks."""
    b = copy.deepcopy(EXAMPLE)
    for sh in b["shots"]:
        sh["shot"], sh["subject"], sh["angle"], sh["beat"] = "two_shot", "", "eye", "Bolt and Rose talk"
        sh["characters"] = [{"character_id": c, "position": pos, "action": "talk", "emotion": "neutral",
                             "business": "", "object": "", "to": ""} for c, pos in (("bolt", "left"), ("rose", "right"))]
    return b


async def invoke(provider: ClaudeStoryProvider, duration: float = 24.0) -> dict[str, Any]:
    return await provider.invoke("story.generate", {"brief": BRIEF, "duration": duration})


async def test_the_request_is_the_designed_one():
    fake = FakeClient([message(EXAMPLE)])
    out = await invoke(ClaudeStoryProvider(client=fake, review_passes=1, effort="high"))
    (call,) = fake.calls  # a clean draft needs no revision
    assert call["model"] == "claude-opus-5-5" and call["thinking"] == {"type": "adaptive"}
    assert call["output_config"]["effort"] == "high"
    assert call["output_config"]["format"] == {"type": "json_schema", "schema": storyboard_schema()}
    assert call["betas"] == [FALLBACK_BETA] and call["fallbacks"] == "default"
    assert call["system"] == [{"type": "text", "text": system_prompt(24.0), "cache_control": {"type": "ephemeral"}}]
    assert "temperature" not in call and "top_p" not in call  # rejected by current models
    assert call["messages"][0]["role"] == "user" and BRIEF["brief"] in call["messages"][0]["content"]
    sb = out["storyboard"]
    assert [s["shot"] for s in sb["shots"]] == [s["shot"] for s in EXAMPLE["shots"]]
    assert out["model"] == "claude-opus-5-5" and out["review"] == [{"attempt": 1, "notes": []}]
    assert out["model_license"]["weights_class"] == "paid-api" and out["cost_usd"] == usage_cost(
        "claude-opus-5-5", {"input_tokens": 1000, "output_tokens": 2000, "cache_read_input_tokens": 3000})


async def test_review_notes_go_back_for_a_revision_in_the_same_conversation():
    draft, revised = message(flat_board()), message(EXAMPLE)
    fake = FakeClient([draft, revised])
    out = await invoke(ClaudeStoryProvider(client=fake, review_passes=1))
    first, second = fake.calls
    assert second["system"] == first["system"]  # cached prefix unchanged
    assert second["messages"][0] == first["messages"][0]  # append-only
    assert second["messages"][1] == {"role": "assistant", "content": draft.content}  # thinking blocks go back as-is
    notes = second["messages"][2]["content"]
    assert "same framing" in notes and "changes hands" in notes and "only talks or stands" in notes
    assert out["attempt"] == 2 and out["review"][0]["notes"] and out["review"][1]["notes"] == []
    assert any(s["business"] for sh in out["storyboard"]["shots"] for s in sh["characters"])
    assert out["usage"]["input_tokens"] == 2000  # summed over both requests


async def test_no_revision_when_review_passes_is_zero():
    fake = FakeClient([message(flat_board())])
    out = await invoke(ClaudeStoryProvider(client=fake, review_passes=0))
    assert len(fake.calls) == 1 and out["review"][0]["notes"]


async def test_a_failed_revision_keeps_the_reviewed_draft():
    fake = FakeClient([message(flat_board()), RuntimeError("connection reset")])
    out = await invoke(ClaudeStoryProvider(client=fake, review_passes=1))
    assert len(fake.calls) == 2 and out["attempt"] == 1


async def test_a_worse_revision_does_not_replace_a_better_draft():
    better = copy.deepcopy(EXAMPLE)
    better["shots"][0]["shot"] = "close_up"  # one note: opens close
    better["shots"][0]["subject"] = "rose"
    fake = FakeClient([message(better), message(flat_board())])
    out = await invoke(ClaudeStoryProvider(client=fake, review_passes=1))
    assert out["storyboard"]["shots"][0]["shot"] == "close_up"


@pytest.mark.parametrize("reply", [message(None, stop="refusal", text=""), RuntimeError("401 invalid x-api-key")])
async def test_failures_raise_so_the_router_falls_back(reply):
    with pytest.raises(ProviderInvocationError):
        await invoke(ClaudeStoryProvider(client=FakeClient([reply]), review_passes=1))


async def test_an_unusable_answer_is_retried_then_given_up():
    fake = FakeClient([message(None, text="{not json"), message(EXAMPLE)])
    out = await invoke(ClaudeStoryProvider(client=fake, review_passes=1))
    assert len(fake.calls) == 2 and "could not be used" in fake.calls[1]["messages"][2]["content"]
    assert out["storyboard"]["title"] == "The Soup Disaster"
    with pytest.raises(ProviderInvocationError):
        await invoke(ClaudeStoryProvider(client=FakeClient([message(None, stop="max_tokens", text="{")]),
                                         review_passes=0))


async def test_switched_off_it_never_touches_the_network(monkeypatch):
    p = ClaudeStoryProvider()  # tests/conftest.py forces CLAUDE_ENABLED=false
    monkeypatch.setattr(p, "_sdk_client", lambda: pytest.fail("network used while switched off"))
    assert (await p.health())["status"] == "unhealthy"
    with pytest.raises(ProviderInvocationError):
        await p.invoke("definitely.not.a.capability", {})


async def test_health_uses_the_free_models_endpoint():
    h = await ClaudeStoryProvider(client=FakeClient([])).health()
    assert h["status"] == "healthy" and h["model"] == "claude-opus-5-5"


def test_the_schema_is_strict_and_speaks_the_engine_vocabulary():
    schema = storyboard_schema()

    def objects(node: Any) -> list[dict[str, Any]]:
        found = []
        if isinstance(node, dict):
            if node.get("type") == "object":
                found.append(node)
            for v in node.values():
                found += objects(v)
        elif isinstance(node, list):
            for v in node:
                found += objects(v)
        return found

    for obj in objects(schema):  # structured outputs: every object closed, every property required
        assert obj["additionalProperties"] is False and sorted(obj["required"]) == sorted(obj["properties"])
    shot = schema["properties"]["shots"]["items"]["properties"]
    placement = shot["characters"]["items"]["properties"]
    assert placement["action"]["enum"] == list(ACTION_WORDS) and placement["emotion"]["enum"] == list(EMOTIONS)
    assert shot["camera"]["enum"] == list(CAMERAS) and shot["shot"]["enum"] == list(SHOT_SIZES)
    jsonschema.validate(EXAMPLE, schema)  # the example the prompt shows is itself a valid answer


def test_the_director_prompt_is_stable_and_names_the_engine_limits():
    p = system_prompt(30.0)
    assert p == system_prompt(30.0)  # byte-identical: the prompt cache keys on it
    for word in ("silent-film test", "close_up", "over_shoulder", "give = hands it to", *ACTION_WORDS):
        assert word in p
    assert "{" not in p.split("Here is a storyboard")[0]  # no unformatted placeholder left


def test_usage_cost_is_estimated_per_model():
    assert usage_cost("claude-opus-5-5", {"input_tokens": 1_000_000, "output_tokens": 1_000_000}) == 24.0
    assert usage_cost("some-future-model", {"input_tokens": 5}) is None


async def test_the_router_falls_back_to_the_next_writer_when_claude_fails():
    from forge_gateway.providers.builtin import TemplateStoryProvider
    from forge_gateway.registry import MCPRegistry, ProviderScore
    from forge_gateway.router import MCPRouter

    reg = MCPRegistry()
    reg.register(ClaudeStoryProvider(client=FakeClient([RuntimeError("401 invalid x-api-key")])),
                 score=ProviderScore(quality=1.0, cost=0.8))
    reg.register(TemplateStoryProvider(), score=ProviderScore(quality=0.2))
    out = await MCPRouter(reg).invoke("story.generate", {"brief": BRIEF, "duration": 12.0})
    assert out["_provider"] == "template_story" and out["storyboard"]["shots"]
