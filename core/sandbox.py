"""Path sandbox for MCP tool calls (architecture §9.3, defence in depth).

A tool argument that names a file may only point inside the directories the server's manifest allows.
It is enforced twice: by the gateway *before* a call leaves the process, and by the server itself (the
allowed roots reach it through ``FORGE_ALLOWED_PATHS``), so a server exposed over HTTP, or called by
someone other than our gateway, is protected too.

What is refused: relative paths (their meaning depends on a working directory), NUL bytes, ``..`` that
escapes, symlinks/junctions that resolve outside, Windows UNC (``\\\\server\\share``), device (``\\\\.\\``,
``\\\\?\\``) and alternate-data-stream (``file:stream``) forms, and sibling directories that merely share a
prefix with an allowed root (``/jobs-evil`` is not inside ``/jobs``).
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from core.errors import SandboxViolationError

_WIN_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.I)


def _real(p: str | Path) -> str:
    """Canonical form used for comparison: symlinks resolved, case-folded on Windows."""
    return os.path.normcase(os.path.realpath(p))


class PathSandbox:
    def __init__(self, allowed: Iterable[str | Path]) -> None:
        self._roots = [_real(a) for a in allowed]

    @property
    def roots(self) -> list[str]:
        return list(self._roots)

    def check(self, value: str | Path) -> Path:
        """Return the resolved path if it is allowed, else raise ``SandboxViolationError``."""
        raw = str(value)
        if not raw or "\x00" in raw:
            raise SandboxViolationError("path is empty or contains a NUL byte")
        if os.name == "nt":
            if raw.startswith(("\\\\", "//")):
                raise SandboxViolationError(f"UNC/device paths are not allowed: {raw!r}")
            if ":" in raw[2:]:  # `C:` is fine at index 1; any later colon is an alternate data stream
                raise SandboxViolationError(f"alternate data streams are not allowed: {raw!r}")
            if any(_WIN_RESERVED.match(part) for part in re.split(r"[\\/]", raw)[1:]):
                raise SandboxViolationError(f"reserved device name in path: {raw!r}")
        if not os.path.isabs(raw):
            raise SandboxViolationError(f"path must be absolute: {raw!r}")
        resolved = _real(raw)
        for root in self._roots:
            if resolved == root or resolved.startswith(root + os.sep):
                return Path(os.path.realpath(raw))
        raise SandboxViolationError(f"path is outside the allowed directories: {raw!r}")

    # The roots travel to the server process as one environment string.
    def to_env_string(self) -> str:
        return os.pathsep.join(self._roots)

    @classmethod
    def from_env_string(cls, value: str) -> PathSandbox:
        return cls(p for p in value.split(os.pathsep) if p)


def iter_path_args(payload: Mapping[str, Any], patterns: Sequence[str]) -> Iterator[tuple[str, str]]:
    """Yield ``(location, value)`` for every string the dotted *patterns* point at (``*`` = every list item)."""
    for pattern in patterns:
        yield from _walk(payload, pattern.split("."), [])


def _walk(node: Any, parts: list[str], trail: list[str]) -> Iterator[tuple[str, str]]:
    if not parts:
        if isinstance(node, str) and node:
            yield ".".join(trail), node
        return
    head, rest = parts[0], parts[1:]
    if head == "*":
        items = enumerate(node) if isinstance(node, list) else node.items() if isinstance(node, dict) else []
        for key, child in items:
            yield from _walk(child, rest, [*trail, str(key)])
    elif isinstance(node, dict) and head in node:
        yield from _walk(node[head], rest, [*trail, head])


def validate_payload(payload: Mapping[str, Any], path_args: Sequence[str], sandbox: PathSandbox) -> None:
    """Check only the arguments the manifest *declares* as paths; free text is never treated as one."""
    for location, value in iter_path_args(payload, path_args):
        try:
            sandbox.check(value)
        except SandboxViolationError as exc:
            raise SandboxViolationError(f"argument '{location}': {exc}", details={"argument": location}) from exc
