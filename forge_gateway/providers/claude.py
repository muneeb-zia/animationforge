"""Story writer on Claude (Anthropic API): the Director drafts, the story review gives notes, the Director revises.

Opt-in and paid (``CLAUDE_ENABLED=true`` + ``ANTHROPIC_API_KEY``); registered above Ollama, so when it is on it writes
every story and when it fails (no key, no network, a refusal, the API down) the router falls through to Ollama and then
to the template — a film is always made. It is the only paid component; every MCP server stays free and local and
never receives the key (``mcp_provider.server_environment`` forwards an explicit allow-list only).

One request per pass, with:
* the Director's brief (``services.story.director.system_prompt``) as a cached system prompt;
* structured outputs (``storyboard_schema``): the answer is valid JSON in the engine's own vocabulary, every time;
* adaptive thinking at ``CLAUDE_EFFORT`` (the story is the one creative decision the film gets: worth thinking about);
* ``fallbacks: "default"``: a false-positive safety decline is re-run server-side on Anthropic's recommended model
  instead of failing the step.
Then ``services.story.craft.review`` reads the draft like a head of story; its notes go back for up to
``CLAUDE_REVIEW_PASSES`` revisions in the same conversation (append-only, so earlier turns stay cached and valid).
"""

from __future__ import annotations

import json
import time
from typing import Any

from core.config import get_settings
from core.errors import ProviderInvocationError, ValidationError
from core.logging import get_logger
from forge_gateway.client import MCPProvider
from forge_gateway.licensing import LicenseClass, LicenseInfo
from services.story.craft import review
from services.story.director import brief_message, review_message, storyboard_schema, system_prompt
from services.story.schemas import Storyboard, coerce_storyboard

