"""Per-call context shared between the router and providers without widening the provider interface.

``MCPProvider.invoke(capability, payload)`` is the stable contract (the MVP in-process providers
implement it), so run metadata travels in context variables instead: which project/capability a call
belongs to (used to label progress events) and an optional progress sink (used by tests and tools).
"""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

# {"project_id": str|None, "capability": str, "provider": str}
job_context: ContextVar[dict[str, Any] | None] = ContextVar("forge_job_context", default=None)

# Called as sink(progress, total, message) for every MCP progress notification of the current call.
progress_sink: ContextVar[Callable[[float | None, float | None, str | None], None] | None] = ContextVar(
    "forge_progress_sink", default=None)
