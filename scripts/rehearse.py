"""A dress rehearsal: check a film's contact and framing on every frame, and look at any moment, before spending a render on it.

    python scripts/rehearse.py config/series/episodes/e05.json                       the checks only (seconds)
    python scripts/rehearse.py e05.json --stills "3:0.5,1.2;7:2.0" --out data/rehearse   and stills of those moments

No voices and no app are needed: lines are timed from their length, and everything else is the code the final render runs
(``contactplan``, ``gagplan``, the same shot specs). Exit status 1 when a body passes through another body.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
os.environ.update({"FORGE_SKELETON": "toon", "PYTHONUTF8": "1"})
sys.path.insert(0, str(ROOT))

FPS = 24


def specs_of(episode: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    from services.ir.compile3d import build_ir, shot_specs
    from services.render.characters import make_identity
    from services.shot import build_timeline
    from services.story.schemas import coerce_storyboard
    from services.story.series import expand_episode

    raw = expand_episode(json.loads(episode.read_text(encoding="utf-8")))
    raw = raw.get("storyboard", raw)
    seconds = sum(float(s.get("duration") or 3) for s in raw["shots"])
    sb = coerce_storyboard(raw, duration=seconds, brief_text=str(raw.get("logline", "")), require_dialogue=False)
    by_id = {c["id"]: c for c in raw["characters"]}
    identities = {}
    for c in sb.characters:
        ident = make_identity(c.model_dump()).to_dict()
        ident["design"] = by_id.get(c.id, {}).get("design") or c.model_dump().get("design") or {}
        identities[c.id] = ident
    tl = build_timeline(sb, identities, width=720, height=1280, fps=FPS)
    from services.ir.compile3d import STYLES_3D

    look = sb.style_guide.style if sb.style_guide.style in STYLES_3D else "vinyl_toy"  # a series' own look, as episodes do
    ir = build_ir(sb.model_dump(mode="json"), tl, project_id="rehearse", brief={"format": "9:16", "style": look})
    return shot_specs(ir, tl, identities), {"timeline": tl, "storyboard": raw}


def refused(spec: dict[str, Any]) -> str | None:
    """Why the renderer would refuse this shot, or None. Regression (Ready or Not!, 6 Dec): ``"gait": "run"`` failed the
    real render's schema, while the rehearsal only printed it as "no motion library" and passed the film."""
    from pydantic import ValidationError

    from forge_servers.blender.schemas import ShotSpec

    try:
        ShotSpec.model_validate(spec)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        return (f"{spec.get('id', 'a shot')}: the renderer refuses this shot ({where}: {first['msg']}"
                f"{f'; {exc.error_count()} errors' if exc.error_count() > 1 else ''})")
    return None


def plan_motion(spec: dict[str, Any]) -> dict[str, Any]:
    """The clips underneath the acting, as forge-motion plans them for the real render."""
    try:
        from forge_servers.blender.schemas import ShotSpec
        from forge_servers.motion.server import get_library
        from services.motion import planner

        planned, _rows = planner.plan_shot(ShotSpec.model_validate(spec).runtime(), get_library())
        return ShotSpec.model_validate(planned).runtime()
    except Exception as exc:  # the checks still mean something on the plain idle body
        print(f"  (no motion library: {type(exc).__name__}: {str(exc)[:200]})")
        return spec


