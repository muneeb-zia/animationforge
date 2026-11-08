"""Director mode: a person (or Claude in a coding session) directs a film through the pipeline, gate by gate.

The user gives a brief; the director writes the storyboard (``services.story.director`` is the brief it follows),
checks it with the story review, puts it in at the story gate, looks at every gate's pictures, plans and stills
single shots straight from the MCP servers, and approves or rejects with notes. Nothing here calls a paid API: the
director is whoever runs the commands.

    python scripts/director.py new "brief text" --seconds 30 [--name "Title"] [--format 9:16]  # to the story gate
    python scripts/director.py check story.json --seconds 30 [--brief "..."]   # coerce + story review, offline
    python scripts/director.py story <pid> story.json                          # check, put in, approve, run on
    python scripts/director.py look <pid> [characters|scenes|preview|final]    # contact sheet of what is there
    python scripts/director.py stills <pid> 3,4 [--at 0.2,0.8]                 # forge-motion plan + forge-blender stills
    python scripts/director.py select <pid> <character> <variant>              # pick a character option
    python scripts/director.py approve <pid> | reject <pid> "notes" | wait <pid> | status <pid>

Needs the app running (run.bat) at --api (default http://127.0.0.1:8000). Sheets go to data/director/<pid>/.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

GATES = ("story", "characters", "scenes", "preview")


class Api:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/") + "/api/v1/projects"
        self.c = httpx.Client(timeout=120)

    def status(self, pid: str) -> dict[str, Any]:
        r = self.c.get(f"{self.base}/{pid}/status")
        r.raise_for_status()
        return r.json()

    def post(self, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        r = self.c.post(f"{self.base}{path}", json=body or {})
        if r.status_code >= 400:
            raise SystemExit(f"{path}: {r.status_code} {r.text[:400]}")
        return r.json() if r.content else {}

    def wait(self, pid: str, *, quiet: bool = False) -> dict[str, Any]:
        """Until the project waits on a gate, completes or fails; prints each change of step."""
        last, t0 = None, time.time()
        while True:
            s = self.status(pid)
            step = (s.get("step_label"), s.get("run_state"), s.get("awaiting"))
            if step != last and not quiet:
                print(f"{time.time() - t0:6.0f}s  {step[0]}  [{step[1]}{', gate: ' + step[2] if step[2] else ''}]",
                      flush=True)
                last = step
            if s.get("run_state") in ("completed", "failed") or s.get("awaiting"):
                return s
            time.sleep(4)


def files_dir(pid: str) -> Path:
    from core.config import get_settings

    return Path(get_settings().data_dir) / "projects" / pid


def out_dir(pid: str) -> Path:
    d = ROOT / "data" / "director" / pid
    d.mkdir(parents=True, exist_ok=True)
    return d


def summary(s: dict[str, Any]) -> None:
    print(f"project {s['project_id']}  {s.get('project_status')}  run={s.get('run_state')}  "
          f"gate={s.get('awaiting')}")
    for w in s.get("warnings") or []:
        print("  warning:", w)
    if s.get("error"):
        print("  error:", s["error"])
    fo = s.get("final_output") or {}
    if fo.get("video"):
        print("  video:", files_dir(s["project_id"]) / fo["video"], " qc:", (fo.get("qc") or {}).get("status"))


def review_file(path: Path, seconds: float, brief: str = "") -> tuple[dict[str, Any], list[str]]:
    from services.story.craft import review
    from services.story.schemas import coerce_storyboard
    from services.story.series import expand_episode

    raw = expand_episode(json.loads(path.read_text(encoding="utf-8")))
    raw = raw.get("storyboard", raw)
    sb = coerce_storyboard(raw, duration=seconds, brief_text=brief, require_dialogue=False)
    notes = review(raw, sb, duration=seconds)
    print(f"{len(sb.shots)} shots, {sum(sh.duration for sh in sb.shots):.1f} s; framing: "
          + ", ".join(f"{sh.shot or 'classic'}{'/' + sh.subject if sh.subject else ''}" for sh in sb.shots))
    print("story review:", "ready to shoot" if not notes else "")
    for n in notes:
        print("  -", n)
    return raw, notes


def sheet(images: list[Path], dest: Path, cols: int = 3, width: int = 640) -> Path:
    from PIL import Image

    tiles = [Image.open(p).convert("RGB") for p in images if p.exists()]
    if not tiles:
        raise SystemExit("nothing to look at yet")
    tiles = [t.resize((width, round(t.height * width / t.width))) for t in tiles]
    h = max(t.height for t in tiles)
    rows = (len(tiles) + cols - 1) // cols
    out = Image.new("RGB", (cols * width, rows * h), "white")
    for i, t in enumerate(tiles):
        out.paste(t, ((i % cols) * width, (i // cols) * h))
    out.save(dest)
    return dest


def video_frames(video: Path, dest: Path, every: float) -> Path:
    import imageio_ffmpeg

    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-i", str(video), "-vf",
                    f"fps=1/{every},scale=480:-1,tile=4x6", "-frames:v", "1", str(dest)], check=True)
    return dest


def look(api: Api, pid: str, what: str | None) -> None:
    s = api.status(pid)
    what = what or s.get("awaiting") or ("final" if (s.get("final_output") or {}).get("video") else "preview")
    root, dest = files_dir(pid), out_dir(pid) / f"{what}.png"
    if what == "characters":
        imgs = [root / c[k] for c in s.get("characters") or [] for k in ("concept_image", "expression_image")
                if c.get(k)]
        print(sheet(imgs, dest, cols=2))
        for c in s.get("characters") or []:
            print(f"  {c['id']}: selected {c.get('selected')} of {len(c.get('variants') or [])} "
                  f"({c.get('concept_source')})")
    elif what == "scenes":
        print(sheet([root / sc["concept_image"] for sc in s.get("scenes") or [] if sc.get("concept_image")], dest))
    elif what in ("preview", "final"):
        art = (s.get("artifacts") or {}).get("preview") if what == "preview" else (s.get("final_output") or {}).get(
            "video")
        if not art:
            raise SystemExit(f"no {what} video yet")
        print(video_frames(root / art, dest, 0.5 if what == "preview" else 1.0))
        if what == "preview":
            for sh in (s.get("motion") or {}).get("shots") or []:
                bad = [q for q in sh.get("foot_qc") or [] if not q.get("pass")]
                if bad:
                    print(f"  foot QC {sh['shot']}: " + ", ".join(f"{q['character']} {q['action']}" for q in bad))
            for o in (s.get("previs") or {}).get("overlaps") or []:
                print("  overlap:", o)
    else:
        raise SystemExit(f"look at what? {what}")


async def stills(api: Api, pid: str, shots: list[int], at: list[float]) -> None:
    """Plan the chosen shots with forge-motion and render stills with forge-blender, from the project's own story,
    timeline and locked characters, with the code as it is now (so a camera or motion fix can be checked in seconds
    instead of a full render)."""
    from forge_gateway.manifest import default_variables, load_manifests
    from forge_gateway.mcp_provider import ManifestProvider
    from services.ir.compile3d import build_ir, shot_specs

    s = api.status(pid)
    root = files_dir(pid)
    tl_path = (s.get("artifacts") or {}).get("timeline")
    if not tl_path:
        raise SystemExit("no timeline yet: stills work from the preview gate on")
    tl = json.loads((root / tl_path).read_text(encoding="utf-8"))
    ir = build_ir(s["story"], tl, project_id=pid, brief=s.get("brief") or {})
    ids = {c["id"]: c["identity"] for c in s.get("characters") or []}
    specs = shot_specs(ir, tl, ids, project_dir=root)
    work = out_dir(pid)
    ms = {m.name: m for m in load_manifests(variables={**default_variables(), "DATA_DIR": str(work / "data")})}
    blender, motion = ManifestProvider(ms["forge-blender"]), ManifestProvider(ms["forge-motion"])
    images: list[Path] = []
    size = [360, 640] if (s.get("brief") or {}).get("format") == "9:16" else [640, 360]
    try:
        for n in shots:
            planned = await motion.invoke("motion.plan", {"shot3d": specs[n - 1]})
            spec = planned["shot3d"]
            qc = [f"{q['character']} {q['action']} {'ok' if q['pass'] else 'FOOT SLIDE'}" for q in planned["qc"]]
            print(f"shot {n}: {spec['duration_s']} s, camera {spec['camera'].get('rig')} "
                  f"{spec['camera'].get('lens_mm')} mm frame={spec['camera'].get('frame')}; " + "; ".join(qc))
            for f in at:
                img = work / "data" / "projects" / "p" / f"shot{n}_{f}.png"
                img.parent.mkdir(parents=True, exist_ok=True)
                await blender.invoke("shot.still", {"shot3d": spec, "t_local": round(spec["duration_s"] * f, 2),
                                                    "out_path": str(img), "resolution": size})
                images.append(img)
    finally:
        await blender.aclose()
        await motion.aclose()
    print(sheet(images, work / f"stills_{'-'.join(map(str, shots))}.png", cols=len(at)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new")
    p.add_argument("brief")
    p.add_argument("--seconds", type=float, default=30)
    p.add_argument("--name", default="")
    p.add_argument("--style", default="")
    p.add_argument("--format", default="16:9", choices=("16:9", "9:16", "1:1"), help="9:16 = a kids' Short")
    p = sub.add_parser("check")
    p.add_argument("file", type=Path)
    p.add_argument("--seconds", type=float, default=30)
    p.add_argument("--brief", default="")
    p = sub.add_parser("story")
    p.add_argument("pid")
    p.add_argument("file", type=Path)
    p = sub.add_parser("look")
    p.add_argument("pid")
    p.add_argument("what", nargs="?")
    p = sub.add_parser("stills")
    p.add_argument("pid")
    p.add_argument("shots")
    p.add_argument("--at", default="0.15,0.5,0.85")
    p = sub.add_parser("select")
    p.add_argument("pid")
    p.add_argument("character")
    p.add_argument("variant", type=int)
    for name in ("approve", "wait", "status"):
        sub.add_parser(name).add_argument("pid")
    p = sub.add_parser("reject")
    p.add_argument("pid")
    p.add_argument("notes")
    a = ap.parse_args()
    api = Api(a.api)

    if a.cmd == "new":
        name = a.name or a.brief.split(".")[0][:60]
        body = {"name": name, "brief": a.brief, "duration_seconds": a.seconds, "format": a.format}
        if a.style:
            body["style"] = a.style
        r = api.c.post(f"{api.base}", json=body)
        r.raise_for_status()
        pid = r.json()["id"]
        print("project", pid)
        api.post(f"/{pid}/generate", {"quality": "final", "auto_approve": False})
        summary(api.wait(pid))
    elif a.cmd == "check":
        review_file(a.file, a.seconds, a.brief)
    elif a.cmd == "story":
        s = api.status(a.pid)
        if s.get("awaiting") != "story":
            raise SystemExit(f"not at the story gate (gate: {s.get('awaiting')})")
        b = s.get("brief") or {}
        review_file(a.file, float(b.get("duration_seconds") or 30), str(b.get("brief") or ""))
        from services.story.series import expand_episode

        raw = expand_episode(json.loads(a.file.read_text(encoding="utf-8")))
        r = api.c.put(f"{api.base}/{a.pid}/storyboard", json=raw.get("storyboard", raw))
        if r.status_code >= 400:
            raise SystemExit(f"storyboard rejected: {r.status_code} {r.text[:400]}")
        api.post(f"/{a.pid}/artifacts/story/approve")
        summary(api.wait(a.pid))
    elif a.cmd == "look":
        look(api, a.pid, a.what)
    elif a.cmd == "stills":
        asyncio.run(stills(api, a.pid, [int(x) for x in a.shots.split(",")], [float(x) for x in a.at.split(",")]))
    elif a.cmd == "select":
        api.post(f"/{a.pid}/characters/{a.character}/select", {"variant": a.variant})
        print("selected")
    elif a.cmd == "approve":
        gate = api.status(a.pid).get("awaiting")
        if gate not in GATES:
            raise SystemExit(f"nothing to approve (gate: {gate})")
        api.post(f"/{a.pid}/artifacts/{gate}/approve")
        summary(api.wait(a.pid))
    elif a.cmd == "reject":
        gate = api.status(a.pid).get("awaiting")
        api.post(f"/{a.pid}/artifacts/{gate}/reject", {"feedback": a.notes})
        summary(api.wait(a.pid))
    elif a.cmd == "wait":
        summary(api.wait(a.pid))
    else:
        summary(api.status(a.pid))


if __name__ == "__main__":
    main()
