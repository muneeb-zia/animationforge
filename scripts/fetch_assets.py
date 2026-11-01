"""Install the CC0 asset library listed in config/assets.yaml into ASSET_LIBRARY, verified.

Usage:
    python scripts/fetch_assets.py            # download url assets, ingest manual ones found in assets/inbox/
    python scripts/fetch_assets.py --list     # what exists, what is installed, what still needs a manual step

Guarantees (same as scripts/fetch_models.py)
* Licence gate: entries whose licence COMMERCIAL_MODE forbids are refused.
* Integrity: size + the publisher's md5 (when published) are checked; a sha256 written in assets.yaml (verified
  when the entry was added) is enforced; otherwise the sha256 is pinned on first install in
  config/assets.lock.json and enforced from then on. A file swapped upstream is refused, not used.
* Archives are unpacked with zip-slip / zip-bomb checks, into a staging dir first.
* ``ASSET_LIBRARY/manifest.json`` lists exactly what is installed (id, kind, path, sha256, tags, licence);
  forge-blender reads only that file.
* Installing a motion pack (re)builds the retargeted motion library (scripts/build_motion_library.py).
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Literal

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import yaml  # noqa: E402
from pydantic import BaseModel, ConfigDict  # noqa: E402

from core.config import get_settings  # noqa: E402
from forge_gateway.licensing import LicenseInfo, evaluate_license  # noqa: E402
from scripts.fetch_models import download, safe_extract, sha256_of  # noqa: E402

INBOX = _ROOT / "assets" / "inbox"
SCHEMA = "animationforge.assets/1"


class AssetSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: Literal["hdri", "character_kit", "motion_library", "animation_pack", "prop", "texture", "font", "sfx", "music"]
    source: Literal["url", "manual"]
    dest: str
    license: LicenseInfo
    tags: list[str] = []
    url: str | None = None
    md5: str | None = None
    sha256: str | None = None  # verified when the entry was written; enforced on every install
    size_bytes: int | None = None
    inbox_glob: list[str] = []
    page: str | None = None
    instructions: str | None = None
    archive: Literal["zip"] | None = None


def library() -> Path:
    return Path(get_settings().asset_library)


def config_path() -> Path:
    return Path(get_settings().config_dir) / "assets.yaml"


def lock_path() -> Path:
    return Path(get_settings().config_dir) / "assets.lock.json"


def load_specs() -> list[AssetSpec]:
    raw = yaml.safe_load(config_path().read_text(encoding="utf-8")) or {}
    return [AssetSpec.model_validate(a) for a in raw.get("assets", [])]


def _lock() -> dict[str, str]:
    return json.loads(lock_path().read_text(encoding="utf-8")) if lock_path().exists() else {}


def _pin(spec: AssetSpec, digest: str) -> bool:
    """Trust on first use, enforce afterwards. Returns False on a mismatch."""
    lock = _lock()
    if spec.id in lock:
        return lock[spec.id] == digest
    lock[spec.id] = digest
    lock_path().write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"  note    first install: pinned sha256 {digest[:16]}… in config/assets.lock.json")
    return True


def _manifest() -> dict[str, Any]:
    path = library() / "manifest.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"schema": SCHEMA, "assets": []}


def _record(spec: AssetSpec, digest: str, path: str, extra: dict[str, Any] | None = None) -> None:
    man = _manifest()
    man["assets"] = [a for a in man["assets"] if a["id"] != spec.id]
    man["assets"].append({"id": spec.id, "kind": spec.kind, "path": path, "sha256": digest, "tags": spec.tags,
                          "license": spec.license.model_dump(mode="json", by_alias=True),
                          "source": spec.url or spec.page, **(extra or {})})
    man["assets"].sort(key=lambda a: a["id"])
    library().mkdir(parents=True, exist_ok=True)
    (library() / "manifest.json").write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")


def installed(spec: AssetSpec) -> bool:
    return any(a["id"] == spec.id for a in _manifest()["assets"]) and (library() / spec.dest).exists()


def _md5(path: Path) -> str:
    h = hashlib.md5()  # noqa: S324 - compared against the publisher's md5; sha256 is our real pin
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_url(spec: AssetSpec) -> bool:
    staging = library() / ".downloads"
    staging.mkdir(parents=True, exist_ok=True)
    part = staging / f"{spec.id}.part"
    print(f"  fetch   {spec.id}  ({(spec.size_bytes or 0) / 1e6:.1f} MB)  {spec.license.spdx}")
    download(spec.url or "", part, spec.size_bytes or 0)
    if spec.size_bytes and part.stat().st_size != spec.size_bytes:
        print(f"  FAILED  {spec.id}: size {part.stat().st_size} != {spec.size_bytes}")
        part.unlink()
        return False
    if spec.md5 and _md5(part) != spec.md5:
        print(f"  FAILED  {spec.id}: md5 does not match the publisher's. NOT installed.")
        part.unlink()
        return False
    digest = sha256_of(part)
    if spec.sha256 and digest != spec.sha256:
        print(f"  FAILED  {spec.id}: sha256 {digest} differs from the one in assets.yaml. NOT installed.")
        part.unlink()
        return False
    if not _pin(spec, digest):
        print(f"  FAILED  {spec.id}: sha256 {digest} differs from the pinned one. NOT installed.")
        part.unlink()
        return False
    if spec.archive:
        files = _unpack(spec, part)
        part.unlink()
        _record(spec, digest, spec.dest, {"archive": Path(spec.url or "").name, "files": len(files),
                                          "formats": sorted({Path(f).suffix.lower() for f in files})})
        print(f"  done    {spec.id}  ({len(files)} files)")
        return True
    dest = library() / spec.dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(part), dest)
    _record(spec, digest, spec.dest)
    print(f"  done    {spec.id}")
    return True


def _unpack(spec: AssetSpec, archive: Path) -> list[str]:
    """Extract (zip-slip / zip-bomb checked) into staging, then swap into place. Returns the file list."""
    dest = library() / spec.dest
    staging = library() / ".downloads" / f"{spec.id}.unpack"
    shutil.rmtree(staging, ignore_errors=True)
    safe_extract(archive, staging, "zip")
    shutil.rmtree(dest, ignore_errors=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(staging), dest)
    return sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())


def find_inbox(spec: AssetSpec, inbox: Path = INBOX) -> Path | None:
    if not inbox.is_dir():
        return None
    for pattern in spec.inbox_glob:
        for f in sorted(inbox.iterdir()):
            if f.is_file() and fnmatch.fnmatch(f.name, pattern) and "source" not in f.name.lower():
                return f
    return None


def ingest_manual(spec: AssetSpec, inbox: Path = INBOX) -> bool | None:
    """True installed, False refused, None = waiting for the user to download it."""
    src = find_inbox(spec, inbox)
    if src is None:
        return None
    digest = sha256_of(src)
    if (spec.sha256 and digest != spec.sha256) or not _pin(spec, digest):
        print(f"  FAILED  {spec.id}: {src.name} differs from the pinned sha256. NOT installed.")
        return False
    files = _unpack(spec, src)
    _record(spec, digest, spec.dest, {"archive": src.name, "files": len(files),
                                      "formats": sorted({Path(f).suffix.lower() for f in files})})
    print(f"  done    {spec.id}  ({len(files)} files from {src.name})")
    return True


def build_motion_library() -> int:
    """Retarget the installed motion packs into the clip library (needs Blender; skipped with a note if absent)."""
    from scripts.build_motion_library import main as build

    return build([])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)
    specs = load_specs()
    if args.list:
        for s in specs:
            state = "installed" if installed(s) else ("in inbox " if s.source == "manual" and find_inbox(s)
                                                      else "missing  ")
            print(f"{state}  {s.id:48} {s.kind:15} {s.source:6} {s.license.spdx}")
        return 0
    commercial = get_settings().commercial_mode
    print(f"Asset library: {library()}  (COMMERCIAL_MODE={commercial})")
    ok = True
    waiting = []
    for s in specs:
        decision = evaluate_license(s.license, commercial_mode=commercial)
        if not decision.allowed:
            print(f"  REFUSED {s.id}: {decision.reason}")
            ok = False
            continue
        if installed(s):
            print(f"  ok      {s.id} (already installed)")
            continue
        if s.source == "url":
            ok = fetch_url(s) and ok
        else:
            res = ingest_manual(s)
            if res is None:
                waiting.append(s)
            else:
                ok = res and ok
    for s in waiting:
        print(f"  manual  {s.id}: not in {INBOX} yet (optional).\n          {s.instructions}")
    if any(s.kind == "motion_library" and installed(s) for s in specs):
        build_motion_library()  # checks its own fingerprint: a no-op when nothing changed
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
