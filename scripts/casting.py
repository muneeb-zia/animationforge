"""Render a series' casting sheet: line-up, turnaround and expressions of every character (no app, no server).

    python scripts/casting.py config/series/mimi_and_biscuit.json --out data/casting/mimi [--only mimi,biscuit]

Uses the toy character builder through one headless Blender job, then lays the stills out with Pillow.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["FORGE_SKELETON"] = "toon"

EXPRESSIONS = ("neutral", "happy", "laugh", "excited", "shocked", "sad", "crying", "angry", "thinking", "love",
               "embarrassed", "sleepy")


def blender_exe() -> Path:
    from core.blender import find_blender

    found = find_blender()
    if found.path is None or not found.supported:
        raise SystemExit(found.reason or "Blender is not installed: python scripts/fetch_models.py")
    return Path(found.path)


def identities(bible: dict) -> list[dict]:
    """Bible characters -> the identity the builder reads (the same one the film uses)."""
    from services.render.characters import make_identity

    out = []
    for c in bible["characters"]:
        ident = make_identity(c).to_dict()
        ident["design"] = c.get("design") or {}
        out.append(ident)
    return out


def layout(files: dict[str, str], ids: list[str], out: Path, expressions: tuple[str, ...]) -> Path:
    from PIL import Image, ImageDraw

    lineup = Image.open(files["lineup"]).convert("RGB")
    cell = 150
    view_w, view_h = 240, 320
    cols = len(expressions)
    row_h = max(view_h, 2 * cell)
    page_w = max(lineup.width, 4 * view_w + cols // 2 * cell + cols % 2 * cell)
    page = Image.new("RGB", (page_w, lineup.height + len(ids) * (row_h + 34)), "white")
    page.paste(lineup, ((page_w - lineup.width) // 2, 0))
    d = ImageDraw.Draw(page)
    y = lineup.height
    for cid in ids:
        d.text((8, y + 8), cid.upper(), fill="black")
        y += 26
        x = 0
        for view in ("front", "three_quarter", "side", "back"):
            page.paste(Image.open(files[f"{cid}_{view}"]).convert("RGB").resize((view_w, view_h)), (x, y))
            x += view_w
        half = (cols + 1) // 2
        for i, e in enumerate(expressions):
            tile = Image.open(files[f"{cid}_{e}"]).convert("RGB").resize((cell, cell))
            page.paste(tile, (x + (i % half) * cell, y + (i // half) * cell))
        y += row_h + 8
    page.save(out)
    return out


def pose_sheet(files: dict[str, str], out: Path, cols: int = 9) -> Path:
    from PIL import Image, ImageDraw

    w, h = 200, 267
    names = list(files)
    rows = (len(names) + cols - 1) // cols
    page = Image.new("RGB", (cols * w, rows * (h + 18)), "white")
    d = ImageDraw.Draw(page)
    for i, name in enumerate(names):
        x, y = (i % cols) * w, (i // cols) * (h + 18)
        page.paste(Image.open(files[name]).convert("RGB").resize((w, h)), (x, y))
        d.text((x + 4, y + h + 3), name, fill="black")
    page.save(out)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bible", type=Path)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "casting")
    ap.add_argument("--only", default="")
    ap.add_argument("--expressions", default=",".join(EXPRESSIONS))
    ap.add_argument("--poses", action="store_true", help="the pose library on the first character, instead")
    ap.add_argument("--close", action="store_true", help="expressions as big face close-ups")
    a = ap.parse_args()
    from core.config import get_settings
    from services.render.face_atlas import ensure_atlases

    bible = json.loads(a.bible.read_text(encoding="utf-8"))
    library = Path(get_settings().asset_library)
    ensure_atlases(library)
    idents = identities(bible)
    if a.only:
        keep = set(a.only.split(","))
        idents = [i for i in idents if i["id"] in keep]
    expressions = tuple(a.expressions.split(","))
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    job = {"kind": "casting", "style": bible.get("style", "vinyl_toy"), "identities": idents,
           "expressions": list(expressions), "out_dir": str(out / "stills"), "close": a.close}
    if a.poses:
        from forge_blender_runtime.acting import POSES

        job["poses"] = sorted(POSES)
    job_file = out / "job.json"
    job_file.write_text(json.dumps(job, indent=1), encoding="utf-8")
    env = {**os.environ, "FORGE_SKELETON": "toon", "ASSET_LIBRARY": str(library)}
    cmd = [str(blender_exe()), "--background", "--factory-startup", "-noaudio", "--python-exit-code", "3", "--python",
           str(ROOT / "forge_blender_runtime" / "run.py"), "--", str(job_file)]
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    result = next((ln for ln in proc.stdout.splitlines() if ln.startswith("FORGE_RESULT ")), None)
    if result is None:
        print(proc.stdout[-3000:])
        print(proc.stderr[-1500:])
        raise SystemExit(f"Blender failed (exit {proc.returncode})")
    files = json.loads(result.split(" ", 1)[1])["files"]
    if a.poses:
        print(pose_sheet(files, out / "pose_sheet.png"))
        return
    print(layout(files, [i["id"] for i in idents], out / "casting_sheet.png", expressions))


if __name__ == "__main__":
    main()
