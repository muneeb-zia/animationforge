"""Result cache: same inputs -> reuse the stored output file, even for a different output path."""

from __future__ import annotations

from pathlib import Path

import pytest

from forge_gateway.cache import CacheSpec, ResultCache

pytestmark = pytest.mark.unit

SPEC = CacheSpec(output_args=["out_path"], result_path_keys=["path"])


def produce(out: Path, content: bytes = b"RIFFfake-audio") -> dict:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(content)
    return {"path": str(out), "duration": 1.5, "engine": "kokoro"}


def test_key_ignores_output_paths_but_not_content_inputs(tmp_path):
    c = ResultCache(tmp_path / "cache")
    a = c.key("voice.synthesize", "v1", {"text": "hi", "out_path": "A"}, SPEC)
    b = c.key("voice.synthesize", "v1", {"text": "hi", "out_path": "B"}, SPEC)
    assert a == b
    assert a != c.key("voice.synthesize", "v1", {"text": "hello", "out_path": "A"}, SPEC)   # input changed
    assert a != c.key("voice.synthesize", "v2", {"text": "hi", "out_path": "A"}, SPEC)      # provider changed
    assert a != c.key("music.generate", "v1", {"text": "hi", "out_path": "A"}, SPEC)        # capability
    assert a != c.key("voice.synthesize", "v1", {"text": "hi", "out_path": "A"}, SPEC, namespace="org2")


def test_content_args_key_on_file_bytes_not_on_the_path(tmp_path):
    c = ResultCache(tmp_path / "cache")
    spec = CacheSpec(output_args=["out_path"], content_args=["wav_path"])
    a, b, d = tmp_path / "p1" / "a.wav", tmp_path / "p2" / "b.wav", tmp_path / "p2" / "d.wav"
    for f, data in ((a, b"same-audio"), (b, b"same-audio"), (d, b"other-audio")):
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(data)
    key = lambda f: c.key("lipsync.visemes", "v", {"wav_path": str(f), "out_path": "x", "text": "hi"}, spec)  # noqa: E731
    assert key(a) == key(b)       # identical audio in different project folders: one cache entry
    assert key(a) != key(d)       # different audio: different entry


def test_key_is_independent_of_dict_order(tmp_path):
    c = ResultCache(tmp_path / "cache")
    assert c.key("x", "v", {"a": 1, "b": [1, 2]}, SPEC) == c.key("x", "v", {"b": [1, 2], "a": 1}, SPEC)


def test_hit_restores_the_file_at_the_new_output_path(tmp_path):
    c = ResultCache(tmp_path / "cache")
    first = {"text": "hi", "out_path": str(tmp_path / "p1" / "line.wav")}
    key = c.key("voice.synthesize", "v1", first, SPEC)
    assert c.get(key, first, SPEC) is None                      # cold
    c.put(key, produce(Path(first["out_path"])), first, SPEC)

    second = {"text": "hi", "out_path": str(tmp_path / "p2" / "other_name.wav")}   # another project
    hit = c.get(c.key("voice.synthesize", "v1", second, SPEC), second, SPEC)
    assert hit is not None
    assert hit["path"] == second["out_path"]                    # result rewritten to the caller's path
    assert Path(second["out_path"]).read_bytes() == b"RIFFfake-audio"
    assert hit["duration"] == 1.5 and hit["engine"] == "kokoro"


def test_corrupted_cache_entry_is_a_miss_and_is_discarded(tmp_path):
    c = ResultCache(tmp_path / "cache")
    p = {"text": "hi", "out_path": str(tmp_path / "o.wav")}
    key = c.key("voice.synthesize", "v1", p, SPEC)
    c.put(key, produce(Path(p["out_path"])), p, SPEC)
    stored = next((tmp_path / "cache").rglob("out_path*"))
    stored.write_bytes(b"tampered")                              # bit-rot or tampering
    assert c.get(key, {"text": "hi", "out_path": str(tmp_path / "o2.wav")}, SPEC) is None
    assert not list((tmp_path / "cache").rglob("result.json"))   # poisoned entry removed


def test_missing_output_file_is_not_cached(tmp_path):
    c = ResultCache(tmp_path / "cache")
    p = {"text": "hi", "out_path": str(tmp_path / "never_written.wav")}
    key = c.key("x", "v", p, SPEC)
    c.put(key, {"path": p["out_path"]}, p, SPEC)                 # the provider "succeeded" but wrote nothing
    assert c.get(key, p, SPEC) is None


def test_disabled_cache_never_stores_or_returns(tmp_path):
    c = ResultCache(tmp_path / "cache", enabled=False)
    p = {"text": "hi", "out_path": str(tmp_path / "o.wav")}
    key = c.key("x", "v", p, SPEC)
    c.put(key, produce(Path(p["out_path"])), p, SPEC)
    assert c.get(key, p, SPEC) is None and not (tmp_path / "cache").exists()


def test_prune_evicts_least_recently_used_entries_over_the_budget(tmp_path):
    import os
    import time

    c = ResultCache(tmp_path / "cache")  # roomy while populating
    keys = []
    for i in range(4):
        p = {"text": f"t{i}", "out_path": str(tmp_path / f"o{i}.wav")}
        k = c.key("x", "v", p, SPEC)
        c.put(k, produce(Path(p["out_path"]), b"x" * 1000), p, SPEC)
        keys.append((k, p))
        entry = next((tmp_path / "cache").rglob(f"{k}"))
        os.utime(entry, (time.time() + i, time.time() + i))      # strictly ordered recency
    sizes = [size for _, size, _ in sorted(c._entries())]  # oldest first
    budget = sum(sizes) - sizes[0]                          # over budget by exactly the oldest entry
    ResultCache(tmp_path / "cache", max_bytes=budget).prune()
    alive =[c.get(k, {**p, "out_path": str(tmp_path / f"r{i}.wav")}, SPEC) is not None
             for i, (k, p) in enumerate(keys)]
    assert alive == [False, True, True, True]
