"""Phase 3 through the API: the character gate shows 3 AI concept options and the chosen one drives the colours.

Runs the real pipeline and the real forge-comfy server against a protocol-faithful fake ComfyUI (the real engine is
exercised by tests/integration). The look is "storybook 2D" so Blender is out of the picture and these stay fast.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from services.orchestrator.concepts import apply_palette
from services.render.characters import make_identity
from tests.conftest import _running_app
from tests.fixtures.fake_comfy import FakeComfy

pytestmark = pytest.mark.e2e

BRIEF = {"name": "Concept Film", "brief": "A cheerful barista robot and a rushed customer share a funny moment.",
         "duration_seconds": 6, "style": "warm storybook 2D animation", "voice": False, "music": False}


@pytest.fixture
def fake():
    f = FakeComfy(step_delay=0.0).start()
    yield f
    f.stop()


def env(monkeypatch, tmp_path, url: str, *, weights: bool = True) -> None:
    if weights:
        w = tmp_path / "models" / "comfy-models" / "checkpoints" / "v1-5-pruned-emaonly.safetensors"
        w.parent.mkdir(parents=True)
        w.write_bytes(b"weights")
    monkeypatch.setenv("MODELS_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("COMFYUI_URL", url)
    monkeypatch.setenv("GPU_BUDGET_MB", "-1")


async def until(client, pid, predicate, timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        s = (await client.get(f"/api/v1/projects/{pid}/status")).json()
        if predicate(s):
            return s
        if s["run_state"] == "failed":
            raise AssertionError(f"run failed: {s['error']}")
        await asyncio.sleep(0.3)
    raise AssertionError("timed out waiting for the pipeline")


async def start(client, auto: bool) -> str:
    pid = (await client.post("/api/v1/projects", json=BRIEF)).json()["id"]
    r = await client.post(f"/api/v1/projects/{pid}/generate",
                          json={"quality": "preview", "resolution": "320x180", "auto_approve": auto})
    assert r.status_code == 200
    return pid


def at_characters(s) -> bool:
    return s["awaiting"] == "characters" and s["run_state"] == "awaiting_approval"


async def reach_characters_gate(client) -> tuple[str, dict]:
    pid = await start(client, auto=False)
    await until(client, pid, lambda s: s["awaiting"] == "story")
    await client.post(f"/api/v1/projects/{pid}/artifacts/story/approve")
    return pid, await until(client, pid, at_characters)


async def test_the_character_gate_offers_three_ai_options_each_with_a_palette(tmp_path, monkeypatch, fake):
    env(monkeypatch, tmp_path, fake.url)
    async with _running_app(tmp_path, monkeypatch, servers=True, tier="T1") as client:
        pid, s = await reach_characters_gate(client)
        chars = s["characters"]
        assert len(chars) >= 2
        for i, ch in enumerate(chars):
            assert ch["concept_source"] == "ai" and len(ch["concept_options"]) == 3
            assert len({o["seed"] for o in ch["concept_options"]}) == 3
            img = await client.get(f"/api/v1/projects/{pid}/files/{ch['concept_image']}")
            assert img.status_code == 200 and img.content[:4] == b"\x89PNG"
            for v, (variant, option) in enumerate(zip(ch["variants"], ch["concept_options"], strict=True)):
                # the option's palette IS the variant's colour scheme (after the readability repair), except that a later
                # character's main colour moves when it would match an earlier one's (graph._distinct_from), and its
                # readable trim follows it. The fake engine's random pictures collide now and then: this test failed
                # about one run in four when it expected the first character's rule of every character.
                expected = apply_palette(variant, option["palette"], ch["kind"])
                if i > 0:
                    expected.update({k: variant[k] for k in ("primary", "secondary", "accent")})
                assert variant == expected
                assert variant["primary"] not in {c["variants"][v]["primary"] for c in chars[:i]}
        seeds = [g["5"]["inputs"]["seed"] for g in fake.submitted]
        assert len(seeds) == 3 * len(chars) and len(set(seeds)) == len(seeds)  # nobody shares a picture
        assert not any("AI concept art" in w for w in s["warnings"])


async def test_the_chosen_concept_becomes_the_locked_character_colours(tmp_path, monkeypatch, fake):
    env(monkeypatch, tmp_path, fake.url)
    async with _running_app(tmp_path, monkeypatch, servers=True, tier="T1") as client:
        pid, s = await reach_characters_gate(client)
        first = s["characters"][0]
        r = await client.post(f"/api/v1/projects/{pid}/characters/{first['id']}/select", json={"variant": 1})
        assert r.status_code == 200
        assert (await client.post(f"/api/v1/projects/{pid}/artifacts/characters/approve")).status_code == 200
        s = await until(client, pid, lambda s: s["awaiting"] == "scenes")
        locked = next(c for c in s["characters"] if c["id"] == first["id"])
        chosen_palette = locked["concept_options"][1]["palette"]
        assert locked["identity"] == locked["variants"][1]  # the chosen option, not the default one
        assert locked["identity"] == apply_palette(locked["identity"], chosen_palette, locked["kind"])
        original = make_identity({"id": first["id"], "name": first["name"], "kind": first["kind"]}, 0)
        assert locked["identity"]["primary"] != original.primary or locked["identity"]["accent"] != original.accent


async def test_asking_for_changes_gives_new_pictures_not_the_same_ones(tmp_path, monkeypatch, fake):
    env(monkeypatch, tmp_path, fake.url)
    async with _running_app(tmp_path, monkeypatch, servers=True, tier="T1") as client:
        pid, s = await reach_characters_gate(client)
        n_first = len(fake.submitted)
        before = {c["id"]: [o["seed"] for o in c["concept_options"]] for c in s["characters"]}
        r = await client.post(f"/api/v1/projects/{pid}/artifacts/characters/reject", json={"feedback": "make them friendlier"})
        assert r.status_code == 200
        await asyncio.sleep(0.5)
        s = await until(client, pid, at_characters)
        after = {c["id"]: [o["seed"] for o in c["concept_options"]] for c in s["characters"]}
        assert len(fake.submitted) == 2 * n_first
        assert all(before[k] != after[k] for k in before)


async def test_without_a_reachable_engine_the_gate_still_works_and_says_why(tmp_path, monkeypatch):
    env(monkeypatch, tmp_path, "http://127.0.0.1:9")  # nothing listens here
    async with _running_app(tmp_path, monkeypatch, servers=True, tier="T1") as client:
        pid, s = await reach_characters_gate(client)
        for ch in s["characters"]:
            assert ch["concept_source"] == "generated" and ch["concept_options"] == []
            base = make_identity({"id": ch["id"], "name": ch["name"], "kind": ch["kind"],
                                  "colors": s["story"]["characters"][s["characters"].index(ch)]["colors"]}, 0)
            assert ch["variants"][0]["primary"] == base.primary  # the original, un-recoloured options
        assert sum("AI concept art is not available" in w for w in s["warnings"]) == 1  # one warning, not one per character


async def test_a_cpu_only_worker_never_asks_for_ai_concepts_and_shows_no_warning(tmp_path, monkeypatch, fake):
    env(monkeypatch, tmp_path, fake.url)
    async with _running_app(tmp_path, monkeypatch, servers=True, tier="T0") as client:
        pid, s = await reach_characters_gate(client)
        assert all(c["concept_source"] == "generated" for c in s["characters"])
        assert fake.submitted == [] and not any("AI concept" in w for w in s["warnings"])
