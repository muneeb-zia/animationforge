"""Rhubarb Lip Sync: audio (+ optional transcript) -> timed mouth shapes (visemes).

Rhubarb emits nine mouth shapes (A-H plus X = rest). We wrap its JSON in a small versioned document of our
own (``animationforge.visemes/1``) so the rest of the system never depends on Rhubarb's exact format and
the recogniser can be swapped later. Passing the spoken text (``-d``) markedly improves accuracy even when
the recording deviates a little from it.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from core.errors import ErrorCode
from forge_servers.common.errors import ForgeToolError, unavailable

SHAPES = set("ABCDEFGHX")
SCHEMA = "animationforge.visemes/1"
MAX_TRANSCRIPT = 2000


def to_viseme_document(data: dict[str, Any], *, engine: str) -> dict[str, Any]:
    cues = data.get("mouthCues") or []
    if not cues:
        raise ValueError("rhubarb returned no mouth cues")
    out, prev_end = [], None
    for c in cues:
        start, end, shape = float(c["start"]), float(c["end"]), str(c["value"])
        if shape not in SHAPES:
            raise ValueError(f"unknown mouth shape '{shape}'")
        if end < start or (prev_end is not None and abs(start - prev_end) > 1e-3):
            raise ValueError("mouth cues are not contiguous")
        out.append({"start": start, "end": end, "shape": shape})
        prev_end = end
    return {"schema": SCHEMA, "engine": engine, "duration": float(data["metadata"]["duration"]), "cues": out}


def parse_progress(line: str) -> float | None:
    """Rhubarb's ``--machineReadable`` mode prints one JSON object per line on stderr."""
    try:
        obj = json.loads(line)
    except ValueError:
        return None
    if isinstance(obj, dict) and obj.get("type") == "progress":
        return float(obj["value"])
    return None


async def run(
    binary: Path, wav: Path, text: str, recognizer: str, *, timeout: float,
    on_progress: Callable[[float], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    """Run Rhubarb and return its raw JSON. Raises coded tool errors."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "cues.json"
        cmd = [str(binary), "-f", "json", "--machineReadable", "-r", recognizer, "-o", str(out)]
        if text.strip():
            dialog = Path(tmp) / "dialog.txt"
            dialog.write_text(text.strip()[:MAX_TRANSCRIPT], encoding="utf-8")
            cmd += ["-d", str(dialog)]
        cmd.append(str(wav))
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        except OSError as exc:
            raise unavailable(f"cannot start Rhubarb: {exc}") from exc

        async def pump() -> None:
            assert proc.stderr is not None
            async for raw in proc.stderr:
                p = parse_progress(raw.decode("utf-8", "replace").strip())
                if p is not None and on_progress:
                    await on_progress(p)

        try:
            await asyncio.wait_for(asyncio.gather(pump(), proc.wait()), timeout)
        except TimeoutError as exc:
            proc.kill()
            raise ForgeToolError(ErrorCode.TIMEOUT, f"Rhubarb exceeded {timeout:.0f}s") from exc
        if proc.returncode != 0 or not out.exists():
            raise ForgeToolError(ErrorCode.ENGINE_ERROR, f"Rhubarb failed (exit {proc.returncode})")
        return json.loads(out.read_text(encoding="utf-8"))
