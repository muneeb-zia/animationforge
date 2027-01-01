"""Faceless Shorts: every cut lands on a spoken word, and captions keep the script's spelling."""

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from scripts.make_faceless import Clock, cards_of, display_words, plan_shots, timed, upload_text
from services.audio import shorts_audio as sa
from services.audio.doc_sfx import TAGS
from services.render.ffmpeg import ffmpeg_exe
from services.render.grade import GRADES, look_filter
from services.render.kinetic_captions import phrase_y, phrases
from services.story import doc_short
from services.story.doc_film import ShortError

CONFIG = Path(__file__).resolve().parents[2] / "config" / "faceless" / "tunguska.json"


def line(text, seconds=2.0, **kw):
    words = text.split()
    step = seconds / len(words)
    return {"text": text, "seconds": seconds, "words": [{"text": w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(words)], **kw}


def test_a_moment_can_be_named_by_a_word():
    clock = Clock([line("one two three four"), line("five six", gap=0.5)])
    assert clock({"line": 0, "start": True}) == 0.0
    assert clock({"line": 0, "word": "three"}) == 1.0
    assert abs(clock({"line": 1, "word": "six"}) - 3.16) < 1e-6
    assert abs(clock({"line": 1, "end": True}) - 4.66) < 1e-6
    assert clock({"end": True}) > clock({"line": 1, "end": True})


def test_captions_keep_the_script_spelling_on_the_spoken_clock():
    ln = line("nineteen oh eight was hot")
    shown = display_words({"text": ln["text"], "caption": "1908 was hot"}, ln["words"])
    assert [w["text"] for w in shown] == ["1908", "was", "hot"]
    assert shown[0]["start"] == 0.0
    assert shown[-1]["end"] == ln["words"][-1]["end"]


def test_phrases_are_short_break_on_punctuation_and_never_overlap():
    words = [{"text": t, "start": i * 0.3, "end": i * 0.3 + 0.25} for i, t in enumerate("the sky split in two. Then it exploded and nobody came".split())]
    groups = phrases(words)
    assert all(len(g["words"]) <= 3 for g in groups)
    assert any(g["words"][-1]["text"] == "two." for g in groups)
    for a, b in zip(groups, groups[1:], strict=False):
        assert a["end"] <= b["start"]


def test_a_line_can_lift_its_own_caption():
    a, b = phrases([{"text": "Up.", "start": 0.0, "end": 0.4, "y": 0.2}, {"text": "Down.", "start": 0.6, "end": 1.0}])
    assert (phrase_y(a, 0.745), phrase_y(b, 0.745)) == (0.2, 0.745)


def test_a_caption_off_the_picture_is_refused():
    shots = [{"doc": {"view": "x"}}]
    for cfg in ({"captions_y": 0.95}, {"lines": [{"text": "Hello.", "captions_y": 0.02}]}):
        assert any("captions_y" in m for m in doc_short.review({"shots": shots, "style": "story", **cfg})[0])


def test_shot_times_scale_with_the_voice():
    clock = Clock([line("a b c d")])
    d = timed({"kind": "forest", "camera": [{"u": 0, "pos": [0, 0, 1], "aim": [0, 1, 1], "lens": 30}, {"u": 1, "pos": [1, 0, 1], "aim": [0, 1, 1], "lens": 30}], "blast_u": 0.5,
               "shake": [[0.5, 1.0]], "hit_word": [0, "c"], "fireball": {"u0": 0.0, "u1": 1.0}}, 4.0, 0.0, clock)
    assert d["seconds"] == 4.0 and d["camera"][1]["t"] == 4.0 and d["blast_at"] == 2.0
    assert d["shake"] == [[2.0, 1.0]] and d["hit_at"] == 1.0 and d["fireball"]["t1"] == 4.0
    assert "blast_u" not in d and "u" not in d["camera"][0]


def test_what_a_world_does_can_wait_for_a_spoken_word():
    shot, _ = doc_short.expand_shot({"world": "catseye", "view": "stud", "until": [0], "cues": {"iron": [0, "c"], "done": [0]}}, 1, 3, "")
    d = timed(shot["doc"], 3.0, 0.5, Clock([line("a b c d")]))
    assert d["cues"]["iron"] == 0.5  # said at 1.0 s, in a shot that starts at 0.5 s
    assert d["cues"]["done"] > d["cues"]["iron"]
    with pytest.raises(ShortError):
        timed(doc_short.expand_shot({"view": "x", "cues": {"iron": [0, "zinc"]}}, 1, 3, "")[0]["doc"], 3.0, 0.0, Clock([line("a b c d")]))


def test_a_fraction_of_a_shot_becomes_seconds_at_any_depth():
    clock = Clock([line("a b c d")])
    d = timed({"kind": "sea", "camera": [{"u": 0, "pos": [0, 0, 1], "aim": [0, 1, 1], "lens": 30}], "tsunami": {"t0_u": 0.25, "dur_u": 0.5}, "view_u": [[0.5, 10, 20]], "sparks_u": [[0.5], [1.0]],
               "blast_word": [0, "b"], "rings": [{"t0_u": 0.1}]}, 4.0, 0.0, clock)
    assert d["tsunami"] == {"t0": 1.0, "dur": 2.0}
    assert d["view"] == [[2.0, 10, 20]] and d["sparks"] == [2.0, 4.0]
    assert d["blast_at"] == 0.5 and d["rings"][0]["t0"] == 0.4


def test_a_starred_word_stays_red_and_loses_its_stars():
    ln = line("the loudest sound")
    shown = display_words({"text": ln["text"], "caption": "The *loudest* sound"}, ln["words"])
    assert [w["text"] for w in shown] == ["The", "loudest", "sound"]
    assert [w["stress"] for w in shown] == [False, True, False]
    punctuated = display_words({"text": "it tore apart", "caption": "it tore *apart.*"}, line("it tore apart")["words"])
    assert punctuated[-1]["text"] == "apart." and punctuated[-1]["stress"]


def test_a_number_runs_up_to_its_total_and_then_holds():
    clock = Clock([line("a b c d", seconds=4.0)])
    cfg = {"cards": [{"text": "{} KM", "count": [0, 4800], "rise": 1.0, "from": {"line": 0, "word": "a"}, "to": {"line": 0, "end": True}, "y": 0.3}, {"text": "1883", "style": "year", "from": {"line": 0, "word": "c"}, "to": {"line": 0, "end": True}}]}
    cards = cards_of(cfg, clock)
    assert cards[-1]["text"] == "1883" and cards[-1]["kind"] == "year"
    run = cards[:-1]
    assert run[0]["text"] != "4,800 KM" and run[-1]["text"] == "4,800 KM"
    assert run[-1]["t1"] == round(clock({"line": 0, "end": True}), 3)
    assert all(a["t1"] == b["t0"] for a, b in zip(run, run[1:], strict=False))


def test_each_film_can_have_its_own_finish():
    plain = look_filter({}, 1080, 1920)
    assert "split" not in plain and "vignette" not in plain and "colorbalance" not in plain and plain.startswith("scale=1080:1920")
    graded = look_filter({"glow": 0.4, "vignette": 0.5, "lights": [0.05, 0.0, -0.04]}, 1080, 1920)
    assert "blend=all_mode=screen" in graded and "vignette" in graded and "rh=0.05" in graded


@pytest.mark.parametrize("grey", [(128, 128, 128), (190, 180, 160), (60, 70, 90)])
def test_the_finish_does_not_tint_the_film(grey):
    """ffmpeg's eq took two units off both colour channels each time it touched the saturation: every film came out green."""
    source = np.full((384, 216, 3), grey, np.uint8).tobytes()
    for name, finish in {"film": look_filter({"gamma": 1.0, "saturation": 1.04}, 216, 384), **GRADES}.items():
        r = subprocess.run([ffmpeg_exe(), "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "216x384", "-r", "24", "-i", "-", "-vf", f"{finish},format=rgb24",
                            "-f", "rawvideo", "-"], input=source, capture_output=True, check=True)
        middle = np.frombuffer(r.stdout, np.uint8).reshape(384, 216, 3)[182:202, 98:118].reshape(-1, 3).mean(0)
        was, now = np.array(grey) - np.mean(grey), middle - middle.mean()
        assert np.abs(now - was).max() < (7 if grey[0] != grey[1] else 2.0), (name, middle)


def test_the_upload_sheet_says_what_youtube_asks():
    cfg = {"title": "A Film", "description": "About it.", "tags": ["#a", "#shorts"], "sources": ["http://x"], "credits": ["Earth imagery: NASA."], "pinned": "What do you think?"}
    text = upload_text(cfg)
    assert "A Film #shorts" in text and "http://x" in text and "NASA" in text and "AI use" in text and "What do you think?" in text


def test_every_anchor_in_every_film_exists_and_shots_run_forward():
    configs = sorted(CONFIG.parent.glob("*.json"))
    assert len(configs) >= 5
    for path in configs:
        cfg = doc_short.expand(json.loads(path.read_text(encoding="utf-8")))
        lines = [line(ln["text"], seconds=len(ln["text"].split()) * 0.4, **{k: v for k, v in ln.items() if k != "text"}) for ln in cfg["lines"]]
        clock = Clock(lines)
        shots = plan_shots(cfg, clock)
        assert abs(sum(s["seconds"] for s in shots) - clock.end) < 0.05, path.name
        for c in cfg.get("sfx", []):
            assert c["tag"] in TAGS or c["tag"] in sa.SYNTH_TAGS or c["tag"] in sa.SFX_TAGS, f"{path.name}: {c['tag']}"
            clock(c)
        for amb in cfg.get("ambience", []):
            clock(amb["until"])
        for gap in cfg.get("dropouts", []):
            assert clock(gap["from"]) <= clock(gap["to"]), path.name
        assert cards_of(cfg, clock) is not None
        assert len(upload_text(cfg).split("\n")[1]) <= 100, f"{path.name}: the title is too long for YouTube"


def test_a_sparse_ambience_cannot_be_louder_than_a_steady_one():
    from services.audio import ambience

    clock_bed, _ = ambience.source_audio("clock", 44100 * 6, Path("nowhere"), "ffmpeg")
    assert float(np.abs(clock_bed).max()) <= ambience.LEVEL * ambience.MAX_CREST + 1e-3


def test_the_documentary_sounds_are_loud_and_clean():
    for tag in TAGS:
        x = sa.synth(tag, 1)
        assert np.isfinite(x).all() and 0.5 < float(np.abs(x).max()) <= 0.91


def test_a_running_year_holds_steady_for_its_whole_moment():
    from PIL import Image, ImageChops

    from services.render.stickers import draw_overlays

    font = Path(__file__).resolve().parents[2] / "assets_library" / "fonts" / "Anton-Regular.ttf"
    if not font.is_file():
        pytest.skip("caption font not installed")
    year = [{"kind": "year", "text": "1927", "t0": 1.0, "t1": 1.2, "track": [[0.0, 0.5, 0.2]], "scale": 1.4}]
    def at(t):
        return draw_overlays(Image.new("RGBA", (360, 640), (0, 0, 0, 255)), year, t, font)
    assert at(1.0).getbbox() is not None
    assert ImageChops.difference(at(1.0).convert("RGB"), at(1.19).convert("RGB")).getbbox() is None
    assert at(1.2).convert("L").getextrema() == (0, 0)


def _narration(phrases: list[tuple[float, float]], seconds: float = 8.0) -> np.ndarray:
    v = np.zeros(int(seconds * sa.SR), dtype=np.float32)
    for a, b in phrases:
        t = np.arange(int((b - a) * sa.SR)) / sa.SR
        v[int(a * sa.SR):int(a * sa.SR) + len(t)] = 0.3 * np.sin(2 * np.pi * 180 * t)
    return v


def test_a_documentary_bed_stays_down_through_a_breath_and_comes_up_only_in_a_real_pause():
    """The music surged between phrases: 13 dB of dip, sprung back in every breath."""
    v = _narration([(0.5, 2.0), (2.4, 4.0), (6.5, 7.5)])  # a 0.4 s breath, then a 2.5 s pause
    env = sa.documentary_duck(v, len(v))
    at = lambda t: float(env[int(t * sa.SR)])  # noqa: E731
    down = 10 ** (-sa.DOC_DUCK_DB / 20)
    assert at(1.8) < down * 1.1 and at(2.2) < down * 1.15      # still down in the breath
    assert at(6.2) > 0.85                                       # up again in the long pause
    assert float(np.abs(np.diff(env)).max()) * sa.SR < 3.0      # it moves slowly: no pumping


def test_a_documentary_mix_is_clean_while_a_kids_mix_keeps_its_soft_clipper():
    v = _narration([(0.0, 1.0)], 1.0) * 4.0  # far too loud on purpose
    music = np.zeros((len(v), 2), dtype=np.float32)
    doc = sa.mix_stereo(1.0, voice=[(v, 0.0)], music=music, effects=[], style="documentary")
    kids = sa.mix_stereo(1.0, voice=[(v, 0.0)], music=music, effects=[])
    ratio = doc[:, 0] / np.maximum(np.abs(v * sa.VOICE_LIFT), 1e-6) * np.sign(v)
    assert np.abs(doc).max() <= 0.97 + 1e-6 and np.std(ratio[np.abs(v) > 0.5]) < 1e-3  # one gain for the whole mix
    assert np.abs(kids).max() < 0.97 and not np.allclose(kids[:, 0] / np.abs(kids[:, 0]).max(), doc[:, 0] / np.abs(doc[:, 0]).max(), atol=1e-3)


def test_the_critic_is_read_by_its_first_word_only():
    from services.review import critic

    assert critic.says_yes("Yes.") and critic.says_yes("yes, a man at the left edge")
    assert not critic.says_yes("No") and not critic.says_yes("no, nobody") and not critic.says_yes("")
    assert not critic.says_yes("There is no person, yes the sea is empty")  # a sentence that is not an answer is not a yes


def test_frames_are_taken_where_they_are_asked_for(tmp_path):
    import cv2

    from services.render import plates

    clip = tmp_path / "ramp.mp4"
    w = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"mp4v"), 12, (64, 64))
    for i in range(24):
        w.write(np.full((64, 64, 3), i * 10, np.uint8))
    w.release()
    first, last = plates.frames_at(clip, [0.0, 1.0], tmp_path)
    assert float(cv2.imread(str(first)).mean()) < 20 < 200 < float(cv2.imread(str(last)).mean())


