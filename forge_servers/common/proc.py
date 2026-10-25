"""Small process helpers shared by servers that run an engine as a child process."""

from __future__ import annotations

import os
import socket
import subprocess
import sys


def free_port() -> int:
    """A currently unused TCP port on localhost (the engine binds it a moment later; the race is acceptable here)."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def kill_tree(pid: int) -> None:
    """Kill a process and everything it started (ComfyUI spawns helpers)."""
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=15)  # noqa: S603,S607
        else:
            import signal

            os.killpg(os.getpgid(pid), signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass


def minimal_env(extra: dict[str, str]) -> dict[str, str]:
    """Environment for an engine child: the few variables a Python/CUDA process needs, plus ``extra``.

    The parent's environment may hold secrets (API keys, tokens); an image engine has no business seeing them.
    """
    keep = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "PATH", "PATHEXT", "TEMP", "TMP", "COMSPEC", "PROGRAMDATA",
            "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "LANG", "LC_ALL", "HOME", "USERPROFILE", "LOCALAPPDATA",
            "APPDATA", "CUDA_VISIBLE_DEVICES", "NVIDIA_VISIBLE_DEVICES")
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    env.update(extra)
    return env
