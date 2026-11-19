"""Story business and body plans: who does what with which object (services.story.business), who holds what
across the film (run_inventory), how old/heavy/female a character is (services.story.people), and where an object is
on every frame (forge_blender_runtime.business)."""

from __future__ import annotations

import math

import pytest

from forge_blender_runtime import business, motion
from forge_blender_runtime.rig import SCALE, body_scale
from services.render.characters import make_identity
from services.story.business import aliases, business_from_beat, run_inventory
from services.story.people import body_plan
from services.story.schemas import coerce_storyboard

pytestmark = pytest.mark.unit

CHARS = {"sami": ("Sami", "hero", "An 8-year-old boy"), "nadia": ("Nadia", "Sami's mom", "early thirties"),
         "walter": ("Mr. Walter", "homeless man", "about seventy, grey beard"), "chef": ("Bolt", "chef", "nervous")}
NAMES = {c: aliases(c, *v) for c, v in CHARS.items()}
PROPS = ["wooden bench", "hat", "soup bowl"]


@pytest.mark.parametrize("beat, expected", [
    ("Mom smiles, takes coins from her bag and puts them in Sami's hand",
     {"nadia": {"do": "give", "object": "coins", "to": "sami"}}),
    ("Sami walks over shyly and places the coins in Mr. Walter's hat.",  # the coins, not the hat; "Mr." ends nothing
     {"sami": {"do": "give", "object": "coins", "to": "walter"}}),
    ("The chef carries the bowl of soup, trips and drops it; soup spills everywhere",
     {"chef": {"do": "drop", "object": "soup bowl"}}),
    ("The homeless man smiles and thanks Sami", {}),
])
def test_the_beat_says_who_does_what_with_which_object(beat, expected):
    assert business_from_beat(beat, list(CHARS), NAMES, PROPS) == expected


def test_the_inventory_carries_objects_between_shots_and_repairs_contradictions():
    shots = [{"cast": ["nadia", "sami"], "business": {"sami": {"do": "grab", "object": "coins"}}},
             {"cast": ["sami", "walter"], "business": {"sami": {"do": "give", "object": "coins", "to": "walter"}}},
             {"cast": ["sami", "walter"], "business": {}}]
    run_inventory(shots)
    assert shots[0]["holding"] == {}
    assert shots[1]["holding"] == {"coins": "sami"}       # he picked them up in the shot before
    assert shots[2]["holding"] == {"coins": "walter"}     # and gave them away
    taking = [{"cast": ["a", "b"], "business": {"a": {"do": "hold", "object": "cup"}}},
              {"cast": ["a", "b"], "business": {"b": {"do": "grab", "object": "cup"}}}]
    run_inventory(taking)
    assert taking[1]["business"] == {"a": {"do": "give", "object": "cup", "to": "b"}}  # taking it = being handed it


@pytest.mark.parametrize("char, age, build, gender", [
    ({"name": "Sami", "description": "An 8-year-old boy", "voice": "male"}, "child", "average", "male"),
    ({"name": "Nadia", "role": "Sami's mom", "description": "mother of an 8-year-old boy", "voice": "female"},
     "adult", "average", "female"),
    ({"name": "Mr. Walter", "role": "homeless man", "description": "about seventy"}, "elder", "average", "male"),
    ({"name": "Grandma Rose", "description": "a chubby grandmother"}, "elder", "heavy", "female"),
    ({"name": "Bolt", "role": "chef", "description": "a thin chef with a big heart"}, "adult", "slim", "neutral"),
    ({"name": "X", "age": "teen", "build": "heavy"}, "teen", "heavy", "neutral"),
])
def test_the_body_plan_comes_from_the_characters_own_words(char, age, build, gender):
    plan = body_plan(char)
    assert (plan["age"], plan["build"], plan["gender"]) == (age, build, gender)


def test_a_grandmother_and_her_grandson_do_not_share_a_body():
    gran = make_identity({"id": "rose", "name": "Grandma Rose", "description": "a kind grandmother", "voice": "female"})
    boy = make_identity({"id": "leo", "name": "Leo", "description": "her 7-year-old grandson", "voice": "male"})
    assert body_scale(boy.to_dict()) < 0.75 * body_scale(gran.to_dict())
    assert gran.hair != boy.hair and "glasses" in gran.accessories and gran.age == "elder"
    assert body_scale({"kind": "robot", "age": "child"}) == SCALE  # body plans are for humans