logger = get_logger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 32000  # thinking + a storyboard (~3-6K tokens); streamed, so no HTTP timeout at this size
# USD per million tokens: input, output, cache write (5 min), cache read. Estimates for the run report only; the
# Anthropic console is the bill. Unknown models are reported without a cost.
PRICES = {"claude-opus-5-5": (4.0, 20.0, 5.0, 0.20), "claude-sonnet-5-5": (2.0, 10.0, 2.5, 0.20),
          "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01)}


def _import_sdk() -> Any:
    try:
        import anthropic
    except ImportError as exc:  # the free install does not ship the SDK
        raise ProviderInvocationError(
            "The Anthropic SDK is not installed: pip install -e .[claude]") from exc
    return anthropic


def usage_cost(model: str, usage: dict[str, int]) -> float | None:
    """Estimated USD for one or more requests' summed ``usage``."""
    price = PRICES.get(model)
    if price is None:
        return None
    pin, pout, pwrite, pread = price
    return round((usage.get("input_tokens", 0) * pin + usage.get("output_tokens", 0) * pout
                  + usage.get("cache_creation_input_tokens", 0) * pwrite
                  + usage.get("cache_read_input_tokens", 0) * pread) / 1e6, 4)


class ClaudeStoryProvider(MCPProvider):
    name = "claude"
    capabilities = ["story.generate"]
    cost_tier = "paid"
    license = LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="Apache-2.0",
                          engine="Anthropic Python SDK (Apache-2.0); Claude via the Anthropic API",
                          weights_class=LicenseClass.PAID_API, weights_spdx="LicenseRef-Anthropic-Commercial-Terms")

    def __init__(self, *, client: Any = None, model: str | None = None, effort: str | None = None,
                 review_passes: int | None = None, api_key: str | None = None) -> None:
        s = get_settings()
        self._enabled = s.claude_enabled or client is not None
        self._client = client
        self._model = model or s.claude_model
        self._effort = effort or s.claude_effort
        self._passes = s.claude_review_passes if review_passes is None else review_passes
        self._key = s.anthropic_api_key if api_key is None else api_key
        self._timeout = s.claude_timeout_seconds
        self._health: tuple[float, dict[str, Any]] | None = None

    @property
    def version(self) -> str:  # type: ignore[override]
        return f"{self._model}@{self._effort}"

    async def version_tag(self) -> str:
        return self.version

    def _sdk_client(self) -> Any:
        if self._client is None:
            anthropic = _import_sdk()
            # An empty key falls through to the SDK's own resolution (ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN / an
            # `ant auth login` profile), so a key in the environment works as well as one in .env.
            kwargs: dict[str, Any] = {"timeout": self._timeout, "max_retries": 3}
            if self._key:
                kwargs["api_key"] = self._key
            self._client = anthropic.AsyncAnthropic(**kwargs)
        return self._client

    async def health(self) -> dict[str, Any]:
        """Free check (``GET /v1/models/{id}``, no tokens billed), cached for a minute."""
        if not self._enabled:  # switched off: say so without touching the network
            return {"status": "unhealthy", "detail": "off (CLAUDE_ENABLED=false): stories are written by Ollama"}
        now = time.monotonic()
        if self._health and now - self._health[0] < 60:
            return self._health[1]
        try:
            info = await self._sdk_client().models.retrieve(self._model)
            out = {"status": "healthy", "model": getattr(info, "id", self._model), "effort": self._effort,
                   "cost_tier": "paid"}
        except ProviderInvocationError as exc:
            out = {"status": "unhealthy", "error": str(exc)}
        except Exception as exc:  # no key, bad key, offline: the router uses Ollama instead
            out = {"status": "unhealthy", "error": f"{type(exc).__name__}: {exc}"[:300],
                   "detail": "set ANTHROPIC_API_KEY (and CLAUDE_ENABLED=true) to write stories with Claude"}
        self._health = (now, out)
        return out

    async def _ask(self, system: str, messages: list[dict[str, Any]]) -> Any:
        client = self._sdk_client()
        async with client.beta.messages.stream(
            model=self._model,
            max_tokens=MAX_TOKENS,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=messages,
            thinking={"type": "adaptive"},
            output_config={"effort": self._effort,
                           "format": {"type": "json_schema", "schema": storyboard_schema()}},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        ) as stream:
            return await stream.get_final_message()

    async def invoke(self, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability != "story.generate":
            raise ProviderInvocationError(f"claude does not support '{capability}'")
        anthropic = None if self._client is not None else _import_sdk()
        brief, duration = payload["brief"], float(payload["duration"])
        system = system_prompt(duration)
        messages: list[dict[str, Any]] = [{"role": "user", "content": brief_message(
            brief, duration, payload.get("feedback", ""))}]
        coerce = {"duration": duration, "brief_text": str(brief.get("brief") or ""),
                  "brand_colors": (brief.get("brand") or {}).get("colors") or [],
                  "require_dialogue": bool(brief.get("voice", True))}
        usage: dict[str, int] = {}
        best: tuple[Storyboard, list[str]] | None = None
        served_by = self._model
        rounds: list[dict[str, Any]] = []
        for attempt in range(1 + max(0, self._passes)):
            try:
                msg = await self._ask(system, messages)
            except ProviderInvocationError:
                raise
            except Exception as exc:  # auth, rate limit after retries, network: let the router fall back
                if best is not None:  # a revision failed: the reviewed draft is still a good story
                    logger.warning("claude.revision_failed", error=str(exc)[:300])
                    break
                kind = type(exc).__name__ if anthropic is None else _error_kind(anthropic, exc)
                raise ProviderInvocationError(f"Claude request failed ({kind}): {exc}") from exc
            for k, v in (getattr(msg, "usage", None) and msg.usage.model_dump() or {}).items():
                if isinstance(v, int):
                    usage[k] = usage.get(k, 0) + v
            served_by = getattr(msg, "model", None) or served_by
            if msg.stop_reason == "refusal":
                if best is not None:
                    break
                details = getattr(msg, "stop_details", None)
                raise ProviderInvocationError(f"Claude declined the brief ({getattr(details, 'category', None)})")
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            try:
                if msg.stop_reason == "max_tokens":
                    raise ValidationError("the answer was cut off (max_tokens)")
                raw = json.loads(text)
                sb = coerce_storyboard(raw, **coerce)
            except (ValidationError, json.JSONDecodeError) as exc:
                if best is not None:
                    break
                if attempt >= self._passes:
                    raise ProviderInvocationError(f"Claude produced no usable storyboard: {exc}") from exc
                messages = [*messages, {"role": "assistant", "content": msg.content},
                            {"role": "user", "content": f"That storyboard could not be used ({exc}). Write it again."}]
                continue
            notes = review(raw, sb, duration=duration)
            rounds.append({"attempt": attempt + 1, "notes": notes})
            if best is None or len(notes) <= len(best[1]):
                best = (sb, notes)
            if not notes or attempt >= self._passes:
                break
            # Append-only: the assistant turn goes back unchanged (thinking blocks included), then the notes.
            messages = [*messages, {"role": "assistant", "content": msg.content},
                        {"role": "user", "content": review_message(notes)}]
        if best is None:  # unreachable by construction (every path without a draft raises above)
            raise ProviderInvocationError("Claude produced no storyboard")
        sb, notes = best
        cost = usage_cost(served_by, usage)
        logger.info("claude.story", model=served_by, rounds=len(rounds), notes_left=len(notes), cost_usd=cost,
                    **{k: usage.get(k, 0) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens")})
        return {"storyboard": sb.model_dump(), "model": served_by, "attempt": len(rounds),
                "model_license": self.license.as_dict(), "review": rounds, "usage": usage, "cost_usd": cost}


def _error_kind(anthropic: Any, exc: Exception) -> str:
    """Name the failure for the log/warning without leaking request contents."""
    for name in ("AuthenticationError", "PermissionDeniedError", "NotFoundError", "RateLimitError",
                 "BadRequestError", "APIStatusError", "APITimeoutError", "APIConnectionError"):
        cls = getattr(anthropic, name, None)
        if cls is not None and isinstance(exc, cls):
            return name
    return type(exc).__name__


__all__ = ["ClaudeStoryProvider", "usage_cost"]
