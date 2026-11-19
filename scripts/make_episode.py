"""One command from a series episode to a finished film: storyboard -> gates -> MP4 + contact sheet + QC report.

    python scripts/make_episode.py config/series/episodes/e01_the_red_ball.json [more episodes ...] [--out ../episodes]

Each film goes through the whole pipeline (every forge-* MCP server), so a batch is just a list of files. It uses its
own app instance on --port with the toy characters and its own data folder, and never touches an app already running
on the usual port. Stills, gates and revisions stay available afterwards through ``scripts/director.py``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "toon"
os.environ.update({"FORGE_SKELETON": "toon", "STORY_MODE": "director", "DATA_DIR": str(DATA), "PYTHONUTF8": "1", "MAX_DURATION_SECONDS": "600",
                   "OBJECT_LIBRARY": "false"})  # toy sets use built-in props: realistic models clash with the style
sys.path.insert(0, str(ROOT))


def _healthy(port: int) -> bool:
    import httpx

    try:
        return httpx.get(f"http://127.0.0.1:{port}/health", timeout=4).status_code == 200
    except httpx.HTTPError:
        return False


def ensure_app(port: int) -> subprocess.Popen[bytes] | None:
    """Start the app on *port* unless it is already there. Returns the process we started, if any."""
    if _healthy(port):
        return None
    proc = subprocess.Popen([sys.executable, "-m", "apps.api.main"], cwd=ROOT, env={**os.environ, "API_PORT": str(port)},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(90):
        if _healthy(port):
            return proc
        time.sleep(2)
    proc.terminate()
    raise SystemExit(f"the app did not start on port {port}")


def contact_sheet(video: Path, dest: Path, every: float = 1.0) -> Path:
    import imageio_ffmpeg

    from services.audio.shorts_audio import media_seconds

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    rows = math.ceil(media_seconds(video, ff) / every / 9) or 1
    subprocess.run([ff, "-loglevel", "error", "-y", "-i", str(video), "-vf",
                    f"fps=1/{every},scale=216:-1,tile=9x{rows}", "-frames:v", "1", str(dest)], check=True)
    return dest


def contact_gate(episode: Path) -> list[str]:
    """Measure the finished motion before spending a render on it: what passes through what, on any frame."""
    from scripts import rehearse

    specs, context = rehearse.specs_of(episode)
    scenes = {spec["id"]: shot.get("scene_id") for spec, shot in zip(specs, context["storyboard"]["shots"], strict=False)}
    bad, _notes = rehearse.check([rehearse.plan_motion(s) for s in specs], scenes)  # contact, and continuity within a scene
    return bad


def make(api: Any, episode: Path, out_dir: Path, *, force: bool = False) -> dict[str, Any]:
    from scripts.director import files_dir, review_file
    from services.story.series import expand_episode

    problems = contact_gate(episode)
    for line in problems:
        print("  contact:", line, flush=True)
    if problems and not force:
        raise SystemExit(f"{episode.name}: {len(problems)} contact problems. Fix the blocking, or --force to render anyway.")
    raw = json.loads(episode.read_text(encoding="utf-8"))
    story = expand_episode(raw)
    seconds = sum(float(sh.get("duration") or 3) for sh in story["shots"])
    title = str(story.get("title") or episode.stem)
    brief = str(story.get("logline") or title)
    t0 = time.time()
    r = api.c.post(api.base, json={"name": title, "brief": brief, "duration_seconds": seconds, "format": "9:16",
                                   "style": "vinyl_toy"})
    r.raise_for_status()
    pid = r.json()["id"]
    api.post(f"/{pid}/generate", {"quality": "final", "auto_approve": False})
    status = api.wait(pid)
    _, notes = review_file(episode, seconds, brief)
    r = api.c.put(f"{api.base}/{pid}/storyboard", json=story)
    if r.status_code >= 400:
        raise SystemExit(f"storyboard rejected: {r.status_code} {r.text[:400]}")
    for gate in ("story", "characters", "scenes", "preview"):
        status = api.status(pid)
        if status.get("awaiting") != gate:
            status = api.wait(pid)
        if status.get("run_state") == "failed":
            raise SystemExit(f"failed before {gate}: {status.get('error')}")
        api.post(f"/{pid}/artifacts/{gate}/approve")
        status = api.wait(pid)
    if status.get("run_state") != "completed":
        raise SystemExit(f"{title} did not finish: {status.get('run_state')} {status.get('error')}")
    root = files_dir(pid)
    video = root / status["final_output"]["video"]
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = episode.stem
    final = out_dir / f"{slug}.mp4"
    shutil.copyfile(video, final)
    sheet = contact_sheet(final, out_dir / f"{slug}_contact_sheet.jpg")
    credits_file = next(iter(sorted(video.parent.glob("*LICENSES*.json"))), None)
    if credits_file:
        shutil.copyfile(credits_file, out_dir / f"{slug}_licenses.json")
    report = {"project": pid, "film": str(final), "sheet": str(sheet), "minutes": round((time.time() - t0) / 60, 1),
              "qc": (status["final_output"].get("qc") or {}).get("status"), "story_notes": notes, "contact_problems": problems,
              "warnings": status.get("warnings") or []}
    (out_dir / f"{slug}_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episodes", type=Path, nargs="+")
    ap.add_argument("--port", type=int, default=8010)
    ap.add_argument("--out", type=Path, default=ROOT.parent / "episodes")
    ap.add_argument("--force", action="store_true", help="render even if the contact check finds a body passing through a body")
    a = ap.parse_args()
    from scripts.director import Api

    started = ensure_app(a.port)
    try:
        api = Api(f"http://127.0.0.1:{a.port}")
        for episode in a.episodes:
            report = make(api, episode.resolve(), a.out.resolve(), force=a.force)
            print(json.dumps(report, indent=2), flush=True)
    finally:
        if started is not None:
            started.terminate()


if __name__ == "__main__":
    main()