def test_a_storyboard_fills_business_from_the_beats_and_lists_the_objects_as_props():
    sb = coerce_storyboard({
        "characters": [{"id": "nadia", "name": "Nadia", "role": "mom", "voice": "female"},
                       {"id": "sami", "name": "Sami", "description": "a boy", "voice": "male"}],
        "scenes": [{"id": "street", "name": "Street", "environment": "street", "props": ["bench"]}],
        "shots": [{"scene_id": "street", "beat": "Nadia gives the coins to Sami",
                   "characters": [{"character_id": "nadia", "position": "right", "action": "talk"},
                                  {"character_id": "sami", "position": "left", "action": "idle"}]}]},
        duration=4)
    p = {pl.character_id: pl for pl in sb.shots[0].characters}
    assert (p["nadia"].business, p["nadia"].object, p["nadia"].to) == ("give", "coins", "sami")
    assert sb.shots[0].holding == {"coins": "nadia"} and "coins" in sb.scenes[0].props


def test_model_fields_that_contradict_the_story_are_repaired():
    """Seen in a real qwen3:4b storyboard: the boy "holds" his own hoodie, a give to someone absent ("asks for money
    to give to Mr. Walter"), the receiver also "grabs", and the seated old man stands up to "pick up"."""
    sb = coerce_storyboard({
        "characters": [{"id": "sami", "name": "Sami", "description": "a boy", "accessories": ["yellow hoodie"]},
                       {"id": "nadia", "name": "Nadia", "role": "mom", "voice": "female"},
                       {"id": "walter", "name": "Mr. Walter", "role": "homeless man"}],
        "scenes": [{"id": "st", "name": "Street", "environment": "street", "props": ["coins", "yellow hoodie"]}],
        "shots": [
            {"scene_id": "st", "beat": "Sami and Nadia walk along",
             "characters": [{"character_id": "sami", "action": "walk_in", "business": "hold", "object": "yellow hoodie"},
                            {"character_id": "nadia", "action": "walk_in"}]},
            {"scene_id": "st", "beat": "Mr. Walter sits quietly", "characters": [{"character_id": "walter", "action": "sit"}]},
            {"scene_id": "st", "beat": "Sami asks for money to give to Mr. Walter",
             "characters": [{"character_id": "sami", "action": "talk"}]},
            {"scene_id": "st", "beat": "Nadia gives the coins to Sami",
             "characters": [{"character_id": "nadia", "action": "talk", "business": "give", "object": "coins", "to": "sami"},
                            {"character_id": "sami", "action": "idle", "business": "grab", "object": "coins"}]},
            {"scene_id": "st", "beat": "Sami walks over to Mr. Walter and gives the coins",
             "characters": [{"character_id": "sami", "action": "walk_in", "business": "hold", "object": "coins"},
                            {"character_id": "walter", "action": "pick_up", "business": "grab", "object": "coins"}]}]},
        duration=15)
    biz = [{p.character_id: (p.business, p.object, p.to) for p in sh.characters if p.business} for sh in sb.shots]
    assert biz == [{}, {}, {}, {"nadia": ("give", "coins", "sami")}, {"sami": ("give", "coins", "walter")}]
    walter = next(p for p in sb.shots[4].characters if p.character_id == "walter")
    assert walter.action == "sit"  # he was sitting when we met him and only receives: he stays seated
    assert sb.shots[4].holding == {"coins": "sami"}


def test_two_giving_one_object_to_each_other_keep_the_give_the_beat_describes():
    """qwen3:4b wrote both "Sami gives the coins to Nadia" and "Nadia gives them to Sami" for "Sami asks for money
    and mom gives him coins"; Nadia's role was just "supporting", her relation only in the client's brief."""
    sb = coerce_storyboard({
        "characters": [{"id": "hero", "name": "Sami", "role": "protagonist", "description": "8-year-old boy"},
                       {"id": "customer", "name": "Nadia", "role": "supporting", "description": "early thirties"}],
        "scenes": [{"id": "st", "name": "Street", "environment": "street", "props": ["coins"]}],
        "shots": [{"scene_id": "st", "beat": "Sami asks for money and mom gives him coins",
                   "characters": [
                       {"character_id": "hero", "action": "pick_up", "business": "give", "object": "coins", "to": "customer"},
                       {"character_id": "customer", "action": "pick_up", "business": "give", "object": "coins", "to": "hero"}]}]},
        duration=5, brief_text="1. Sami (hero): an 8-year-old boy. 2. Nadia: Sami's mom, early thirties.")
    biz = {p.character_id: (p.business, p.object, p.to) for p in sb.shots[0].characters if p.business}
    assert biz == {"customer": ("give", "coins", "hero")}
    assert sb.shots[0].holding == {"coins": "customer"}


