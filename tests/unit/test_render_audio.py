import numpy as np
import pytest

from core.security import safe_join
from services.audio.mixer import mix_audio
from services.audio.music import SR, generate_music, read_wav, write_wav
from services.render.characters import luminance, make_identity
from services.shot import build_timeline, resolution_for
from services.story.schemas import template_storyboard

pytestmark = pytest.mark.unit


def test_resolution_for_formats_even_dims():
    assert resolution_for("16:9", 720) == (1280, 720)
    assert resolution_for("9:16", 720) == (720, 1280)
    assert resolution_for("1:1", 360) == (360, 360)
    assert all(v % 2 == 0 for v in resolution_for("16:9", 361))


def test_timeline_stretches_shots_to_real_speech():
    sb = template_storyboard("a robot makes coffee", duration=15)
    ids = {c.id: make_identity(c.model_dump()).to_dict() for c in sb.characters}
    long = {f"{s.id}_{i}": 9.0 for s in sb.shots for i, _ in enumerate(s.dialogue)}
    tl = build_timeline(sb, ids, width=640, height=360, fps=12, line_durations=long)
    assert tl["duration"] > 15
    for sh in tl["shots"]:
        for ln in sh["lines"]:
            assert ln["end"] <= sh["duration"]
    starts = [s["start"] for s in tl["shots"]]
    assert starts == sorted(starts) and starts[0] == 0


def test_identity_contrast_guard():
    ident = make_identity({"id": "r", "kind": "robot",
                           "colors": {"primary": "#111111", "secondary": "#111111", "accent": "#101010"}})
    assert luminance(ident.accent) > 0.5
    assert abs(luminance(ident.secondary) - luminance(ident.primary)) >= 0.1
    assert make_identity({"id": "r", "kind": "robot"}, 1).primary != make_identity({"id": "r", "kind": "robot"}, 0).primary


def test_identity_is_deterministic():
    c = {"id": "hero", "kind": "human", "colors": {}}
    assert make_identity(c).to_dict() == make_identity(c).to_dict()


def test_music_and_mix_never_clip_and_duck(tmp_path):
    m = generate_music(4, "upbeat", 120)
    assert len(m) == 4 * SR and np.abs(m).max() <= 0.81
    tone = (0.9 * np.sin(2 * np.pi * 220 * np.arange(SR) / SR)).astype(np.float32)
    v = write_wav(tmp_path / "v.wav", tone)
    out = mix_audio(tmp_path / "mix.wav", 4, music=m, voice_clips=[{"path": str(v), "start": 1.0}])
    mix, sr = read_wav(out)
    assert sr == SR and len(mix) == 4 * SR and np.abs(mix).max() <= 1.0
    assert np.abs(mix[int(1.5 * SR):int(1.9 * SR)]).std() > 0


def test_safe_join_blocks_traversal(tmp_path):
    assert safe_join(tmp_path, "a/b.txt").parent.name == "a"
    for bad in ("../x", "a/../../x", "/etc/passwd"):
        try:
            p = safe_join(tmp_path, bad)
            assert tmp_path.resolve() in p.parents  # anything that resolves must stay inside
        except PermissionError:
            pass
    with pytest.raises(PermissionError):
        safe_join(tmp_path, "../x")
