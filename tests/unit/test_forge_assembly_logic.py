"""forge-assembly pure logic: caption building and QC parsing/judging (no ffmpeg needed)."""

from __future__ import annotations

import pytest

from forge_servers.assembly import captions, qc

pytestmark = pytest.mark.unit

# ── captions ────────────────────────────────────────────


def test_srt_format_numbering_and_timecodes():
    srt = captions.build_srt([
        {"start": 0.4, "end": 2.5, "text": "Hello there!"},
        {"start": 3.0, "end": 3661.123, "text": "Second line."}])
    assert srt.startswith("1\n00:00:00,400 --> 00:00:02,500\nHello there!\n\n2\n00:00:03,000 --> 01:01:01,123\n")
    assert srt.endswith("Second line.\n")


def test_vtt_has_header_and_dot_milliseconds():
    vtt = captions.build_vtt([{"start": 1, "end": 2, "text": "Hi"}])
    assert vtt.startswith("WEBVTT\n\n") and "00:00:01.000 --> 00:00:02.000" in vtt


def test_speaker_prefix_and_text_cleaning():
    srt = captions.build_srt([{"start": 0, "end": 2, "text": "Bad --> arrow\x00 and\x07 bells", "speaker": "Pip"}])
    assert "-->" not in srt.split("\n", 2)[2] and "\x00" not in srt and "\x07" not in srt
    assert "Pip: Bad" in srt


def test_every_cue_has_at_most_two_rows_of_at_most_42_chars():
    # 80 characters, yet no two-row layout exists (greedy wrapping needs three rows), so it becomes two cues.
    text = "This is a rather long sentence that certainly cannot fit on a single caption row"
    blocks = captions.build_srt([{"start": 0, "end": 4, "text": text}]).strip().split("\n\n")
    all_rows = []
    for block in blocks:
        rows = block.split("\n")[2:]  # after the index and the timecode line
        assert 1 <= len(rows) <= 2 and all(len(r) <= 42 for r in rows)
        all_rows += rows
    assert len(blocks) == 2
    assert " ".join(all_rows) == text  # nothing lost, nothing reordered


def test_very_long_text_is_split_into_several_cues_covering_the_same_time_span():
    text = " ".join(["word"] * 60)
    cues = captions.split_cues([{"start": 10.0, "end": 16.0, "text": text}])
    assert len(cues) > 1
    assert cues[0]["start"] == 10.0 and cues[-1]["end"] == pytest.approx(16.0)
    assert all(a["end"] <= b["start"] + 1e-9 for a, b in zip(cues, cues[1:], strict=False))


def test_overlapping_lines_are_clamped_and_invalid_ones_rejected():
    cues = captions.split_cues([{"start": 0, "end": 3, "text": "one"}, {"start": 2, "end": 4, "text": "two"}])
    assert cues[0]["end"] <= cues[1]["start"]
    with pytest.raises(ValueError):
        captions.split_cues([{"start": 5, "end": 4, "text": "backwards"}])
    with pytest.raises(ValueError):
        captions.split_cues([{"start": -1, "end": 1, "text": "negative"}])
    assert captions.split_cues([{"start": 0, "end": 1, "text": "   "}]) == []  # blank lines vanish


# ── QC parsing (fixtures are real ffmpeg 7.1 output) ────

ANALYSIS = """\
[freezedetect @ 00000269a7408840] lavfi.freezedetect.freeze_start: 0
[silencedetect @ 00000269a6517b40] silence_start: 2
[freezedetect @ 00000269a7408840] lavfi.freezedetect.freeze_duration: 2.133333
[freezedetect @ 00000269a7408840] lavfi.freezedetect.freeze_end: 2.133333
[silencedetect @ 00000269a6517b40] silence_end: 4.000023 | silence_duration: 2.000023
[blackdetect @ 00000269a71323c0] black_start:2.133333 black_end:4.133333 black_duration:2
[Parsed_ebur128_1 @ 00000269a6a7d680] Summary:
  Integrated loudness:
    I:         -21.9 LUFS
    Threshold: -32.0 LUFS
  Loudness range:
    LRA:         2.9 LU
  True peak:
    Peak:      -17.7 dBFS
frame=   92 fps=0.0 q=-0.0 Lsize=N/A time=00:00:06.01 bitrate=N/A speed= 172x
"""

INFO = """\
Input #0, mov,mp4,m4a,mkv,3gp,3g2,mj2, from 'mixed.mp4':
  Duration: 00:00:06.13, start: 0.000000, bitrate: 66 kb/s
  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(progressive), 320x180 [SAR 1:1 DAR 16:9], 12 kb/s, 15 fps, 15 tbr, 15360 tbn (default)
  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 44100 Hz, mono, fltp, 48 kb/s (default)
"""