# ── an object's track ──────────────────────────────────


def _poses(actor: motion.Actor, frames: int, fps: float = 24.0):
    return [motion.pose_at(actor, i / fps) for i in range(frames)]


def test_a_held_object_stays_in_the_palm_and_a_dropped_one_falls_to_the_floor_and_stays():
    fps, frames = 24.0, 96
    chef = motion.Actor(id="chef", action="idle", duration=4.0, holds=[(-1.0, 1.5, "R", False)])
    poses = {"chef": _poses(chef, frames)}
    obj = {"name": "bowl", "holder": "chef", "hand": "R", "half_h": 0.06,
           "events": [{"t": 1.5, "do": "drop", "by": "chef", "hand": "R", "spill": True}]}
    track = business.object_frames(obj, poses, {"chef": SCALE}, fps=fps, frames=frames)
    grip = business.grip_world(poses["chef"][12], "R", SCALE, 0.06)
    assert math.dist(track[12][0], grip) < 1e-6                     # in the fist, against the palm
    palm = business.palm_world(poses["chef"][12], "R", SCALE)
    assert math.dist(track[12][0], palm) < 0.16                     # and inside the hand's reach, not hanging below it
    land = business.landing(obj, track, fps)
    assert land is not None and 1.5 < land[0] < 2.2                 # falls under gravity: ~0.4 s from chest height
    assert all(p[2] >= 0.06 - 1e-6 for p, _ in track)                # never below the floor
    assert track[-1][0][2] == pytest.approx(0.06, abs=1e-3)          # lies still on the floor
    assert abs(track[-1][1][0]) == pytest.approx(math.pi)            # a spilled bowl lands upside down


def test_an_object_waiting_to_be_picked_up_is_never_under_the_floor_or_floating():
    assert business.rest_point({"rest": [0.1, 0.2, -0.08]}, 0.05) == (0.1, 0.2, 0.05)  # palm reached under: floor
    assert business.stand_height({"rest": [0.1, 0.2, -0.08]}, 0.05) == 0.0
    assert business.stand_height({"rest": [0.0, 0.0, 0.6]}, 0.05) == pytest.approx(0.55)  # a table under it


def test_liquids_and_two_handed_objects_are_recognised_by_name():
    assert business.liquid_of("bowl of soup") == business.LIQUIDS["soup"]
    assert business.liquid_of("coffee mug") == business.LIQUIDS["coffee"]
    assert business.liquid_of("book") is None and business.liquid_of("bottle") is None
    assert business.two_handed("soup bowl") and not business.two_handed("coins")


def test_characters_keep_their_side_of_the_screen_within_a_scene():
    """The model swapped left/right between shots; the blocking then walked the two through each other, and a seated
    man jumped across the street. Whoever is already in the scene stays where they were."""
    from services.ir.from_storyboard import storyboard_to_ir

    shot = lambda a, pa, b, pb, beat="": {"scene_id": "st", "beat": beat, "characters": [  # noqa: E731
        {"character_id": a, "position": pa, "action": "talk"}, {"character_id": b, "position": pb, "action": "talk"}]}
    sb = coerce_storyboard({
        "characters": [{"id": "sami", "name": "Sami"}, {"id": "nadia", "name": "Nadia"}],
        "scenes": [{"id": "st", "name": "Street", "environment": "street"}],
        "shots": [shot("sami", "left", "nadia", "right"), shot("nadia", "left", "sami", "right")]}, duration=8)
    ir = storyboard_to_ir(sb, project_id="p")
    first = {a.character: a.mark for a in ir.shots[0].actors}
    second = {a.character: a.mark for a in ir.shots[1].actors}
    assert first == second and all(a.start is None for a in ir.shots[1].actors)
