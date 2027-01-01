"""Camera moves, gag props, weather, and the sound of a place: what makes a film feel directed."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from forge_blender_runtime import framing, gagplan, rig
from services.audio import ambience as amb
from services.audio import shorts_audio as sa
from services.ir.camera_moves import apply_move, marks_during, path_of, plan_setups
from services.ir.shorts import segment_keys
from services.story.schemas import coerce_storyboard

MARKS = {"mimi": (-1.0, 0.0), "papa": (1.0, 0.2)}
STATURES = {"mimi": 1.1, "papa": 1.75}
HEIGHTS = {"mimi": 0.9, "papa": 1.4}


def _keys(setup: dict, beats: dict | None = None, duration: float = 3.0) -> list[dict]:
    seg = plan_setups([setup], duration, list(MARKS))[0]
    plain = segment_keys(seg, MARKS, HEIGHTS, STATURES, kit=False, size=(720, 1280))
    return apply_move(seg, plain, MARKS, beats or {}, STATURES)


def test_setups_become_cuts_in_order_and_bad_values_fall_back():
    segs = plan_setups([{"at": 2.0, "size": "close_up", "subject": "papa", "move": "crash"},
                        {"at": 0.0, "size": "wide", "move": "nonsense"}, {"at": 1.0, "size": "??", "subject": "ghost"}],
                       4.0, ["mimi", "papa"])
    assert [(s.t0, s.t1) for s in segs] == [(0.0, 1.0), (1.0, 2.0), (2.0, 4.0)]
    assert segs[0].size == "wide" and segs[0].move == ""
    assert segs[1].size == "medium" and segs[1].subject == "mimi"  # a medium of nobody would frame the floor
    assert segs[2].subject == "papa" and segs[2].move == "crash"


@pytest.mark.parametrize("move", ["push", "pull", "crash", "drift", "orbit", "follow", "crane_down", "crane_up", "tilt_up",
                                  "whip", "zolly"])
def test_every_move_is_a_key_per_frame_above_the_floor(move):
    keys = _keys({"size": "medium", "subject": "mimi", "move": move})
    assert len(keys) == 72 and all(k["free"] for k in keys)
    assert all(k["pos"][2] >= framing.MIN_CAMERA_Z for k in keys)
    assert keys[1]["t"] - keys[0]["t"] == pytest.approx(1 / 24, abs=1e-3)
    # the render, the stickers and the QC all read the look-at through this one function
    assert len(rig.target_point(keys[0]["look_at"], {})) == 3


def test_a_set_up_with_no_move_stays_two_keys():
    assert len(_keys({"size": "medium", "subject": "mimi"})) == 2


def test_a_planned_move_is_never_refitted_to_the_actors():
    keys = _keys({"size": "medium", "subject": "mimi", "move": "follow"})
    assert framing.fit_marks(keys, MARKS, 40.0, 720, 1280) == keys


def test_the_follow_camera_runs_the_path_the_legs_run():
    beats = {"mimi": [{"t": 0.5, "to": [4.0, 0.0], "dur": 1.5}]}
    keys = _keys({"size": "medium", "subject": "mimi", "move": "follow"}, beats)
    start, end = keys[0]["pos"], keys[-1]["pos"]
    assert end[0] - start[0] == pytest.approx(5.0, abs=0.1)  # she ran 5 m and it came with her
    x, _, run = path_of("mimi", MARKS, beats, 1.25)
    assert run > 0.9 and -1.0 < x < 4.0
    # and the operator lags a touch behind: halfway through the dash the camera has not caught up yet
    mid = keys[30]["pos"][0] - start[0]
    assert mid < x + 1.0


def test_a_crash_zoom_starts_far_and_lands_close_fast():
    keys = _keys({"size": "close_up", "subject": "mimi", "move": "crash"})
    target = rig.target_point(keys[0]["look_at"], {})
    d0, d10 = math.dist(keys[0]["pos"], target), math.dist(keys[10]["pos"], target)
    assert d0 > 1.7 * d10


def test_a_dolly_zoom_changes_the_lens_with_the_distance():
    keys = _keys({"size": "close_up", "subject": "mimi", "move": "zolly"})
    target = rig.target_point(keys[0]["look_at"], {})
    a = keys[0]["lens_mm"] / math.dist(keys[0]["pos"], target)
    b = keys[-1]["lens_mm"] / math.dist(keys[-1]["pos"], target)
    assert a == pytest.approx(b, rel=0.06)  # the floor limit may nudge it; the face stays the same size while the world warps
    assert keys[0]["lens_mm"] > keys[-1]["lens_mm"]


def _no_head(who: str, t: float) -> gagplan.Vec:
    return (0.0, 0.0, 1.2)


@pytest.mark.parametrize("gag", [
    {"kind": "tower", "at": 1.0, "x": 0.5}, {"kind": "balloon", "at": 1.5, "x": 0.0, "z": 1.0},
    {"kind": "pie", "at": 1.0, "on": "mimi", "from": [-2, 0, 1]}, {"kind": "jelly", "at": 0.5, "x": 0.5},
    {"kind": "rain_cloud", "at": 0.3, "on": "mimi"}, {"kind": "drop_on", "at": 1.0, "on": "mimi"},
    {"kind": "poof", "at": 1.0}, {"kind": "burst", "at": 1.0}, {"kind": "bubbles"},
    {"kind": "prop", "keys": [{"t": 0, "pos": [0, 0, 1]}, {"t": 1, "pos": [1, 0, 1], "ease": "snap"}]}])
def test_every_gag_has_a_sample_for_every_frame(gag):
    pieces = gagplan.plan_gag(gag, frames=72, fps=24.0, head_of=_no_head)
    assert pieces
    assert all(len(p["track"]) == 72 for p in pieces)
    for p in pieces:
        for loc, rot, scale in p["track"]:
            assert all(math.isfinite(v) for v in (*loc, *rot, *scale))


def test_an_unknown_gag_is_nothing_not_an_error():
    assert gagplan.plan_gag({"kind": "kazoo"}, frames=10, fps=24.0, head_of=_no_head) == []


def test_a_tower_stands_sways_then_falls_and_rests_on_the_floor():
    pieces = gagplan.plan_gag({"kind": "tower", "at": 1.0, "x": 0.0, "n": 6, "size": 0.25}, frames=96, fps=24.0, head_of=_no_head)
    top = pieces[-1]["track"]
    assert top[0][0][2] > 1.2  # stacked up
    assert abs(top[20][0][0]) > 0.0  # it sways before it goes
    assert top[-1][0][2] == pytest.approx(0.125, abs=0.03)  # and ends up lying on the floor
    assert all(s[0][2] >= 0.1 for p in pieces for s in p["track"])  # never through it


def test_a_fallen_tower_is_already_a_heap_and_stays_one():
    pieces = gagplan.plan_gag({"kind": "tower", "at": 1.0, "x": 0.0, "n": 6, "size": 0.25, "fallen": True}, frames=48, fps=24.0, head_of=_no_head)
    assert all(len(p["track"]) == 48 and len({s[0] for s in p["track"]}) == 1 for p in pieces)  # not one block moves
    assert all(p["track"][0][0][2] == pytest.approx(0.125, abs=0.03) for p in pieces)  # and all of them are on the floor


def test_a_balloon_grows_then_is_gone_after_the_pop_and_its_shreds_fly():
    pieces = gagplan.plan_gag({"kind": "balloon", "at": 1.5, "t0": 0.0, "z": 1.0, "size": 0.5}, frames=72, fps=24.0, head_of=_no_head)
    body = next(p for p in pieces if p["name"] == "balloon")["track"]
    assert body[3][2][0] < body[30][2][0]
    assert body[40] == gagplan.HIDDEN
    shred = next(p for p in pieces if p["name"].startswith("shred"))["track"]
    assert shred[30] == gagplan.HIDDEN and shred[40][2] != (0.0, 0.0, 0.0)


def test_pie_cream_stays_on_the_face_it_hit():
    moving = lambda who, t: (t, 0.0, 1.2)  # noqa: E731
    pieces = gagplan.plan_gag({"kind": "pie", "at": 0.5, "on": "mimi", "from": [-2, 0, 1]}, frames=48, fps=24.0, head_of=moving)
    cream = next(p for p in pieces if p["name"] == "cream_0")["track"]
    assert cream[6] == gagplan.HIDDEN
    assert cream[40][0][0] == pytest.approx(40 / 24, abs=1e-6)  # she runs, the cream goes with her


def test_a_rain_cloud_follows_its_owner_and_leaves_on_time():
    moving = lambda who, t: (t * 2, 0.0, 1.2)  # noqa: E731
    pieces = gagplan.plan_gag({"kind": "rain_cloud", "at": 0.2, "until": 1.5, "on": "mimi"}, frames=60, fps=24.0, head_of=moving)
    cloud = pieces[0]["track"]
    assert cloud[2] == gagplan.HIDDEN and cloud[59] == gagplan.HIDDEN
    assert cloud[30][0][0] > cloud[10][0][0] + 1.0


@pytest.mark.parametrize("kind", gagplan.WEATHER)
def test_weather_starts_mid_air_and_stays_near_the_action(kind):
    pieces = gagplan.plan_weather(kind, frames=48, fps=24.0)
    assert pieces and all(len(p["track"]) == 48 for p in pieces)
    assert any(p["track"][0][0][2] > 1.0 for p in pieces)
    assert all(-1 <= s[0][2] <= 5 for p in pieces for s in p["track"])


def test_unknown_weather_is_nothing():
    assert gagplan.plan_weather("frogs", frames=10, fps=24.0) == []


def test_the_story_keeps_setups_gags_weather_and_how_a_line_is_said():
    story = coerce_storyboard({
        "title": "T", "characters": [{"id": "a", "name": "A"}], "scenes": [{"id": "s", "name": "S", "ambience": "beach"}],
        "shots": [{"scene_id": "s", "duration": 3, "setups": [{"at": 0, "size": "wide", "move": "orbit"}],
                   "gags": [{"kind": "tower", "at": 1}], "weather": "snow", "ambience": ["rain"], "music": {"mood": "tender"},
                   "characters": [{"character_id": "a"}],
                   "dialogue": [{"character_id": "a", "text": "Oh no!", "emotion": "scared", "at": 1.2}]}]}, duration=3)
    sh = story.shots[0]
    assert sh.setups[0]["move"] == "orbit" and sh.gags[0]["kind"] == "tower" and sh.weather == "snow"
    assert sh.ambience == ["rain"] and sh.music == {"mood": "tender"}
    assert sh.dialogue[0].emotion == "scared" and sh.dialogue[0].at == 1.2
    assert story.scenes[0].ambience == "beach"


# ── the sound of a place ───────────────────────────────


def test_a_set_brings_its_sound_world_and_floor():
    assert amb.place_of({"ambience": "beach"}) == "beach"
    assert amb.place_of({"environment": "kitchen"}) == "indoors"
    assert amb.surface_of("toy_kitchen") == "tile" and amb.surface_of("beach") == "sand"
    assert all(place in amb.PLACES for place in amb.SURFACES)


def test_runs_of_one_place_play_on_across_shots_and_change_with_the_picture():
    shots = [{"scene_id": "a", "start": 0, "duration": 2}, {"scene_id": "a", "start": 2, "duration": 2},
             {"scene_id": "b", "start": 4, "duration": 1}, {"scene_id": "b", "start": 5, "duration": 1, "ambience": ["rain"]}]
    scenes = [{"id": "a", "ambience": "bedroom"}, {"id": "b", "ambience": "beach", "time_of_day": "night"}]
    segs = amb.segments_for(shots, scenes)
    assert [(s["t0"], s["t1"], s["place"]) for s in segs] == [(0, 4, "bedroom"), (4, 5, "beach"), (5, 6, "beach")]
    assert segs[2]["extra"] == ["rain"] and segs[1]["night"] is True


def test_night_swaps_birds_for_crickets():
    names = [src for src, _, _ in amb.layers_of({"place": "park", "night": True})]
    assert "birds" not in names and "night" in names
    assert "rain" in [src for src, _, _ in amb.layers_of({"place": "park", "extra": ["rain"]})]


@pytest.mark.parametrize("name", ["room", "hall", "wind", "fridge", "simmer", "clock"])
def test_synthesised_room_sounds_are_real_and_repeatable(name):
    a, b = amb.synth_source(name, 44100, 3), amb.synth_source(name, 44100, 3)
    assert a.shape == (44100, 2) and np.array_equal(a, b)
    assert float(np.abs(a).max()) > 0
    assert amb.synth_source("nonsense", 100) is None


def test_the_bed_is_silent_for_an_unknown_source_and_never_breaks(tmp_path: Path):
    data, asset = amb.source_audio("nonsense", 4410, tmp_path, "ffmpeg")
    assert asset is None and not data.any()


def test_a_bed_fills_the_film_and_keeps_every_place_at_a_steady_level(tmp_path: Path):
    bed, used = amb.bed(2.0, [{"t0": 0, "t1": 1, "place": "bedroom"}, {"t0": 1, "t1": 2, "place": "toy_kitchen"}], tmp_path, "ffmpeg")
    half, _ = amb.bed(2.0, [{"t0": 0, "t1": 1, "place": "bedroom", "gain": 0.5}, {"t0": 1, "t1": 2, "place": "toy_kitchen"}], tmp_path, "ffmpeg")
    assert np.allclose(half[:30000], bed[:30000] * 0.5, atol=1e-6) and np.allclose(half[-30000:], bed[-30000:])
    assert bed.shape == (88200, 2) and used == set()  # no recordings installed here: the synthesised layers carry it
    rms = lambda x: float(np.sqrt(np.mean(np.square(x))))  # noqa: E731
    assert rms(bed[10000:30000]) > 0.005 and rms(bed[60000:80000]) > 0.005


def test_the_bed_sinks_under_speech():
    bed = np.ones((44100, 2), dtype=np.float32) * 0.1
    voice = np.zeros(44100, dtype=np.float32)
    voice[10000:30000] = 0.3
    out = amb.duck(bed, voice)
    assert out[20000, 0] == pytest.approx(0.1 * (1 - amb.DUCK), abs=1e-3)
    assert out[42000, 0] == pytest.approx(0.1, abs=1e-3)


def test_a_voice_takes_the_room_it_stands_in():
    voice = np.zeros(4410, dtype=np.float32)
    voice[0] = 1.0
    stage = amb.room_tail(voice, "talent_stage")
    room = amb.room_tail(voice, "bedroom")
    assert stage.shape[1] == 2 and stage.shape[0] > room.shape[0]  # a stage rings for longer
    assert amb.room_tail(voice, "playground") is None  # outdoors: no walls, no room
    assert amb.room_tail(voice, "") is None  # the narrator is not in the scene


def test_sad_beats_change_the_music_unless_the_director_says_otherwise():
    shots = [{"start": 0, "duration": 2, "shot3d": {"actors": [{"emotion": "happy"}]}},
             {"start": 2, "duration": 2, "shot3d": {"actors": [{"emotion": "sad"}]}},
             {"start": 4, "duration": 1, "shot3d": {"actors": [{"emotion": "sad"}]}, "music": {"mood": "dramatic", "level": 0.5}},
             {"start": 5, "duration": 1, "shot3d": {"actors": [{"emotion": "happy"}]}, "music": {"level": 0.0}}]
    plan = amb.music_segments(shots, "playful")
    assert [(p["mood"], p["level"]) for p in plan] == [("playful", 1.0), ("tender", 1.0), ("dramatic", 0.5), ("playful", 0.0)]


def test_the_tender_pad_is_quiet_repeatable_stereo():
    a, b = amb.tender_pad(4.0, 1), amb.tender_pad(4.0, 1)
    assert a.shape == (176400, 2) and np.array_equal(a, b) and 0.1 < float(np.abs(a).max()) <= 0.4


def test_the_score_changes_track_and_fades_at_the_end(tmp_path: Path):
    music, used = amb.music_track(3.0, [{"t0": 0, "t1": 3, "mood": "tender", "level": 1.0}], tmp_path, "ffmpeg")
    assert music.shape == (132300, 2) and used == []
    assert abs(music[-1]).max() < 1e-3 and float(np.abs(music).max()) > 0.05


def test_every_stride_of_a_dash_lands_on_the_floor_of_the_place():
    beats = [{"t": 1.0, "to": [2, 0], "dur": 0.6}, {"t": 2.0, "pose": "cheer"}]
    steps = sa.footfalls(beats, "sand", 10.0)
    assert [s["tag"] for s in steps] == ["step_sand"] * 4 and steps[0]["start"] == 11.0
    assert sa.find_sfx(Path("nowhere"), "step_sand") is None
    assert "step_sand" in sa.SYNTH_TAGS


def test_a_gag_sounds_like_what_it_does_when_it_does_it():
    assert [c["tag"] for c in sa.gag_cues({"kind": "tower", "at": 1}, 5.0)] == ["crash"]
    pop = sa.gag_cues({"kind": "balloon", "at": 2, "t0": 0.5}, 5.0)
    assert (pop[0]["tag"], pop[0]["start"]) == ("inflate", 5.5) and (pop[1]["tag"], pop[1]["start"]) == ("balloon_pop", 7.0)
    assert sa.gag_cues({"kind": "pie", "at": 1, "silent": True}, 0.0) == []
    assert sa.gag_cues({"kind": "rain_cloud", "at": 1}, 0.0) == []


def test_a_following_camera_is_not_heard_as_seventy_cuts():
    keys = [{"t": i / 24, "pos": [i * 0.02, 0, 1], "free": True} for i in range(72)]
    cues = sa.cues_for([{"start": 0.0, "duration": 3.0, "shot3d": {"camera": {"keys": keys}, "actors": []}}], [])
    assert not [c for c in cues if c["tag"] == "whoosh_soft"]


def test_a_voice_is_resampled_before_its_pitch_is_shaped():
    # the engines speak at 24 kHz: a pitch step that assumes 44.1 kHz played every line at nearly double speed
    from forge_servers.audio.server import _shape_chain

    chain = _shape_chain(1.0, 1.2, 0.0)
    assert chain.index("aresample=44100") < chain.index("asetrate=44100")


def test_what_is_stuck_on_a_face_turns_with_the_face():
    gag = {"kind": "prop", "on": "papa", "on_face": True, "keys": [{"t": 0, "pos": [0.0, 0.25, -0.3]}]}
    to_camera = gagplan.plan_gag(gag, frames=2, fps=24.0, head_of=_no_head)[0]["track"][0][0]
    assert to_camera == pytest.approx((0.0, -0.25, 0.9))  # 0 degrees faces the camera, which stands at -y
    turned = gagplan.plan_gag(gag, frames=2, fps=24.0, head_of=_no_head, yaw_of=lambda w, t: 90.0)[0]["track"][0]
    assert turned[0] == pytest.approx((0.25, 0.0, 0.9)) and turned[1][2] == 90.0


def test_a_set_up_frames_people_where_they_are_during_it():
    beats = {"papa": [{"t": 0.0, "to": [-0.3, 0.0], "dur": 1.0}]}
    marks = {"papa": (-2.2, 0.0), "nana": (1.1, 0.2)}
    seg = plan_setups([{"at": 2.0, "size": "medium", "subject": "papa"}], 4.0, ["papa", "nana"])[0]
    seg.t0 = 2.0  # plan_setups opens the first set-up at 0; this one comes after his run
    assert marks_during(seg, ["papa", "nana"], marks, beats)["papa"] == (-0.3, 0.0)  # not the fridge he ran away from
    mid = plan_setups([{"at": 0.0, "size": "wide", "only": ["papa"]}, {"at": 0.5, "size": "wide"}], 4.0, ["papa", "nana"])[0]
    during = marks_during(mid, ["papa", "nana"], marks, beats)
    assert "papa~end" in during and "nana" not in during  # only who it was asked to show, and only this stretch of the run


def test_a_wide_frames_the_far_point_of_an_errand_not_just_where_it_starts_and_ends():
    beats = {"mimi": [{"t": 0.2, "to": [-0.9, 0.4], "dur": 1.0}, {"t": 2.2, "to": [-0.4, 0.0], "dur": 1.0}]}
    seg = plan_setups([{"at": 0.0, "size": "wide"}], 3.5, ["mimi"])[0]
    during = marks_during(seg, ["mimi"], {"mimi": (-0.4, 0.0)}, beats)
    assert min(m[0] for m in during.values()) == pytest.approx(-0.9, abs=0.02)  # where she picks the toy up (E8 shot 5)


def test_a_drift_slides_a_little_however_far_back_the_camera_is():
    far = {"mimi": (-0.4, 0.0), "papa": (3.0, 0.0)}
    seg = plan_setups([{"at": 0.0, "size": "two_shot", "move": "drift"}], 3.0, list(far))[0]
    keys = apply_move(seg, segment_keys(seg, far, HEIGHTS, STATURES, kit=False, size=(720, 1280)), far, {}, STATURES)
    assert math.dist(keys[0]["pos"][:2], keys[-1]["pos"][:2]) <= 0.5 + 1e-6


def test_a_wide_follow_never_comes_closer_than_the_wide_itself():
    near = _keys({"at": 0.0, "size": "wide", "move": "follow", "follow": "mimi", "amount": 0.6})
    full = _keys({"at": 0.0, "size": "wide", "move": "follow", "follow": "mimi", "amount": 1.0})
    assert near[0]["pos"] == full[0]["pos"]  # a closer follow is a medium: the wide keeps the feet in the frame


def test_retakes_catch_words_the_voice_invented():
    from services.audio import takes

    assert takes.score("So close!", "so close") == 1.0
    assert takes.score("So close!", "so close chalk") < takes.GOOD
    assert takes.score("Over the snowy hill!", "over the snowy hill yo yo") < takes.GOOD
    assert takes.score("I can't reach it!", "what do you do") < 0.3
    assert not takes.judged("Woof! Woof woof!") and not takes.judged("Ha ha ha ha!")
    assert takes.judged("Mimi felt so sad.")


def test_a_take_with_a_word_a_child_must_not_hear_is_never_kept():
    from services.audio import takes

    # what whisper heard in a Turbo benchmark take of "Look! The kite is flying all by itself!" (2026-11-24)
    heard = "Fuck! The kite is flying all by itself!"
    assert not takes.clean("Look! The kite is flying all by itself!", heard)
    assert takes.score("Look! The kite is flying all by itself!", heard) == takes.UNUSABLE
    assert takes.clean("Look! The kite is flying!", "look the kite is flying")
    assert takes.clean("Shh!", "shh")


def test_the_acting_voices_sighs_and_laughs_are_not_invented_words():
    from services.audio import takes

    # Turbo's [sigh] comes out as a sigh whisper writes "Huh"; [chuckle] as a laugh
    assert takes.score("[sigh] My tower fell down. I worked so hard on it.", "Huh, my tower fell down. I worked so hard on it.") == 1.0
    assert takes.score("[chuckle] Hee hee, that tickles!", "(laughs) He-hee, that tickles.") >= takes.GOOD
    assert takes.words("[whispering] Shh.") == ["shh"]


async def test_the_best_take_never_keeps_an_unclean_take_and_falls_back_to_the_plain_voice(tmp_path, monkeypatch):
    from services.audio import takes
    from services.orchestrator import graph

    out = tmp_path / "line.wav"
    calls: list[dict] = []

    class Ctx:
        async def invoke(self, name, args, only=None):
            calls.append(args)
            out.write_bytes(b"take" + str(len(calls)).encode())
            return {"engine": "chatterbox" if "character" in args else "kokoro", "duration": 1.0, "_provider": "forge-audio"}

    monkeypatch.setattr(takes, "listen", lambda wav: "shit the kite is flying")
    res = await graph._best_take(Ctx(), {"text": "Look! The kite is flying!", "character": "mimi"}, "Look! The kite is flying!", out, None)
    assert res["engine"] == "kokoro"
    assert len(calls) == takes.MAX_TAKES + 1 and "character" not in calls[-1]
    calls.clear()
    monkeypatch.setattr(takes, "listen", lambda wav: "dick")  # even a one-word line is checked
    res = await graph._best_take(Ctx(), {"text": "Look!", "character": "mimi"}, "Look!", out, None)
    assert res["engine"] == "kokoro"
    calls.clear()
    monkeypatch.setattr(takes, "listen", lambda wav: "look")
    res = await graph._best_take(Ctx(), {"text": "Look!", "character": "mimi"}, "Look!", out, None)
    assert res["engine"] == "chatterbox" and len(calls) == 1


def test_whispers_spellings_of_the_same_word_are_not_wrong_words():
    from services.audio import takes

    # all heard on Chatterbox Turbo takes that said the line right (first-word test, 2026-11-24)
    assert takes.score("One block in!", "1 block in.") == 1.0
    assert takes.score("Whoa! It's a giant bubble!", "Woah, it's a giant bubble.") == 1.0
    assert takes.score("Shh. The baby bird is sleeping.", "Shhh, the baby bird is sleeping.") == 1.0
    assert takes.score("It's okay. Don't be scared.", "It's OK. Don't be scared.") == 1.0
    assert takes.score("Two cats!", "three cats") < 1.0  # a different number is still a different word


def test_the_music_is_already_down_when_a_line_begins():
    import numpy as np

    from services.audio.shorts_audio import KIDS_ATTACK, KIDS_DUCK_DB, SR, documentary_duck

    total = 4 * SR
    v = np.zeros(total, dtype=np.float32)
    v[2 * SR: int(2.25 * SR)] = 0.3  # a short first word, "One", at 2.0 s
    g = documentary_duck(v, total, duck_db=KIDS_DUCK_DB, attack=KIDS_ATTACK, release=0.7)
    floor = 10 ** (-KIDS_DUCK_DB / 20)
    assert g[2 * SR] < floor + 0.25 * (1 - floor)  # most of the dip is done before the word starts
    assert g[int(1.5 * SR)] == pytest.approx(1.0, abs=1e-3)  # and the music is untouched half a second before
