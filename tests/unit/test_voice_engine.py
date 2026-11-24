"""The acting-voice engine: which model a line gets, one model in video memory at a time, and what a line may ask for."""

from __future__ import annotations

import json
import wave
from pathlib import Path

import pytest

from forge_servers.audio import chatterbox_engine as ce

pytestmark = pytest.mark.unit


def test_a_line_gets_the_model_it_asks_for_when_installed_and_the_other_one_when_not(monkeypatch):
    monkeypatch.setattr(ce, "installed", lambda: ["standard", "turbo"])
    assert ce.ChatterboxEngine.resolve("turbo") == "turbo"
    assert ce.ChatterboxEngine.resolve("") == "standard"  # the documentary narrator keeps the model it was tuned on
    monkeypatch.setattr(ce, "installed", lambda: ["standard"])
    assert ce.ChatterboxEngine.resolve("turbo") == "standard"
    monkeypatch.setattr(ce, "installed", lambda: ["turbo"])
    assert ce.ChatterboxEngine.resolve("standard") == "turbo"


class FakeProc:
    """Stands in for the worker: answers 'ready', then one reply per line."""

    def __init__(self, env: dict[str, str]):
        self.model = env["VOICE_MODEL"]
        self.lines: list[dict] = []
        self.killed = False
        outer = self

        class In:
            def write(self, s: str) -> None:
                outer.lines.append(json.loads(s))
                outer.pending.append(json.dumps({"ok": True, "seconds": 1.0, "took": 0.5, "sr": 24000}) + "\n")

            def flush(self) -> None:
                pass

        class Out:
            def readline(self) -> str:
                return outer.pending.pop(0)

        self.pending = [json.dumps({"ready": True, "model": self.model}) + "\n"]
        self.stdin, self.stdout = In(), Out()

    def poll(self):
        return 0 if self.killed else None

    def kill(self) -> None:
        self.killed = True

    def wait(self, timeout: float = 0) -> int:
        return 0


def test_switching_model_restarts_the_worker_and_only_turbo_gets_the_tag(monkeypatch, tmp_path):
    started: list[FakeProc] = []

    def popen(cmd, **kw):
        started.append(FakeProc(kw["env"]))
        return started[-1]

    monkeypatch.setattr(ce, "installed", lambda: ["standard", "turbo"])
    monkeypatch.setattr(ce.subprocess, "Popen", popen)
    monkeypatch.setattr(ce.ChatterboxEngine, "_proc", None)
    kw = {"exaggeration": 0.9, "cfg_weight": 0.3, "temperature": 0.8}
    a = ce.ChatterboxEngine.speak("Shh.", tmp_path / "r.wav", tmp_path / "a.wav", model="turbo", tag="[whispering]", **kw)
    b = ce.ChatterboxEngine.speak("Hello.", tmp_path / "r.wav", tmp_path / "b.wav", model="turbo", tag="[happy]", **kw)
    assert len(started) == 1 and a["model"] == b["model"] == "turbo"
    assert started[0].lines[0]["tag"] == "[whispering]"
    c = ce.ChatterboxEngine.speak("Once upon a time.", tmp_path / "r.wav", tmp_path / "c.wav", model="standard", tag="[narration]", **kw)
    assert len(started) == 2 and started[0].killed and c["model"] == "standard"
    assert started[1].model == "standard" and started[1].lines[0]["tag"] == ""  # the standard model is never sent a tag
    ce.ChatterboxEngine.stop()


def test_every_reference_voice_is_long_enough_for_turbo():
    """Turbo refuses a reference clip of 5 s or less."""
    refs = sorted((Path(__file__).resolve().parents[2] / "assets_library" / "voices").glob("*.wav"))
    if not refs:
        pytest.skip("no reference voices installed")
    for p in refs:
        with wave.open(str(p), "rb") as w:
            assert w.getnframes() / w.getframerate() > 5.5, p.name
