"""Install the real photographs, film and terrain listed in config/archive.json into ``assets_library``, each checked.

Usage: python scripts/fetch_archive.py [name ...] [--list]

All of it is NASA's, in the public domain. A photograph or a terrain is one download checked by sha256. A piece of film is
cut straight from the long original on the Internet Archive without re-encoding it, so an hour of film is never fetched;
it is checked by its length.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
MANIFEST = ROOT / "config" / "archive.json"
AGENT = "AnimationForge/1.0"


def load(path: Path = MANIFEST) -> list[dict[str, Any]]:
    files = json.loads(path.read_text(encoding="utf-8"))["files"]
    for f in files:
        if f["license"] != "public domain (NASA)":
            raise ValueError(f"{f['name']}: {f['license']} is not a licence this archive may hold")
        if not f.get("credit"):
            raise ValueError(f"{f['name']}: no credit line")
        if not f["url"].startswith("https://"):
            raise ValueError(f"{f['name']}: fetched over https only")
        if Path(f["name"]).is_absolute() or ".." in Path(f["name"]).parts:
            raise ValueError(f"{f['name']}: outside the library")
        if ("sha256" in f) == ("cut" in f):
            raise ValueError(f"{f['name']}: give a sha256, or a cut for a piece of film")
    return files


def cut_command(ffmpeg: str, entry: dict[str, Any], out: Path) -> list[str]:
    start, seconds = entry["cut"]
    return [ffmpeg, "-v", "error", "-user_agent", AGENT, "-ss", str(start), "-i", entry["url"], "-t", str(seconds), "-c", "copy", "-y", str(out)]


def install(entry: dict[str, Any], library: Path, http: httpx.Client | None = None) -> bool:
    """True when something was downloaded."""
    out = library / entry["name"]
    if entry.get("cut"):
        if out.is_file() and out.stat().st_size >= 0.8 * entry["size"]:
            return False
        from services.render.ffmpeg import ffmpeg_exe

        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_name(f"part_{out.name}")
        try:
            subprocess.run(cut_command(ffmpeg_exe(), entry, part), check=True, timeout=600)
            if part.stat().st_size < 0.8 * entry["size"]:
                raise ValueError(f"{entry['name']}: the film came short")
            part.replace(out)
        finally:
            part.unlink(missing_ok=True)
        return True
    if out.is_file() and hashlib.sha256(out.read_bytes()).hexdigest() == entry["sha256"]:
        return False
    client = http or httpx.Client(timeout=180, follow_redirects=True, headers={"User-Agent": AGENT})
    reply = client.get(entry["url"])
    reply.raise_for_status()
    found = hashlib.sha256(reply.content).hexdigest()
    if found != entry["sha256"]:
        raise ValueError(f"{entry['name']}: the file at the source is not the one that was checked ({found[:12]})")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(reply.content)
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("names", nargs="*")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    for f in load():
        if a.list:
            print(f"{f['name']:42s} {f['size'] / 1e6:6.1f} MB  {f['title']}")
        elif not a.names or f["name"] in a.names:
            print(f"{f['name']:42s} {'installed' if install(f, ROOT / 'assets_library') else 'already there'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
