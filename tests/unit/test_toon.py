"""The toy characters' pure-Python side: painted faces, the design plan, cartoon acting, screen-space stickers."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from forge_blender_runtime import acting, motion, toonface
from forge_blender_runtime.toonplan import HAIR_STYLES, HEADS, plan_toon
from services.render import face_atlas, overlays, stickers
from services.story.schemas import coerce_storyboard
from services.story.series import expand_episode, load_series

ROOT = Path(__file__).resolve().parents[2]
IDENT = {"id": "x", "primary": "#112233", "secondary": "#445566", "accent": "#778899"}


# ── painted faces ───────────────────────────────────────


def test_every_expression_uses_cells_that_exist() -> None:
    assert len(toonface.EXPRESSIONS) >= 25  # the series bible asks for at least 25
    for name, (eyes, brows, mouth, extras) in toonface.EXPRESSIONS.items():
        assert eyes in toonface.EYES, name
        assert brows in toonface.BROWS, name
        assert mouth in toonface.MOUTHS, name
        assert extras in toonface.EXTRAS, name


def test_every_story_emotion_and_viseme_has_a_face() -> None:
    for emotion in ("neutral", "happy", "sad", "surprised", "excited", "angry", "afraid", "thinking"):
        assert toonface.EMOTION_FACE[emotion] in toonface.EXPRESSIONS
    for cell in toonface.VISEME_MOUTH.values():
        assert cell in toonface.MOUTHS


@pytest.mark.parametrize("layer", list(toonface.LAYERS))
def test_every_layer_fits_its_atlas_grid(layer: str) -> None:
    cols, rows = toonface.GRID[layer]
    assert len(toonface.LAYERS[layer]) <= cols * rows


def test_cell_offsets_stay_inside_the_atlas_and_are_distinct() -> None:
    for layer, cells in toonface.LAYERS.items():
        seen = set()
        sx, sy = toonface.cell_scale(layer)
        for cell in cells:
            x, y = toonface.cell_offset(layer, cell)
            assert 0 <= x <= 1 - sx + 1e-9 and 0 <= y <= 1 - sy + 1e-9
            seen.add((round(x, 5), round(y, 5)))
        assert len(seen) == len(cells)


def test_atlas_cells_are_painted_with_transparent_margins() -> None:
    """A cell's edge must be clear: the head's UVs are clamped onto it, so paint there would smear over the head."""
    for layer in ("eyes", "mouth", "brows"):
        for cell in toonface.LAYERS[layer]:
            img = face_atlas.PAINTERS[layer](cell)
            alpha = img.getchannel("A")
            w, h = alpha.size
            edge = [alpha.getpixel((x, y)) for x in range(0, w, 97) for y in (0, h - 1)]
            assert max(edge) == 0, f"{layer}/{cell} paints up to the cell edge"


def test_face_track_blinks_and_lip_syncs_and_a_beat_changes_expression() -> None:
    lines = [{"start": 1.0, "end": 1.5, "mouth": [[0.0, "D"], [0.25, "F"]]}]
    track = toonface.frames_track(48, 24.0, emotion="happy", beats=[{"t": 1.6, "face": "shocked"}], lines=lines,
                                  blinks=[0.4], eye_angles=[(0.0, 0.0)] * 48)
    assert track[0]["mouth"] == toonface.expression("happy")[2]
    assert any(f["eyes"] == "closed" for f in track[9:13])  # the blink at 0.4 s
    assert track[26]["mouth"] == "v_d" and "v_f" in {f["mouth"] for f in track[30:37]}
    assert track[46]["eyes"] == toonface.expression("shocked")[0] and track[46]["mouth"] == "o_big"


def test_eyes_snap_towards_what_they_look_at_but_only_when_open() -> None:
    track = toonface.frames_track(2, 24.0, emotion="neutral", beats=[], lines=[], blinks=[],
                                  eye_angles=[(14.0, 0.0), (-14.0, 0.0)])
    assert [f["eyes"] for f in track] == ["look_right", "look_left"]
    closed = toonface.frames_track(1, 24.0, emotion="neutral", beats=[{"t": 0.0, "face": "laugh"}], lines=[], blinks=[],
                                   eye_angles=[(14.0, 0.0)])
    assert closed[0]["eyes"] == "happy"


# ── characters ──────────────────────────────────────────


def test_plan_falls_back_instead_of_failing_on_an_unknown_design() -> None:
    plan = plan_toon({**IDENT, "design": {"head": "pyramid", "hair": "mohawk-of-doom", "top": "cape"}})
    assert plan["head"]["name"] in HEADS and plan["hair"]["style"] in HAIR_STYLES and plan["top"]["style"] != "cape"


def test_ages_read_differently_with_no_design_at_all() -> None:
    child = plan_toon({**IDENT, "age": "child", "gender": "female"})
    gran = plan_toon({**IDENT, "age": "elder", "gender": "female"})
    assert child["bottom"]["style"] == "shorts" and "wrinkles" in gran["decal"]
    assert child["hair"]["style"] != gran["hair"]["style"]


def test_the_painted_face_stays_on_the_head() -> None:
    for name in HEADS:
        plan = plan_toon({**IDENT, "design": {"head": name}})
        assert plan["head"]["face_w"] < plan["head"]["rx"] and plan["head"]["face_h"] < plan["head"]["rz"]


@pytest.mark.parametrize("series", ["mimi_and_biscuit", "hopscotch_hollow"])
def test_the_series_bible_is_complete(series: str) -> None:
    bible = load_series(series)
    assert 4 <= len(bible["characters"]) <= 8
    silhouettes = set()
    for c in bible["characters"]:
        plan = plan_toon({**c, **c["colors"], "gender": c["voice"]})
        assert c["catchphrase"] and c["design"]["voice_id"]
        silhouettes.add((plan["head"]["name"], plan["hair"]["style"], plan["top"]["style"], plan["species"]))
    assert len(silhouettes) == len(bible["characters"])  # nobody can be mistaken for anybody else


def test_a_fox_is_a_species_whose_tall_ears_count_in_the_contact_check() -> None:
    from forge_blender_runtime import touch

    fox = plan_toon({**IDENT, "kind": "creature", "design": {"species": "fox"}})
    kitty = plan_toon({**IDENT, "kind": "creature", "design": {"species": "kitty"}})
    assert fox["species"] == "fox" and fox["decal"] == "muzzle" and fox["hair"]["style"] == "none"
    top = fox["head"]["z"] + fox["head"]["rz"]
    ears = [s for s in touch._hair_spheres(fox, 1.0) if s[2] > top]
    assert len(ears) == 2 and len(touch._hair_spheres(kitty, 1.0)) < len(touch._hair_spheres(fox, 1.0))


# ── acting ──────────────────────────────────────────────


def test_every_pose_names_real_joints() -> None:
    from forge_blender_runtime.rig import BONES

    assert len(acting.POSES) >= 40
    for name, pose in acting.POSES.items():
        for joint in pose:
            assert joint in BONES or joint in ("crouch", "drop", "lift"), f"{name}: {joint}"


def test_a_move_anticipates_then_overshoots_then_settles() -> None:
    assert acting.blend_curve(0.0, 1.0) == 0.0
    assert acting.blend_curve(0.97, 1.0) < 0.0  # back first
    peak = max(acting.blend_curve(1.0 + i / 100, 1.0) for i in range(50))
    assert peak > 1.05  # past the pose
    assert acting.blend_curve(1.6, 1.0) == 1.0  # and home


def test_a_hop_leaves_the_floor_stretches_and_lands_with_a_squash() -> None:
    beats = [{"t": 0.0, "hop": 0.4}]
    air = acting.AIR_BASE + acting.AIR_PER_METRE * 0.4
    assert acting.hop_state(air / 2, beats)[0] == pytest.approx(0.4, abs=0.01)
    assert acting.hop_state(air * 0.3, beats)[1] > 1.0
    assert min(acting.hop_state(air + i / 100, beats)[1] for i in range(28)) < 0.85
    assert acting.hop_state(air + 1.0, beats) == (0.0, 1.0)


def test_a_pose_never_tears_an_object_out_of_a_busy_hand() -> None:
    a = motion.Actor(id="x", acting=[{"t": 0.0, "pose": "cheer", "speed": "snappy"}])
    free = motion.pose_at(a, 1.0).joints["upper_arm.R"]
    busy = motion.Actor(id="x", acting=a.acting, holds=[(-1.0, 5.0, "R", True)])
    held = motion.pose_at(busy, 1.0).joints["upper_arm.R"]
    assert abs(free[1]) > 100 and abs(held[1]) < 40


def test_mirroring_swaps_sides_and_mirrors_the_roll() -> None:
    pose = acting._pose_of({"pose": "wave", "mirror": True})
    assert "upper_arm.L" in pose and pose["upper_arm.L"][1] == -acting.POSES["wave"]["upper_arm.R"][1]


def test_auto_performance_gives_a_silent_statue_something_to_do() -> None:
    assert acting.auto_beats("idle", "sad", 3.0, [], 1)
    assert acting.auto_beats("celebrate", "happy", 3.0, [], 1)[0]["hop"] > 0
    talk = acting.auto_beats("talk", "neutral", 5.0, [(0.5, 3.4)], 1)
    assert len(talk) >= 2  # a long line changes shape halfway
    assert acting.auto_beats("walk_in", "happy", 3.0, [], 1) == []  # the walk stays the walk
    assert acting.auto_beats("wave", "happy", 3.0, [], 1, busy=True) == []  # holding something: no arm poses


def _probe_toon() -> dict:
    code = ("import json;from forge_blender_runtime import rig,framing,motion;"
            "print(json.dumps({'p':rig.PROFILE,'pet':rig.body_scale({'kind':'creature','age':'child'}),"
            "'kid':rig.body_scale({'kind':'human','age':'child'}),'bones':rig.BONES,'yaw':motion.TOON_MAX_YAW}))")
    env = {**os.environ, "FORGE_SKELETON": "toon", "PYTHONPATH": str(ROOT)}
    return json.loads(subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True).stdout)


def test_the_toon_profile_uses_the_toy_skeleton_and_a_pet_is_pet_sized() -> None:
    from forge_blender_runtime import rig

    probe = _probe_toon()
    assert probe["p"] == "toon" and probe["bones"] == rig.BONES  # same skeleton: clips, foot lock and QC all still fit
    assert probe["pet"] < probe["kid"]


# ── stickers ────────────────────────────────────────────


def test_a_point_ahead_of_the_camera_projects_to_the_middle_and_right_is_right() -> None:
    cam, target = (0.0, -4.0, 1.0), (0.0, 0.0, 1.0)
    x, y, front = overlays.project((0.0, 0.0, 1.0), cam, target, 40.0, 720, 1280)
    assert front and x == pytest.approx(0.5) and y == pytest.approx(0.5)
    x, _, _ = overlays.project((0.5, 0.0, 1.0), cam, target, 40.0, 720, 1280)
    assert x > 0.5
    _, y, _ = overlays.project((0.0, 0.0, 1.5), cam, target, 40.0, 720, 1280)
    assert y < 0.5
    assert overlays.project((0.0, -9.0, 1.0), cam, target, 40.0, 720, 1280)[2] is False


def test_unknown_stickers_are_dropped_not_fatal() -> None:
    assert overlays._clean({"kind": "explosion"}) is None
    assert overlays._clean({"kind": "heart", "scale": 99})["scale"] == 3.0


def test_a_sticker_without_a_character_stays_where_it_was_put() -> None:
    shot = {"start": 2.0, "duration": 3.0, "fx": [{"kind": "confetti", "at": 0.5}, {"kind": "word", "text": "POP", "x": 0.3, "y": 0.6}]}
    out = overlays.overlays_for([shot], width=720, height=1280)
    assert [o["kind"] for o in out] == ["confetti", "word"]
    assert out[1]["track"] == [[2.0, 0.3, 0.6]] and out[0]["t0"] == 2.5


def test_every_sticker_draws_and_pops() -> None:
    font = ROOT / "assets_library" / "fonts" / "LuckiestGuy-Regular.ttf"
    if not font.is_file():
        pytest.skip("caption font not installed")
    for kind in stickers.KINDS:
        if kind in stickers.PARTICLES:
            continue
        art = stickers.sprite(kind, "+1", "ball", 150, str(font))
        assert art.getchannel("A").getextrema()[1] > 0, kind
    assert stickers.pop_state(0.0, 1.0, 2.0) == (0.0, 0.0)
    assert stickers.pop_state(1.1, 1.0, 2.0)[0] > 0.9


# ── a series episode ────────────────────────────────────


def _episode() -> dict:
    return json.loads((ROOT / "config" / "series" / "episodes" / "e01_the_red_ball.json").read_text(encoding="utf-8"))


def test_an_episode_expands_to_its_cast_with_a_narrator_nobody_sees() -> None:
    story = expand_episode(_episode())
    ids = [c["id"] for c in story["characters"]]
    assert ids[0] == "narrator" and story["characters"][0]["offscreen"] and {"mimi", "leo", "biscuit"} <= set(ids)
    sb = coerce_storyboard(story, duration=36)
    assert not any(p.character_id == "narrator" for sh in sb.shots for p in sh.characters)
    assert sum(d.character_id == "narrator" for sh in sb.shots for d in sh.dialogue) >= 4  # voice-led: 3-5s cannot read
    assert sb.style_guide.pace == "gentle"


def test_the_directors_acting_marks_and_stickers_survive_coercion() -> None:
    sb = coerce_storyboard(expand_episode(_episode()), duration=36)
    first = next(p for p in sb.shots[0].characters if p.character_id == "mimi")
    assert any(beat.get("hop", 0) > 0 for beat in first.acting) and first.mark == [-0.32, 0.0]
    assert sb.shots[0].fx and first.action == "idle"  # the beat's "bounces" must not overrule the director


# ── the scene composer ──────────────────────────────────


def test_every_named_set_is_valid_and_every_prop_exists() -> None:
    from forge_servers.blender.schemas import SetSpec
    from services.assets.props import load_index
    from services.story.series import SETS, load_set

    names = sorted(p.stem for p in SETS.glob("*.json"))
    assert len(names) >= 6
    index = load_index(ROOT / "assets_library")
    for name in names:
        spec = SetSpec.model_validate(load_set(name))
        for item in spec.items:
            if item.prop and index:
                assert item.prop in index, f"{name}: {item.prop}"


def test_a_set_item_is_exactly_one_thing() -> None:
    from forge_servers.blender.schemas import SetItem

    SetItem(shape="box", size=[1.0, 1.0, 1.0])
    with pytest.raises(ValueError, match="exactly one"):
        SetItem(shape="box", prop="couch")
    with pytest.raises(ValueError, match="exactly one"):
        SetItem(color="#FF0000")


def test_a_set_item_cannot_name_a_file() -> None:
    from forge_servers.blender.schemas import SetItem

    with pytest.raises(ValueError):
        SetItem(prop="../../secret.gltf")
    with pytest.raises(ValueError):  # the server fills in the file path; a request cannot
        SetItem(shape="box", gltf="C:/evil.gltf")


def test_an_unknown_prop_is_a_clear_error_with_suggestions() -> None:
    from forge_servers.blender.assets import resolve_set
    from forge_servers.common.errors import ForgeToolError

    if not (ROOT / "assets_library" / "props" / "index.json").is_file():
        pytest.skip("props not installed")
    with pytest.raises(ForgeToolError, match="did you mean"):
        resolve_set({"items": [{"prop": "couchh"}]})


def test_a_scene_can_name_a_set_and_add_to_it() -> None:
    story = expand_episode({"title": "t", "scenes": [{"id": "a", "name": "A", "set": "bedroom",
                                                      "add": [{"text": "HI", "at": [0, 2], "z": 1.0}]}], "shots": []})
    scene = story["scenes"][0]
    assert scene["environment"] == "custom" and scene["set"]["items"][-1]["text"] == "HI"
    with pytest.raises(ValueError, match="no set called"):
        expand_episode({"title": "t", "scenes": [{"id": "a", "name": "A", "set": "moon_base"}], "shots": []})


def test_a_composed_scene_survives_coercion_as_a_custom_set() -> None:
    sb = coerce_storyboard(expand_episode(json.loads(
        (ROOT / "config" / "series" / "episodes" / "e03_not_yet.json").read_text(encoding="utf-8"))), duration=44)
    assert {s.environment for s in sb.scenes} == {"custom"} and len(sb.scenes) == 3
    assert all(s.set.get("items") for s in sb.scenes)


# ── big physical comedy ─────────────────────────────────


def test_a_dash_ends_exactly_on_its_target() -> None:
    beats = [{"t": 1.0, "to": [2.0, 0.5], "dur": 0.5}]
    assert acting.dash_state(0.5, beats, (0.0, 0.0))[:2] == (0.0, 0.0)
    middle = acting.dash_state(1.25, beats, (0.0, 0.0))
    assert 0 < middle[0] < 2.0 and middle[2] > 0.5 and middle[3] is not None
    assert acting.dash_state(2.0, beats, (0.0, 0.0))[:3] == (2.0, 0.5, 0.0)


def test_a_flip_goes_all_the_way_round_and_a_topple_stays_down() -> None:
    assert acting.whole_body(5.0, [{"t": 0.0, "flip": 1, "hop": 1.0}])[1] == pytest.approx(360.0)
    assert acting.whole_body(5.0, [{"t": 0.0, "spin": 2}])[0] == pytest.approx(720.0)
    assert acting.whole_body(5.0, [{"t": 0.0, "tip": 86}])[2] == pytest.approx(86.0, abs=0.1)
    assert acting.whole_body(9.0, [{"t": 0.0, "tip": 86}, {"t": 5.0, "tip": 0}])[2] == pytest.approx(0.0)


def test_a_somersault_keeps_the_middle_of_the_body_on_its_path() -> None:
    a = motion.Actor(id="x", acting=[{"t": 0.0, "flip": 1, "hop": 0.0, "dur": 1.0}])
    upside_down = motion.pose_at(a, 0.5)
    assert upside_down.pitch == pytest.approx(180.0, abs=1.0)
    assert upside_down.location[2] == pytest.approx(2 * acting.MIDDLE * a.scale, abs=0.02)


# ── the picture and the sound stay together ─────────────


def test_whip_is_centred_on_a_change_of_place() -> None:
    shots = [{"start": 0.0, "duration": 2.0, "scene_id": "a"}, {"start": 2.0, "duration": 2.0, "scene_id": "b"}]
    whip = overlays.overlays_for(shots, width=720, height=1280)
    assert [o["kind"] for o in whip] == ["whip"] and whip[0]["t0"] < 2.0 < whip[0]["t1"]


def test_every_picture_effect_draws_without_changing_the_frame_size() -> None:
    from PIL import Image

    font = ROOT / "assets_library" / "fonts" / "LuckiestGuy-Regular.ttf"
    if not font.is_file():
        pytest.skip("caption font not installed")
    frame = Image.new("RGBA", (360, 640), (40, 160, 90, 255))
    for i in range(0, 360, 40):  # a flat picture would look the same zoomed, shaken or smeared
        frame.paste((230, 80 + i // 3, 60, 255), (i, 100 + i, i + 20, 300 + i))
    for kind in stickers.FRAME_FX + ("speed_lines", "dust", "impact"):
        o = {"kind": kind, "t0": 0.0, "t1": 1.0, "track": [[0.0, 0.5, 0.5]], "scale": 1.0, "text": "", "icon": ""}
        out = stickers.draw_overlays(frame.copy(), [o], 0.3, font)
        assert out.size == frame.size, kind
        assert out.convert("RGB").tobytes() != frame.convert("RGB").tobytes(), kind


def test_voice_check_finds_a_missing_line_and_a_late_one() -> None:
    from scripts.hear import check_lines

    shots = [{"start": 10.0, "lines": [{"start": 0.0, "end": 2.0, "text": "Hello there Mimi", "name": "N"}]}]
    heard = [{"start": 10.1, "end": 10.4, "text": "hello"}, {"start": 10.4, "end": 10.7, "text": "there"},
             {"start": 10.7, "end": 11.0, "text": "mimi"}]
    assert check_lines(heard, shots)[0]["ok"]
    assert not check_lines([], shots)[0]["ok"]
    late = [{**h, "start": h["start"] + 0.7, "end": h["end"] + 0.7} for h in heard]
    assert not check_lines(late, shots)[0]["ok"]


def test_voice_check_trusts_the_line_heard_alone_when_the_film_stamps_its_first_word_elsewhere() -> None:
    from scripts.hear import check_lines

    # reel v5: whisper over the whole film stamped "Biscuit" 2 s early; the line cut out by itself was heard in full
    shots = [{"start": 7.0, "lines": [{"key": "shot_2_0", "start": 3.5, "end": 4.3, "text": "Biscuit hid.", "name": "N"},
                                      {"key": "shot_2_1", "start": 4.7, "end": 6.2, "text": "He was very good at hiding."}]}]
    heard = [{"start": 7.6, "end": 8.0, "text": "biscuit"}, {"start": 10.6, "end": 10.9, "text": "hid"},
             {"start": 11.7, "end": 12.0, "text": "he"}, {"start": 12.0, "end": 12.2, "text": "was"},
             {"start": 12.2, "end": 12.4, "text": "very"}]
    assert not check_lines(heard, shots)[0]["ok"]
    row = check_lines(heard, shots, {"shot_2_0": "Biscuit hid."})[0]
    assert row["ok"] and row["match"] == 1.0
    assert not check_lines([], shots, {"shot_2_0": "Biscuit hid."})[0]["ok"]  # heard alone, but nowhere on time
    # whisper put "hid" 0.1 s late, but the line's own recording sits 0.6 s late in the film: that is the truth
    assert not check_lines(heard, shots, {"shot_2_0": "Biscuit hid."}, {"shot_2_0": 0.6})[0]["ok"]
    assert check_lines(heard, shots, {"shot_2_0": "Biscuit hid."}, {"shot_2_0": -0.02})[0]["offset_s"] == 0.02


def test_voice_check_finds_a_line_recording_under_music_to_the_sample() -> None:
    import numpy as np

    from scripts.hear import RATE, placed_at

    rng = np.random.default_rng(3)
    line = (np.sin(np.linspace(0, 900, RATE)) * np.hanning(RATE) + rng.normal(0, 0.1, RATE)).astype(np.float32)
    film = rng.normal(0, 0.3, 3 * RATE).astype(np.float32)  # loud music and effects
    film[12345:12345 + RATE] += line
    at, score = placed_at(film, line)
    assert at == 12345 and score > 0.5
    assert placed_at(film[:100], line) == (0, 0.0)


def test_voice_check_times_a_bark_but_does_not_read_it() -> None:
    from scripts.hear import check_lines

    shots = [{"start": 0.0, "lines": [{"key": "w", "start": 5.5, "end": 5.7, "text": "Woof?", "name": "Biscuit"}]}]
    assert check_lines([], shots, {"w": "(laughs)"}, {"w": 0.0})[0]["ok"]
    assert not check_lines([], shots, {"w": "(laughs)"}, {"w": 0.9})[0]["ok"]
    assert not check_lines([], shots, {"w": "(laughs)"})[0]["ok"]  # never found in the film at all


def test_the_episode_only_uses_poses_faces_and_stickers_that_exist() -> None:
    from forge_servers.blender.schemas import ActingBeat

    for shot in _episode()["shots"]:
        for c in shot["characters"]:
            for b in c.get("acting", []):
                ActingBeat(**b)
        for f in shot.get("fx", []):
            assert f["kind"] in stickers.KINDS


def test_a_typo_in_a_performance_is_a_clear_error() -> None:
    from forge_servers.blender.schemas import ActingBeat

    with pytest.raises(ValueError, match="unknown pose"):
        ActingBeat(t=0.0, pose="moonwalk")
    with pytest.raises(ValueError, match="unknown face"):
        ActingBeat(t=0.0, face="smirking_hard")


def test_gentle_pacing_cuts_less_often() -> None:
    from types import SimpleNamespace

    from services.ir.shorts import plan_cuts

    p = SimpleNamespace(character_id="a", business="", object="", action="talk")
    shot = SimpleNamespace(duration=8.0, characters=[p], one_take=False, shot="", subject="", angle="")
    fast = plan_cuts(shot, first=False, lines=[], line_end={}, counter=[0])
    slow = plan_cuts(shot, first=False, lines=[], line_end={}, counter=[0], pace="gentle")
    assert len(slow) < len(fast) and min(s.duration for s in slow) >= 2.4


def test_a_character_opens_their_eyes_to_talk() -> None:
    lines = [{"start": 0.5, "end": 1.5, "visemes": [[0.5, "A"], [1.0, "C"]]}]
    track = toonface.frames_track(48, 24.0, emotion="happy", beats=[{"t": 0.0, "face": "smile"}], lines=lines, blinks=[],
                                  eye_angles=[(0.0, 0.0)] * 48)
    assert track[2]["eyes"] == "content"  # a contented smile, until they speak
    assert track[24]["eyes"] != "content"
    assert track[47]["eyes"] == "content"


def test_a_squat_keeps_both_feet_flat_on_the_floor() -> None:
    for name in ("squat", "squat_point"):
        pose = acting.POSES[name]
        for side in "LR":
            assert pose[f"thigh.{side}"][0] + pose[f"shin.{side}"][0] + pose[f"foot.{side}"][0] == 0


def test_an_authored_mark_is_not_turned_into_a_walk_in() -> None:
    from services.ir.from_storyboard import GIVE_GAP, _block
    from services.story.schemas import Shot

    def shot(**giver):
        return Shot.model_validate({"id": "s1", "scene_id": "a", "duration": 3, "shot": "two_shot", "characters": [
            {"character_id": "tobi", "emotion": "happy", "business": "give", "object": "cookie", "to": "mimi", **giver},
            {"character_id": "mimi", "emotion": "happy"}]})

    placed = _block(shot(mark=[0.55, 0.0]), [0.55, -0.55], {})
    assert placed["tobi"]["start"] is None
    assert placed["tobi"]["mark"] == (-0.55 + GIVE_GAP, 0.0)
    assert _block(shot(), [0.55, -0.55], {})["tobi"]["start"] is not None


def test_the_kitchen_wall_is_dressed_where_a_low_camera_sees_it() -> None:
    from forge_servers.blender.schemas import SetSpec

    spec = SetSpec.model_validate(json.loads((ROOT / "config/sets/toy_kitchen.json").read_text(encoding="utf-8")))
    assert sum(1 for item in spec.items if item.z >= 3.0) >= 8


def test_holding_a_scene_prop_is_kept_but_a_stray_hold_is_not() -> None:
    def story(obj: str) -> dict:
        return {"title": "t", "logline": "l", "characters": [{"id": "mimi", "name": "Mimi"}],
                "scenes": [{"id": "a", "name": "park", "description": "a park", "props": ["ball"]}],
                "shots": [{"scene_id": "a", "duration": 4, "shot": "wide", "beat": "she smiles", "characters": [
                    {"character_id": "mimi", "emotion": "happy", "business": "hold", "object": obj}]}]}

    assert coerce_storyboard(story("ball"), duration=4).shots[0].holding == {"ball": "mimi"}
    assert coerce_storyboard(story("money"), duration=4).shots[0].holding == {}
