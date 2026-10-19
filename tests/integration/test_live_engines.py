"""Integration tests that need real local engines (skipped automatically when absent)."""

import shutil

import pytest

from core.config import get_settings
from services.audio.tts import available_engine, synthesize
from services.render.ffmpeg import probe_duration

pytestmark = pytest.mark.integration


@pytest.mark.skipif(available_engine() is None, reason="no local TTS engine")
@pytest.mark.parametrize("voice", ["male", "female", "neutral"])
def test_tts_produces_trimmed_audio(tmp_path, voice):
    out = tmp_path / f"{voice}.wav"
    synthesize("Hello there, this is a test.", out, voice)
    assert 0.8 < probe_duration(str(out)) < 8


async def test_ollama_story_roundtrip():
    import httpx

    from forge_gateway.providers.builtin import OllamaStoryProvider

    p = OllamaStoryProvider()
    h = await p.health()
    if h["status"] != "healthy":
        pytest.skip(f"Ollama not ready: {h}")
    out = await p.invoke("story.generate", {
        "brief": {"brief": "A shy robot learns to dance at a party.", "voice": True}, "duration": 15})
    sb = out["storyboard"]
    assert sb["characters"] and sb["shots"] and any(s["dialogue"] for s in sb["shots"])
    assert httpx and get_settings() and shutil