def check(specs: list[dict[str, Any]], scenes: dict[str, str] | None = None) -> tuple[list[str], list[str]]:
    from forge_blender_runtime import gagplan, touch
    from forge_blender_runtime.contactplan import planners, touch_plan

    bad: list[str] = []
    notes: list[str] = []
    cuts: list[dict[str, Any]] = []
    for spec in specs:
        frames = max(1, int(round(float(spec["duration_s"]) * FPS)))
        poses, report = touch_plan(spec, FPS, frames)
        bodies = {c: touch.body_of(spec["characters"][c]) for c in poses}
        solids: dict[str, list[Any]] = {}
        through = {p["name"]: p["through"] for p in [] }
        pieces, _ = gagplan.plan_all(spec.get("gags") or [], frames=frames, fps=FPS, **planners(poses, bodies, FPS))
        through = {p["name"]: p["through"] for p in pieces if p.get("through")}
        for p in pieces:
            if p["shape"] in ("balloon_bare", "pip"):
                r = float(p["size"]) * (0.6 if p["shape"] == "pip" else 1.0)
                solids[p["name"]] = [(s[0], r * max(s[2])) if s[2] != (0.0, 0.0, 0.0) else None for s in p["track"]]
        allowed = [tuple(pair) for a in spec.get("actors", []) for b in (a.get("acting") or []) for pair in b.get("touching", [])]
        bad += touch.check_contact(poses, bodies, fps=FPS, shot=spec["id"], solids=solids, allowed=allowed, through=through)
        notes += [f"{spec['id']}: {line}" for line in report.unreached]
        if report.cleared_frames:
            notes.append(f"{spec['id']}: arms cleared of bodies: {report.cleared_frames}")
        bad += [f"{spec['id']}: {n}" for n in ground_contact(poses, bodies)]
        bad += [f"{spec['id']}: {n}" for n in held_bends(poses)]
        cast = [c for c in poses if c in spec.get("characters", {}) and poses[c]]
        keys = (spec.get("camera") or {}).get("keys") or []
        cuts.append({"id": spec["id"], "scene": (scenes or {}).get(spec["id"]), "start": {c: poses[c][0].location for c in cast},
                     "end": {c: poses[c][-1].location for c in cast}, "cam_first": keys[0] if keys else None,
                     "cam_last": keys[-1] if keys else None})
    from services.story.continuity import check as continuity

    bad += [f"continuity: {n}" for n in continuity(cuts)]  # a body that jumps or swaps sides across a cut is a flaw
    return bad, notes


BEND_LIMIT = 45.0    # degrees of forward bend in the spine...
BEND_HOLD = 1.5      # ...held this long is a fault: picking a toy up bends past it for at most 0.6 s (E8, E9), while
                     # the reach bug of 2026-11-15 held Mimi at about 70 degrees for a whole shot


def held_bends(poses: dict[str, list[Any]]) -> list[str]:
    """A body folded over for too long: an arm chasing a point it cannot reach bent the chest, and kept it bent."""
    out: list[str] = []
    for cid, track in poses.items():
        run, worst, at, peak = 0, 0, 0, 0.0
        for f, pose in enumerate(track):
            bend = float(pose.joints.get("spine", (0.0, 0.0, 0.0))[0])
            run = run + 1 if bend > BEND_LIMIT else 0
            if run > worst:
                worst, at = run, f - run + 1
            peak = max(peak, bend if run else 0.0)
        if worst / FPS > BEND_HOLD:
            out.append(f"{cid} stays bent over ({peak:.0f} degrees) for {worst / FPS:.1f} s from {at / FPS:.2f} s: a reach that cannot be made?")
    return out


FLOAT_LIMIT = 0.015  # m: a sole further above the floor than this, on a frame the body should stand on it, is floating
SINK_LIMIT = 0.008   # m: a sole further below the floor than this is in it


def ground_contact(poses: dict[str, list[Any]], bodies: dict[str, Any]) -> list[str]:
    """Feet on the floor, measured on every frame: when nobody is hopping, tumbling or being lifted, the lowest point of
    the shoes must touch the floor. Returns one line per character that floats or sinks, with how far and when."""
    from forge_blender_runtime.footlock import _contacts_world

    out: list[str] = []
    for cid, track in poses.items():
        if cid not in bodies or not track:
            continue
        ground = min(p.location[2] for p in track)  # where this character's floor is in this shot
        floats, sinks = [], []
        for f, pose in enumerate(track):
            low = min(pt[2] for foot in _contacts_world(pose, bodies[cid].scale).values() for pt in foot.values()) - ground
            sinks.append((low, f))
            if pose.location[2] - ground < 0.003 and not pose.pitch:  # standing, walking, squatting: not in the air
                floats.append((low, f))
        worst_float = max(floats, default=(0.0, 0))
        worst_sink = min(sinks, default=(0.0, 0))
        if worst_float[0] > FLOAT_LIMIT:
            out.append(f"{cid}'s feet float {worst_float[0] * 100:.1f} cm above the floor at {worst_float[1] / FPS:.2f} s")
        if -worst_sink[0] > SINK_LIMIT:
            out.append(f"{cid}'s feet sink {-worst_sink[0] * 100:.1f} cm into the floor at {worst_sink[1] / FPS:.2f} s")
    return out


