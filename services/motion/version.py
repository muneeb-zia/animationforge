"""What a cached motion plan depends on besides its inputs: the planner's own code and the runtime it plans with.

The forge-motion server puts this in its version, and the version is part of every cache key (forge_gateway.cache).
With the motion library's fingerprint alone, the 30 Nov give fix (a held object stays up until the hand-over) never
reached The Last Cookie when it was made again on 4 Dec: its three plans came back from the cache, made by the
planner as it was before the fix, and the cookie still dipped to Mimi's knee before she offered it.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from forge_blender_runtime import RUNTIME_VERSION

HERE = Path(__file__).resolve().parent


def source_fingerprint(folder: Path = HERE) -> str:
    """10 hex digits of a hash of every module in ``folder``, name and text.

    Line endings are ignored, so a Windows checkout and a Linux one agree on the same code."""
    h = hashlib.sha256()
    for p in sorted(folder.glob("*.py")):
        h.update(p.name.encode("utf-8") + b"\0" + p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()[:10]


def plan_version() -> str:
    """``plan-<code>+rt-<runtime>``: a change to the planner or to the runtime it uses makes every cached plan miss."""
    return f"plan-{source_fingerprint()}+rt-{RUNTIME_VERSION}"
