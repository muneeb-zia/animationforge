"""Download weights/binaries listed in config/models.yaml into MODELS_DIR, verified.

Usage:
    python scripts/fetch_models.py --list            # what exists, what is installed
    python scripts/fetch_models.py                   # fetch everything for this platform
    python scripts/fetch_models.py --only kokoro-v1.0-int8 kokoro-voices-v1.0
    python scripts/fetch_models.py --check           # re-verify installed files against their hashes

Guarantees
* Licence gate: an entry whose licence the current COMMERCIAL_MODE forbids is refused (architecture §3).
* Integrity: size and sha256 must match the manifest. Downloads land in a temp file first, so a failed or
  tampered download never leaves a half-written model where a server would load it.
* Archives are extracted with zip-slip and zip-bomb checks.
* Entries with sha256 PENDING-FIRST-FETCH (upstream publishes no checksum) are trust-on-first-use: the
  computed hash is stored in config/models.lock.json and enforced from then on.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.config import get_settings  # noqa: E402
from core.modelstore import PENDING, ModelSpec, current_platform, load_specs, lock_path, models_root  # noqa: E402
from forge_gateway.licensing import evaluate_license  # noqa: E402

MAX_EXTRACTED_BYTES = 2 * 1024**3  # zip-bomb guard


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def installed(spec: ModelSpec) -> bool:
    target = models_root() / spec.dest
    if spec.archive:
        return (target / (spec.executable or "")).exists()
    return target.exists()


def download(url: str, dest: Path, expected_size: int) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "animationforge-fetch/1"})
    with urllib.request.urlopen(req, timeout=60) as r, dest.open("wb") as out:  # noqa: S310
        total = int(r.headers.get("Content-Length") or expected_size)
        done = 0
        while chunk := r.read(1 << 20):
            out.write(chunk)
            done += len(chunk)
            print(f"\r  {done / 1e6:7.1f} / {total / 1e6:.1f} MB", end="", flush=True)
    print()


def safe_extract(zip_path: Path, into: Path) -> None:
    """Extract refusing absolute/parent-escaping members and absurd expansion."""
    into.mkdir(parents=True, exist_ok=True)
    root = into.resolve()
    with zipfile.ZipFile(zip_path) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_EXTRACTED_BYTES:
            raise RuntimeError("archive expands beyond the safety limit")
        for info in z.infolist():
            target = (into / info.filename).resolve()
            if root not in target.parents and target != root:
                raise RuntimeError(f"unsafe path in archive: {info.filename}")
        z.extractall(into)  # noqa: S202 - members validated above


def lock_hash(spec: ModelSpec, digest: str) -> None:
    lock = json.loads(lock_path().read_text(encoding="utf-8")) if lock_path().exists() else {}
    lock[spec.id] = digest
    lock_path().write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def fetch(spec: ModelSpec, commercial_mode: bool) -> bool:
    decision = evaluate_license(spec.license, commercial_mode=commercial_mode)
    if not decision.allowed:
        print(f"  REFUSED {spec.id}: {decision.reason}")
        return False
    if installed(spec):
        print(f"  ok      {spec.id} (already installed)")
        return True
    models_root().mkdir(parents=True, exist_ok=True)
    print(f"  fetch   {spec.id}  ({spec.size_bytes / 1e6:.0f} MB)  {spec.license.spdx}")
    with tempfile.TemporaryDirectory(dir=models_root()) as tmp:
        part = Path(tmp) / "download"
        download(spec.url, part, spec.size_bytes)
        if part.stat().st_size != spec.size_bytes:
            print(f"  FAILED  {spec.id}: size {part.stat().st_size} != expected {spec.size_bytes}")
            return False
        digest = sha256_of(part)
        if spec.sha256 == PENDING:
            lock_hash(spec, digest)
            print(f"  note    first fetch: recorded sha256 {digest[:16]}… in config/models.lock.json")
        elif digest != spec.sha256:
            print(f"  FAILED  {spec.id}: sha256 {digest} != pinned {spec.sha256}. NOT installed.")
            return False
        dest = models_root() / spec.dest
        if spec.archive:
            safe_extract(part, dest)
            exe = dest / (spec.executable or "")
            if exe.exists() and current_platform() != "windows":
                exe.chmod(exe.stat().st_mode | 0o111)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(part), dest)
    print(f"  done    {spec.id}")
    return True


def check(spec: ModelSpec) -> bool:
    """Re-hash an installed single-file artifact (archives are verified at download time)."""
    if spec.archive or not installed(spec):
        return installed(spec)
    ok = sha256_of(models_root() / spec.dest) == spec.sha256
    print(f"  {'ok     ' if ok else 'CORRUPT'} {spec.id}")
    return ok


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--only", nargs="+", metavar="ID")
    args = ap.parse_args(argv)

    specs = [s for s in load_specs() if s.platform in (None, current_platform())]
    if args.only:
        unknown = set(args.only) - {s.id for s in specs}
        if unknown:
            print(f"unknown or other-platform ids: {sorted(unknown)}")
            return 2
        specs = [s for s in specs if s.id in args.only]

    if args.list:
        for s in specs:
            print(f"{'installed' if installed(s) else 'missing  '}  {s.id:26} {s.size_bytes / 1e6:7.0f} MB  "
                  f"{s.license.spdx:12} {s.purpose}")
        return 0
    if args.check:
        return 0 if all(check(s) for s in specs) else 1

    commercial = get_settings().commercial_mode
    print(f"Model store: {models_root()}  (COMMERCIAL_MODE={commercial})")
    return 0 if all(fetch(s, commercial) for s in specs) else 1


if __name__ == "__main__":
    sys.exit(main())
