"""Plain language -> a vehicle shot spec (services.vehicle.brief) and the server-side VehicleSpec that validates it."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from forge_servers.blender.schemas import VehicleSpec
from services.vehicle.brief import MAX_SECONDS, MIN_SECONDS, looks_like_vehicle_brief, parse

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("text", [
    "a Toyota AE86 drifting through a mountain road",
    "Initial D style 7 second shot of a white hatchback drifting",
    "A red sports car races down a coastal road at sunset",
    "black SUV cruising on a highway at night, aerial view",
    "an old car on a road",
    "a Nissan Skyline",
])
def test_vehicle_briefs_are_recognised(text):
    assert looks_like_vehicle_brief(text)


@pytest.mark.parametrize("text", [
    "a shy robot chef rushes to finish an order, burns the soup, gets startled by the boss",
    "a barista robot and a customer, a car arrives outside",
    "two friends talk in a park",
    "a teacher explains fractions to her students",
    "a dog chases a cat across the garden",
    "",
])
def test_stories_are_not_taken_for_vehicle_shots(text):
    assert not looks_like_vehicle_brief(text)


def test_the_users_own_example_becomes_a_generic_80s_hatchback_drifting_with_a_trademark_note():
    b = parse("a Toyota AE86 drifting through a mountain road", duration_s=7)
    assert (b.body, b.mode, b.duration_s) == ("hatchback", "drift", 7.0)
    assert b.color == "#F2F2F0" and b.stripe == "#16161A"           # white with a dark belt stripe: a recognisable look
    assert len(b.notes) == 1 and "generic design" in b.notes[0] and "toyota" in b.notes[0] and "ae86" in b.notes[0]
    assert "logo" in b.notes[0]


@pytest.mark.parametrize(("text", "field", "expected"), [
    ("a red coupe drifting", "color", "#C62828"),
    ("a blue hatchback", "color", "#1E5BC6"),
    ("a car at night", "time_of_day", "night"),
    ("a car at sunset", "time_of_day", "evening"),
    ("a car at dawn", "time_of_day", "morning"),
    ("a car in the afternoon", "time_of_day", "day"),
    ("a car races down a road", "mode", "race"),
    ("a car cruising slowly", "mode", "cruise"),
    ("a car drifting then racing", "mode", "drift"),          # drifting wins: it is the more specific wish
    ("a car, aerial view", "camera", "aerial"),
    ("a car, roadside fly-by", "camera", "roadside"),
    ("a car, anime look", "style", "toon"),
    ("a car, clay look", "style", "clay"),
    ("a car through a hairpin", "hairpin", True),
    ("a car through three corners", "corners", 3),
    ("a supercar", "body", "coupe"),
    ("a pickup truck", "body", "suv"),
    ("a taxi", "body", "sedan"),
])
def test_keywords_choose_the_matching_option(text, field, expected):
    assert getattr(parse(text), field) == expected


def test_the_same_words_always_give_the_same_shot_and_different_words_a_different_one():
    a, b, c = parse("a red coupe drifting"), parse("a red coupe drifting"), parse("a blue coupe drifting")
    assert a.spec() == b.spec() and a.seed == b.seed
    assert a.seed != c.seed


@pytest.mark.parametrize(("asked", "got"), [(1, MIN_SECONDS), (2.5, MIN_SECONDS), (200, MAX_SECONDS), (600, MAX_SECONDS)])
def test_a_length_outside_the_supported_range_is_changed_and_the_user_is_told(asked, got):
    b = parse("a car drifting", duration_s=asked)
    assert b.duration_s == got and any("was changed" in n for n in b.notes)


def test_a_length_written_in_the_brief_wins_and_longer_shots_get_more_corners():
    assert parse("a car drifting for 12 seconds", duration_s=6).duration_s == 12.0
    assert [parse("a car drifting", duration_s=d).corners for d in (5, 10, 16)] == [2, 3, 4]


def test_explicit_options_override_the_words_but_never_the_notes_or_title():
    b = parse("a red coupe", overrides={"color": "#112233", "camera": "chase", "notes": ["x"], "title": "x", "seed": None})
    assert b.color == "#112233" and b.camera == "chase" and b.notes == [] and b.title != "x"


def test_every_parsed_brief_is_a_valid_vehicle_spec():
    for text in ["a red coupe drifting", "an old taxi cruising at night", "a white AE86 in the rain, aerial, anime",
                 "x", "a truck on a hairpin for 20 seconds"]:
        spec = parse(text).spec()
        VehicleSpec.model_validate(spec)
        assert "title" not in spec and "notes" not in spec


@pytest.mark.parametrize("bad", [
    {"duration_s": 1}, {"duration_s": 121}, {"color": "red"}, {"body": "tank"}, {"corners": 9}, {"speed": 400},
    {"camera": "satellite"}, {"time_of_day": "noon"}, {"unknown": 1}, {"seed": -1}, {"drift_angle_deg": 90},
])
def test_the_server_rejects_what_it_cannot_render(bad):
    with pytest.raises(ValidationError):
        VehicleSpec.model_validate(bad)


def test_the_default_spec_is_a_drift_on_a_mountain_road():
    s = VehicleSpec().runtime()
    assert s["mode"] == "drift" and s["camera"] == "cinematic" and "stripe" not in s


def test_found_records_only_what_the_words_chose_so_a_revision_note_changes_only_that():
    b = parse("make it night, and a red car")
    assert b.found == {"time_of_day", "color"}
    assert parse("a car").found == set()
    assert {"body", "mode", "camera", "duration_s"} <= parse("a coupe drifting, aerial view, 8 seconds").found
    assert "found" not in parse("a coupe").spec()


@pytest.mark.parametrize(("text", "slowmo", "chosen"), [
    ("a car drifting in slow motion", True, True), ("a car drifting, no slow motion", False, True),
    ("a car drifting with a speed ramp", True, True), ("a car drifting in real time", False, True),
    ("a car drifting", True, False),    # the default: a drift gets the ramp
])
def test_slow_motion_is_on_by_default_and_the_words_can_switch_it(text, slowmo, chosen):
    b = parse(text)
    assert b.slowmo is slowmo and ("slowmo" in b.found) is chosen
    assert VehicleSpec.model_validate(b.spec()).slowmo is slowmo


@pytest.mark.parametrize(("text", "location"), [
    ("a red coupe drifting through neon city streets at night", "city"),
    ("a jeep racing across the desert canyon at sunset", "desert"),
    ("a white hatchback sliding down a snowy alpine pass", "snow"),
    ("a blue sports car cruising the coast road above the ocean", "coast"),
    ("a Toyota AE86 drifting through a mountain road at dusk", "mountain"),
])
def test_the_brief_chooses_where_the_shot_happens(text, location):
    b = parse(text)
    assert b.location == location
    assert ("location" in b.spec()) == (location != "mountain")  # the original pass keeps old cache keys


def test_a_location_alone_makes_a_vehicle_brief():
    assert looks_like_vehicle_brief("a supercar in the desert")
    assert not looks_like_vehicle_brief("a girl walks her dog on the beach")