def stills(specs: list[dict[str, Any]], wanted: str, out: Path, width: int, quality: str) -> list[Path]:
    from core.blender import find_blender
    from core.config import get_settings
    from forge_servers.blender import assets
    from services.render.face_atlas import ensure_atlases

    library = Path(get_settings().asset_library)
    ensure_atlases(library)
    blender = find_blender().path
    run = ROOT / "forge_blender_runtime" / "run.py"
    env = {**os.environ, "ASSET_LIBRARY": str(library), "FORGE_SKELETON": "toon", "PYTHONPATH": str(ROOT)}
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    done: list[Path] = []
    for part in wanted.split(";"):
        shot_no, _, times = part.partition(":")
        spec = specs[int(shot_no) - 1]
        paths = [(float(t), str(out / f"s{int(shot_no):02d}_{float(t):05.2f}.png")) for t in times.split(",")]
        if spec.get("environment", {}).get("set"):  # as the real render does: without this a room has no furniture
            assets.resolve_set(spec["environment"]["set"])
        with tempfile.TemporaryDirectory() as td:
            job = {"kind": "shot", "shot": spec, "resolution": [width, width * 16 // 9], "fps": FPS, "quality": quality, "still_times": paths}
            path = Path(td) / "job.json"
            path.write_text(json.dumps(job), encoding="utf-8")
            r = subprocess.run([str(blender), "--background", "--factory-startup", "-noaudio", "--python-exit-code", "3", "--python", str(run), "--", str(path)],
                               capture_output=True, text=True, env=env, encoding="utf-8", errors="replace")
        for line in (r.stdout or "").splitlines():
            if "[forge]" in line or "Error" in line or "Traceback" in line:
                print(line)
        if r.returncode:
            print((r.stdout or "")[-2500:], (r.stderr or "")[-800:])
            raise SystemExit(f"shot {shot_no}: Blender failed")
        done += [Path(p) for _, p in paths]
        print(f"shot {shot_no}: {len(paths)} stills", flush=True)
    return done


def sheet(images: list[Path], dest: Path, cols: int) -> Path:
    from PIL import Image, ImageDraw

    tiles = []
    for p in images:
        im = Image.open(p).convert("RGB")
        ImageDraw.Draw(im).text((6, 6), p.stem, fill=(255, 255, 0))
        tiles.append(im)
    w, h = tiles[0].size
    rows = (len(tiles) + cols - 1) // cols
    board = Image.new("RGB", (w * cols, h * rows))
    for i, im in enumerate(tiles):
        board.paste(im, ((i % cols) * w, (i // cols) * h))
    board.save(dest, quality=90)
    return dest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode", type=Path)
    ap.add_argument("--stills", default="")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "rehearse")
    ap.add_argument("--width", type=int, default=360)
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--quality", default="final")
    ap.add_argument("--no-check", action="store_true")
    ap.add_argument("--shots", default="", help="only check these shots, for example 6,7")
    a = ap.parse_args()
    specs, context = specs_of(a.episode)
    scenes = {spec["id"]: shot.get("scene_id") for spec, shot in zip(specs, context["storyboard"]["shots"], strict=False)}  # for continuity
    print(f"{len(specs)} shots, {sum(float(s['duration_s']) for s in specs):.1f} s")
    from services.ir.focus import focus_notes

    for note in focus_notes(context["storyboard"]["shots"]):
        print("  focus:", note)
    refusals = [r for r in map(refused, specs) if r]
    specs = [plan_motion(s) for s in specs]
    bad: list[str] = list(refusals)
    if not a.no_check:
        wanted = [int(n) for n in a.shots.split(",") if n]
        found, notes = check([s for i, s in enumerate(specs) if not wanted or i + 1 in wanted], scenes)
        bad += found
        for n in notes:
            print("  note:", n)
        print("contact:", "clean" if not bad else f"{len(bad)} problems")
    for b in bad:
        print("  X", b)
    if a.stills:
        images = stills(specs, a.stills, a.out, a.width, a.quality)
        print(sheet(images, a.out.resolve() / "sheet.jpg", a.cols))
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
