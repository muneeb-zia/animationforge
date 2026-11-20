"""One command from a series episode to a finished film, as an ``episode`` job of the product's API.

    python scripts/make_episode.py config/series/episodes/e01_the_red_ball.json [more episodes ...] [--out ../episodes]

The job does the whole film on the server (services/orchestrator/episode_steps.py): the storyboard from the episode, the
dress rehearsal that refuses a body through a body before anything renders, every forge-* MCP server, the contact sheet.
This script only starts an app if none is running on --port (its own data folder, the toon cast), approves each gate as it
comes, and copies the film, its contact sheet, licences and a report to --out. It never touches an app already running
on the usual port. The same job can be made and reviewed from the web app instead: Type "Kids' series episode".
"""

from __future__ import annotations

import argparse
import json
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
                   "OBJECT_LIBRARY": "false"})
sys.path.insert(0, str(ROOT))

GATES = ("story", "characters", "scenes", "preview")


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
    """A frame a second, nine to a row (scripts/make_car_clip.py; an episode job makes its own on the server)."""
    import math

    import imageio_ffmpeg

    from services.audio.shorts_audio import media_seconds

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    rows = math.ceil(media_seconds(video, ff) / every / 9) or 1
    subprocess.run([ff, "-loglevel", "error", "-y", "-i", str(video), "-vf",
                    f"fps=1/{every},scale=216:-1,tile=9x{rows}", "-frames:v", "1", str(dest)], check=True)
    return dest


def run_job(api: Any, body: dict[str, Any], gates: tuple[str, ...], resolution: str = "1920x1080") -> tuple[str, dict[str, Any]]:
    """Create the project, start it, approve each gate as the job reaches it; the finished project's status."""
    r = api.c.post(api.base, json=body)
    if r.status_code >= 400:
        raise SystemExit(f"the project was refused: {r.status_code} {r.text[:600]}")
    pid = r.json()["id"]
    api.post(f"/{pid}/generate", {"quality": "final", "auto_approve": False, "resolution": resolution})  # 1080 x 1920: what YouTube shows best
    while True:
        status = api.wait(pid)
        if status.get("run_state") == "failed":
            raise SystemExit(f"{body['name']} failed: {status.get('error')}")
        gate = status.get("awaiting")
        if not gate:
            break
        if gate not in gates:
            raise SystemExit(f"{body['name']} waits at an unexpected gate: {gate}")
        api.post(f"/{pid}/artifacts/{gate}/approve")
    if status.get("run_state") != "completed":
        raise SystemExit(f"{body['name']} did not finish: {status.get('run_state')} {status.get('error')}")
    return pid, status


def make(api: Any, episode: Path, out_dir: Path, *, force: bool = False) -> dict[str, Any]:
    from scripts.director import files_dir
    from services.story.series import expand_episode

    raw = json.loads(episode.read_text(encoding="utf-8"))
    title = str(expand_episode(json.loads(json.dumps(raw))).get("title") or episode.stem)
    t0 = time.time()
    pid, status = run_job(api, {"name": title, "kind": "episode", "episode": raw, "force": force}, GATES)
    root, made = files_dir(pid), status["final_output"]
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = episode.stem
    final = out_dir / f"{slug}.mp4"
    shutil.copyfile(root / made["video"], final)
    copied = {"sheet": (made.get("contact_sheet"), f"{slug}_contact_sheet.jpg"), "licenses": (made.get("licenses"), f"{slug}_licenses.json"),
              "rehearsal": (made.get("contact_report"), f"{slug}_rehearsal.json")}
    paths = {}
    for key, (rel, name) in copied.items():
        if rel:
            shutil.copyfile(root / rel, out_dir / name)
            paths[key] = str(out_dir / name)
    report = {"project": pid, "film": str(final), **paths, "minutes": round((time.time() - t0) / 60, 1),
              "qc": (made.get("qc") or {}).get("status"), "warnings": status.get("warnings") or []}
    (out_dir / f"{slug}_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episodes", type=Path, nargs="+")
    ap.add_argument("--port", type=int, default=8010)
    ap.add_argument("--out", type=Path, default=ROOT.parent / "episodes")
    ap.add_argument("--force", action="store_true", help="render even if the dress rehearsal finds a body passing through a body")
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
