"""Faceless Shorts: every cut lands on a spoken word, and captions keep the script's spelling."""

import json
from pathlib import Path

import numpy as np

from scripts.make_faceless import Clock, cards_of, display_words, look_of, plan_shots, timed, upload_text
from services.audio import shorts_audio as sa
from services.audio.doc_sfx import TAGS
from services.render.kinetic_captions import phrases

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


def test_shot_times_scale_with_the_voice():
    clock = Clock([line("a b c d")])
    d = timed({"kind": "forest", "camera": [{"u": 0, "pos": [0, 0, 1], "aim": [0, 1, 1], "lens": 30}, {"u": 1, "pos": [1, 0, 1], "aim": [0, 1, 1], "lens": 30}], "blast_u": 0.5,
               "shake": [[0.5, 1.0]], "hit_word": [0, "c"], "fireball": {"u0": 0.0, "u1": 1.0}}, 4.0, 0.0, clock)
    assert d["seconds"] == 4.0 and d["camera"][1]["t"] == 4.0 and d["blast_at"] == 2.0
    assert d["shake"] == [[2.0, 1.0]] and d["hit_at"] == 1.0 and d["fireball"]["t1"] == 4.0
    assert "blast_u" not in d and "u" not in d["camera"][0]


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
    plain = look_of({}, 1080, 1920)
    assert "split" not in plain and "vignette" not in plain and "colorbalance" not in plain and plain.startswith("scale=1080:1920")
    graded = look_of({"look": {"glow": 0.4, "vignette": 0.5, "lights": [0.05, 0.0, -0.04]}}, 1080, 1920)
    assert "blend=all_mode=screen" in graded and "vignette" in graded and "rh=0.05" in graded


def test_the_upload_sheet_says_what_youtube_asks():
    cfg = {"title": "A Film", "description": "About it.", "tags": ["#a", "#shorts"], "sources": ["http://x"], "credits": ["Earth imagery: NASA."], "pinned": "What do you think?"}
    text = upload_text(cfg)
    assert "A Film #shorts" in text and "http://x" in text and "NASA" in text and "AI use" in text and "What do you think?" in text


def test_every_anchor_in_every_film_exists_and_shots_run_forward():
    configs = sorted(CONFIG.parent.glob("*.json"))
    assert len(configs) >= 5
    for path in configs:
        cfg = json.loads(path.read_text(encoding="utf-8"))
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
    year = [{"kind": "year", "text": "1927", "t0": 1.0, "t1": 1.2, "track": [[0.0, 0.5, 0.2]], "scale": 1.4}]
    def at(t):
        return draw_overlays(Image.new("RGBA", (360, 640), (0, 0, 0, 255)), year, t, font)
    assert at(1.0).getbbox() is not None
    assert ImageChops.difference(at(1.0).convert("RGB"), at(1.19).convert("RGB")).getbbox() is None
    assert at(1.2).convert("L").getextrema() == (0, 0)