def test_parse_media_info():
    info = qc.parse_media_info(INFO)
    assert info.container_duration == pytest.approx(6.13)
    assert (info.video.width, info.video.height, info.video.fps, info.video.codec) == (320, 180, 15.0, "h264")
    assert (info.audio.codec, info.audio.sample_rate, info.audio.channels) == ("aac", 44100, 1)
    assert qc.parse_media_info("Duration: N/A\n").video is None


def test_parse_detectors():
    assert qc.parse_black(ANALYSIS) == [(2.133333, 4.133333)]
    assert qc.parse_silence(ANALYSIS, total=6.0) == [(2.0, 4.000023)]
    assert qc.parse_loudness(ANALYSIS) == {"integrated_lufs": -21.9, "lra": 2.9, "true_peak_dbtp": -17.7}
    assert qc.parse_freeze(ANALYSIS, total=6.0)[0] == (0.0, 2.133333)


def test_silence_that_runs_to_the_end_of_the_file_has_no_end_marker():
    tail = "[silencedetect @ 0x1] silence_start: 4.5\n"
    assert qc.parse_silence(tail, total=6.0) == [(4.5, 6.0)]


def test_digital_silence_loudness_is_reported_as_none():
    text = "  Integrated loudness:\n    I:         -inf LUFS\n  True peak:\n    Peak:      -inf dBFS\n"
    assert qc.parse_loudness(text) == {"integrated_lufs": None, "lra": None, "true_peak_dbtp": None}


def info(**kw):
    base = INFO
    return qc.parse_media_info(base)


def judge(**kw):
    args = dict(info=info(), video_seconds=6.0, audio_seconds=6.0, black=[], silence=[], freeze=[],
                loudness={"integrated_lufs": -14.0, "lra": 5.0, "true_peak_dbtp": -2.0},
                expected_duration=None, expect_audio=True, target_lufs=-14.0, decodable=True)
    args.update(kw)
    return qc.evaluate(**args)


def statuses(report):
    return {c["name"]: c["status"] for c in report["checks"]}


def test_clean_file_passes_every_check():
    rep = judge()
    assert rep["status"] == "pass" and set(statuses(rep).values()) == {"pass"}


def test_entirely_silent_audio_fails():
    rep = judge(silence=[(0.0, 6.0)], loudness={"integrated_lufs": None, "lra": None, "true_peak_dbtp": None})
    assert rep["status"] == "fail" and statuses(rep)["audio_silence"] == "fail"
    assert "silent" in next(c for c in rep["checks"] if c["name"] == "audio_silence")["detail"].lower()


def test_silence_is_irrelevant_when_no_audio_is_expected():
    assert statuses(judge(silence=[(0.0, 6.0)], expect_audio=False))["audio_silence"] == "pass"


def test_partially_silent_audio_warns_and_mostly_silent_warns_harder():
    assert statuses(judge(silence=[(2.0, 4.0)]))["audio_silence"] == "pass"     # a pause is not a defect
    assert statuses(judge(silence=[(0.0, 4.5)]))["audio_silence"] == "warn"     # 75 % silent


def test_missing_audio_stream_fails_only_when_expected():
    no_audio = qc.parse_media_info(INFO.replace("Audio:", "Data:"))
    assert statuses(judge(info=no_audio, audio_seconds=None))["audio_stream"] == "fail"
    assert statuses(judge(info=no_audio, audio_seconds=None, expect_audio=False))["audio_stream"] == "pass"


def test_black_frames_in_the_middle_warn_but_fades_at_the_edges_do_not():
    assert statuses(judge(black=[(0.0, 0.8), (5.2, 6.0)]))["black_frames"] == "pass"
    assert statuses(judge(black=[(2.0, 3.0)]))["black_frames"] == "warn"
    assert statuses(judge(black=[(0.0, 6.0)]))["black_frames"] == "fail"


def test_duration_mismatch_and_av_drift():
    assert statuses(judge(expected_duration=6.0))["duration"] == "pass"
    assert statuses(judge(expected_duration=9.0))["duration"] == "fail"
    assert statuses(judge(video_seconds=6.0, audio_seconds=6.1))["av_sync"] == "pass"
    assert statuses(judge(video_seconds=6.0, audio_seconds=7.0))["av_sync"] == "fail"


def test_loudness_and_clipping_thresholds():
    assert statuses(judge(loudness={"integrated_lufs": -25.0, "lra": 3, "true_peak_dbtp": -2.0}))["loudness"] == "warn"
    assert statuses(judge(loudness={"integrated_lufs": -14.0, "lra": 3, "true_peak_dbtp": -0.5}))["true_peak"] == "warn"
    assert statuses(judge(loudness={"integrated_lufs": -14.0, "lra": 3, "true_peak_dbtp": 0.3}))["true_peak"] == "fail"


def test_undecodable_file_fails_immediately():
    rep = judge(decodable=False)
    assert rep["status"] == "fail" and statuses(rep)["decodable"] == "fail"
