"""Sound on the frame (services/audio/shorts_audio.py): takes, landings and handled props make their sound exactly when the
picture does it, timed by the acting layer's own numbers."""

from __future__ import annotations

import pytest

from forge_blender_runtime import acting
from services.audio.shorts_audio import acting_cues, prop_cues

pytestmark = pytest.mark.unit


def test_a_takes_whistle_rises_through_the_wind_up_and_the_accent_lands_on_the_beat():
    cues = acting_cues([{"t": 2.0, "pose": "shock"}], start=10.0, surface="wood", gentle=False)
    whistle = next(c for c in cues if c["tag"] == "slide_up")
    stab = next(c for c in cues if c["tag"] == "sting_take")  # the orchestra hits on the accent itself
    assert whistle["start"] == pytest.approx(12.0 - acting.SPEEDS["take"][0])
    assert stab["start"] == pytest.approx(12.0 + acting.SPEEDS["take"][1])
    calm = acting_cues([{"t": 2.0, "pose": "shock", "speed": "slow"}], start=10.0, surface="wood", gentle=False)
    assert not [c for c in calm if c["tag"] == "slide_up"]  # a calm surprise is not a take


def test_a_hop_lands_with_a_footfall_exactly_when_the_feet_come_down():
    hop = 0.3
    cues = acting_cues([{"t": 1.0, "hop": hop}], start=0.0, surface="grass", gentle=True)
    land = next(c for c in cues if c["tag"] == "step_grass")["start"]
    beats = [{"t": 1.0, "hop": hop}]
    assert acting.hop_state(land - 0.03, beats)[0] > 0.0  # still in the air just before
    assert acting.hop_state(land + 0.001, beats)[0] == pytest.approx(0.0, abs=1e-9)  # down on the cue


def test_a_topple_falls_with_a_whistle_and_lands_with_a_bonk_and_a_dash_zips_off():
    cues = acting_cues([{"t": 1.0, "tip": 86}, {"t": 3.0, "to": [1.0, 0.0]}, {"t": 5.0, "to": [0.0, 0.0], "gait": "walk",
                                                                             "dur": 1.2}], 0.0, "wood", gentle=False)
    tags = [(c["tag"], round(c["start"], 3)) for c in cues]
    down = round(1.0 + acting.TIP_DUR, 3)
    assert ("slide_down", 1.0) in tags and ("bonk", down) in tags
    assert ("sting_fall", 1.0) in tags and ("sting_land", down) in tags  # the orchestra falls and lands with it
    assert ("zip", 3.0) in tags and ("zip", 5.0) not in tags  # a stroll does not zip
    assert ("sting_dash", 3.0) in tags and ("sting_dash", 5.0) not in tags


def test_gentle_films_keep_effects_under_the_voices():
    loud = acting_cues([{"t": 1.0, "pose": "shock"}], 0.0, "wood", gentle=False)
    soft = acting_cues([{"t": 1.0, "pose": "shock"}], 0.0, "wood", gentle=True)
    assert all(quiet["gain"] < full["gain"] for quiet, full in zip(soft, loud, strict=True))


def test_a_prop_ticks_when_a_hand_takes_it_and_thumps_where_it_lands():
    gag = {"kind": "prop", "name": "block_red", "shape": "box", "size": 0.13, "keys": [
        {"t": 0.0, "pos": [-0.88, -0.36, 0.065]},
        {"t": 1.35, "pos": [-0.88, -0.36, 0.065]},
        {"t": 1.55, "on": "mimi", "hand": "L", "pos": [0, 0, 0]},
        {"t": 3.8, "on": "mimi", "hand": "L", "pos": [0, 0, 0]},
        {"t": 4.15, "free": True, "pos": [0.0, -0.05, 0.1]},
    ]}
    cues = prop_cues(gag, start=5.0, gentle=False)
    assert [(c["tag"], c["start"]) for c in cues] == [("tick", pytest.approx(6.55)), ("thump", pytest.approx(9.15))]
    assert prop_cues({**gag, "silent": True}, 5.0, False) == []


def test_every_orchestra_sting_a_cue_can_ask_for_has_a_plain_effect_to_fall_back_to():
    from services.audio import orchestra
    from services.audio.shorts_audio import SFX_TAGS, SYNTH_TAGS

    cues = acting_cues([{"t": 1.0, "pose": "shock"}, {"t": 2.0, "squash": 0.8}, {"t": 3.0, "tip": 86},
                        {"t": 5.0, "to": [1.0, 0.0]}], 0.0, "wood", gentle=False)
    stings = {c["tag"] for c in cues if c["tag"].startswith("sting_")}
    assert stings == {"sting_take", "sting_land", "sting_fall", "sting_dash"}
    for tag in stings:
        plain = orchestra.FALLBACK[tag]
        assert plain in SFX_TAGS or plain in SYNTH_TAGS, plain


def test_a_take_that_also_squashes_is_one_hit_not_two():
    cues = acting_cues([{"t": 3.85, "pose": "shock", "squash": 0.82}], 0.0, "wood", gentle=True)
    tags = [c["tag"] for c in cues]
    assert tags.count("sting_take") == 1
    assert "sting_land" not in tags and "bonk" not in tags  # the take's own stab, 60 ms later, is the hit


def test_the_orchestras_licence_is_found_in_the_asset_register_for_the_films_licences_file():
    from services.audio import orchestra
    from services.orchestrator.graph import _asset_license

    lic = _asset_license(orchestra.ASSET_ID)
    assert lic is not None and lic["spdx"] == "CC0-1.0" and "VSCO" in lic["engine"]