def test_the_music_starts_where_it_stays_steady_not_before_a_burst_of_strings():
    """Long Note Four: a low drone, then at 10 s high strings 25 dB louder; both Shorts began at 0 s, into it."""
    from services.audio import score

    sr = 8000
    t = np.arange(60 * sr) / sr
    x = 0.05 * np.sin(2 * np.pi * 110 * t).astype(np.float32)
    burst = (t >= 10) & (t < 16)
    x[burst] += 0.9 * np.sin(2 * np.pi * 2600 * t[burst])                # a high violin, very loud
    start = score.steady_start(x.astype(np.float32), sr, 30.0)
    assert start >= 16.0 or start + 31.0 <= 10.0                          # the film's whole window misses the burst
    assert score.strong_start(x.astype(np.float32), sr, 30.0) < 10.0      # the old rule walked straight into it


def test_a_documentary_bed_holds_a_swell_down_and_darkens_its_highs():
    n = 12 * sa.SR
    t = np.arange(n) / sa.SR
    low = 0.05 * np.sin(2 * np.pi * 150 * t)
    loud = np.where((t > 6) & (t < 9), 0.6, 0.0) * np.sin(2 * np.pi * 3500 * t)
    bed = np.stack([low + loud, low + loud], axis=1).astype(np.float32)
    out = sa.documentary_bed(bed)
    rms = lambda a, b, x: float(np.sqrt(np.mean(x[int(a * sa.SR):int(b * sa.SR), 0] ** 2)))  # noqa: E731
    before = 20 * np.log10(rms(7.5, 8.5, bed) / rms(2, 4, bed))
    after = 20 * np.log10(rms(7.5, 8.5, out) / rms(2, 4, out))
    assert before > 15 and after < sa.BED_SWELL_DB + 1.5                   # a 20 dB surge comes out a murmur


def test_the_critic_is_read_by_its_last_people_line():
    from services.review import critic

    assert critic.labelled("A calm sea. On the far left a man in profile.\nPEOPLE: yes") is True
    assert critic.labelled("Nobody is here, people: yes would be wrong.\n\nPEOPLE: no") is False   # the last line wins
    assert critic.labelled("PEOPLE: **Yes**") is True and critic.labelled("a calm sea") is None
