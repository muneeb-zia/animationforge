"""forge-audio pure logic: voice resolution, loudness parsing/targets, viseme normalisation."""

from __future__ import annotations

import pytest

from forge_servers.audio import loudness, rhubarb, voices
from forge_servers.common.errors import ForgeToolError

pytestmark = pytest.mark.unit

AVAILABLE = {"am_michael", "am_adam", "am_eric", "am_liam", "bm_george", "af_heart", "af_bella", "af_nicole",
             "af_sarah", "bf_emma", "af_alloy", "am_echo", "af_river", "am_puck", "ff_siwis"}


# ── voices ──────────────────────────────────────────────


def test_voice_classes_map_to_real_voices_with_the_right_language():
    male = voices.resolve("male", AVAILABLE)
    female = voices.resolve("female", AVAILABLE)
    assert male.voice_id.startswith(("am_", "bm_")) and female.voice_id.startswith(("af_", "bf_"))
    assert male.lang in ("en-us", "en-gb")
    assert voices.resolve("neutral", AVAILABLE).voice_id in AVAILABLE


def test_slot_gives_each_character_of_a_class_a_distinct_voice_up_to_the_pool_size():
    picks = [voices.resolve("male", AVAILABLE, slot=i).voice_id for i in range(5)]
    assert len(set(picks)) == 5
    assert voices.resolve("male", AVAILABLE, slot=5).voice_id == picks[0]  # wraps around


def test_speaker_hash_is_stable_across_calls_and_processes():
    a = voices.resolve("female", AVAILABLE, speaker="amara").voice_id
    assert a == voices.resolve("female", AVAILABLE, speaker="amara").voice_id
    assert voices.stable_index("amara", 5) == voices.stable_index("amara", 5)  # sha256-based, not hash()


def test_explicit_voice_ids_are_accepted_with_or_without_prefix():
    assert voices.resolve("kokoro:af_heart", AVAILABLE).voice_id == "af_heart"
    assert voices.resolve("bf_emma", AVAILABLE).lang == "en-gb"
    assert voices.resolve("ff_siwis", AVAILABLE).lang == "fr-fr"


def test_unknown_voice_is_invalid_input_and_lists_alternatives():
    with pytest.raises(ForgeToolError) as e:
        voices.resolve("kokoro:nobody", AVAILABLE)
    assert "INVALID_INPUT" in str(e.value) and "nobody" in str(e.value)


def test_pools_only_use_voices_that_exist_in_the_installed_pack():
    narrow = {"am_adam", "af_bella"}
    assert voices.resolve("male", narrow).voice_id == "am_adam"
    assert voices.resolve("neutral", narrow).voice_id in narrow  # degrades to whatever exists


def test_rate_to_speed_is_clamped():
    assert voices.speed_from_rate(0) == 1.0
    assert voices.speed_from_rate(4) == pytest.approx(1.2)
    assert voices.speed_from_rate(-100) == 0.7 and voices.speed_from_rate(100) == 1.3


# ── loudness ────────────────────────────────────────────

LOUDNORM_STDERR = """\
[Parsed_loudnorm_0 @ 000001c5b7d0f240]
{
\t"input_i" : "-23.52",
\t"input_tp" : "-6.41",
\t"input_lra" : "3.20",
\t"input_thresh" : "-33.77",
\t"output_i" : "-14.40",
\t"output_tp" : "-1.50",
\t"output_lra" : "2.10",
\t"output_thresh" : "-24.65",
\t"normalization_type" : "dynamic",
\t"target_offset" : "0.40"
}
size=N/A time=00:00:06.00 bitrate=N/A speed=500x
"""


def test_parse_loudnorm_json_block():
    m = loudness.parse_loudnorm(LOUDNORM_STDERR)
    assert m["input_i"] == -23.52 and m["input_tp"] == -6.41 and m["target_offset"] == 0.40


def test_parse_loudnorm_returns_none_for_digital_silence():
    silent = LOUDNORM_STDERR.replace('"-23.52"', '"-inf"')
    assert loudness.parse_loudnorm(silent) is None
    assert loudness.parse_loudnorm("no json here") is None


def test_targets():
    assert loudness.resolve_target("web") == -14.0
    assert loudness.resolve_target("broadcast") == -23.0
    assert loudness.resolve_target(-16) == -16.0
    for bad in ("loud", -80, 5, True):
        with pytest.raises(ForgeToolError):
            loudness.resolve_target(bad)


def test_second_pass_filter_uses_measured_values_and_linear_mode():
    f = loudness.second_pass_filter(-14.0, {"input_i": -23.5, "input_tp": -6.4, "input_lra": 3.2,
                                            "input_thresh": -33.8, "target_offset": 0.4})
    assert "I=-14.0" in f and "TP=-1.5" in f and "measured_I=-23.5" in f and "linear=true" in f


# ── visemes ─────────────────────────────────────────────

RHUBARB = {"metadata": {"soundFile": "x.wav", "duration": 2.0},
           "mouthCues": [{"start": 0.0, "end": 0.5, "value": "X"}, {"start": 0.5, "end": 1.2, "value": "B"},
                         {"start": 1.2, "end": 2.0, "value": "A"}]}


def test_viseme_document_is_normalised_and_versioned():
    doc = rhubarb.to_viseme_document(RHUBARB, engine="rhubarb-1.14.0")
    assert doc["schema"] == "animationforge.visemes/1" and doc["engine"] == "rhubarb-1.14.0"
    assert doc["duration"] == 2.0 and doc["cues"][1] == {"start": 0.5, "end": 1.2, "shape": "B"}


def test_viseme_cues_must_be_contiguous_valid_shapes():
    bad_shape = {"metadata": {"duration": 1}, "mouthCues": [{"start": 0, "end": 1, "value": "Z"}]}
    with pytest.raises(ValueError):
        rhubarb.to_viseme_document(bad_shape, engine="r")
    with pytest.raises(ValueError):
        rhubarb.to_viseme_document({"metadata": {"duration": 1}, "mouthCues": []}, engine="r")


def test_progress_line_parser():
    assert rhubarb.parse_progress('{ "type": "progress", "value": 0.87, "log": {"level": "Trace"} }') == 0.87
    assert rhubarb.parse_progress("garbage") is None
    assert rhubarb.parse_progress('{ "type": "success" }') is None


def test_an_accent_picks_from_that_accents_voices():
    full = AVAILABLE | {"bm_lewis", "bm_daniel", "bm_fable", "bf_isabella", "bf_alice", "bf_lily"}
    picks = {voices.resolve("male:british", full, slot=i).voice_id for i in range(4)}
    assert picks == {"bm_george", "bm_lewis", "bm_daniel", "bm_fable"}
    assert voices.resolve("female:british", full).lang == "en-gb"
    assert voices.resolve("female:american", full).voice_id == voices.resolve("female", full).voice_id
    assert voices.resolve("male:british", {"am_adam", "bf_emma"}).voice_id == "bf_emma"  # accent over gender
    with pytest.raises(ForgeToolError, match="accent"):
        voices.resolve("male:martian", full)
