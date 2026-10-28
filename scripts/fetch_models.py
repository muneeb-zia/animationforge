"""Download weights/binaries listed in config/models.yaml into MODELS_DIR, verified.

Usage:
    python scripts/fetch_models.py --list            # what exists, what is installed, what this machine would get
    python scripts/fetch_models.py                   # fetch what THIS machine needs (platform, GPU tier, NVIDIA driver)
    python scripts/fetch_models.py --only comfyui sd15-emaonly   # by id, or by group (comfyui = right build for the driver)
    python scripts/fetch_models.py --all             # also the optional, big or T2+ entries
    python scripts/fetch_models.py --check           # re-verify installed files against their hashes

Guarantees
* Licence gate: an entry whose licence the current COMMERCIAL_MODE forbids is refused (architecture §3).
* Integrity: size and sha256 must match the manifest. Downloads land in MODELS_DIR/.downloads first (and
  archives are unpacked beside it), so a failed or tampered download never leaves a half-written model
  where a server would load it.
* Resumable: a dropped connection is retried with backoff and continues from the bytes already on disk
  (HTTP Range), including across separate runs — a 400 MB engine on a flaky line still arrives.
* Archives (zip, tar.xz, 7z) are extracted with zip-slip and zip-bomb checks.
* Alternatives of one product (``group``) are resolved against this machine: ComfyUI ships PyTorch inside, so the
  build must match the NVIDIA *driver* (CUDA 13 needs >= 580, the CUDA 12.6 build >= 560.76).
* Entries below this machine's GPU tier, ``optional`` entries and ``gated`` ones (account required) are never fetched
  unless you ask for them by name; gated files are never fetched by the script at all.
* Entries with sha256 PENDING-FIRST-FETCH (upstream publishes no checksum) are trust-on-first-use: the
  computed hash is stored in config/models.lock.json and enforced from then on.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.config import get_settings  # noqa: E402
from core.hardware import Tier, worker_tier  # noqa: E402
from core.modelstore import PENDING, ModelSpec, current_platform, load_specs, lock_path, models_root  # noqa: E402
from forge_gateway.licensing import evaluate_license  # noqa: E402

MAX_EXTRACTED_BYTES = 2 * 1024**3  # default zip-bomb guard; entries may raise it (max_extracted_bytes)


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


NO_PROGRESS_LIMIT_S = 20 * 60  # give up only after this long without a single new byte


def download(url: str, dest: Path, expected_size: int, no_progress_limit_s: float = NO_PROGRESS_LIMIT_S) -> None:
    """Fetch *url* into *dest*, resuming from whatever part of it is already there.

    Flaky connections (DNS dropouts, resets, stalls) are retried with a growing pause for as long as the file keeps
    growing; the clock for giving up restarts every time new bytes arrive."""
    last_progress = time.monotonic()
    best = dest.stat().st_size if dest.exists() else 0
    attempt = 0
    while True:
        attempt += 1
        have = dest.stat().st_size if dest.exists() else 0
        if have > expected_size:  # not the file we are looking for: start over
            dest.unlink()
            have = 0
        if expected_size and have == expected_size:
            return
        headers = {"User-Agent": "animationforge-fetch/1"}
        if have:
            headers["Range"] = f"bytes={have}-"
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 - URLs come from our manifest
                resumed = bool(have) and getattr(r, "status", None) == 206  # 200 = server ignored the Range
                done = have if resumed else 0
                total = done + int(r.headers.get("Content-Length") or (expected_size - done))
                with dest.open("ab" if resumed else "wb") as out:
                    while chunk := r.read(1 << 20):
                        out.write(chunk)
                        done += len(chunk)
                        print(f"\r  {done / 1e6:7.1f} / {total / 1e6:.1f} MB", end="", flush=True)
                if done < total:  # a quietly closed connection is a short read, not an exception
                    raise ConnectionError(f"connection closed after {done} of {total} bytes")
            print()
            return
        except OSError as exc:  # URLError, timeouts and resets are all OSError
            size = dest.stat().st_size if dest.exists() else 0
            if size > best:  # new bytes arrived before the line dropped: the patience clock starts again
                best, last_progress, attempt = size, time.monotonic(), 0
            stalled = time.monotonic() - last_progress
            if stalled >= no_progress_limit_s:
                raise
            wait = min(60, 2 ** min(attempt, 6))
            print(f"\n  retry   {type(exc).__name__}: {exc} — trying again in {wait}s "
                  f"(no new data for {stalled / 60:.0f} of {no_progress_limit_s / 60:.0f} min allowed)")
            time.sleep(wait)


def _check_member(root: Path, into: Path, name: str) -> None:
    target = (into / name).resolve()
    if root not in target.parents and target != root:
        raise RuntimeError(f"unsafe path in archive: {name}")


def _bsdtar() -> str:
    """Windows 10+ ships bsdtar (libarchive), which reads 7z; GNU tar does not.

    The system copy is looked for first: a shell with Git installed puts Git's GNU tar ahead of it on PATH.
    """
    candidates = []
    if sys.platform == "win32":
        candidates.append(str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe"))
    candidates += [c for c in (shutil.which("bsdtar"), shutil.which("tar")) if c]
    for exe in candidates:
        if not Path(exe).is_file():
            continue
        try:
            out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=15).stdout  # noqa: S603
        except (OSError, subprocess.SubprocessError):
            continue
        if "bsdtar" in out or "libarchive" in out:
            return exe
    raise RuntimeError("extracting .7z needs bsdtar (built into Windows 10+/macOS) or 7-Zip: install 7-Zip from "
                       "https://www.7-zip.org and extract the archive into the destination folder by hand")


def _list_7z(archive: Path) -> list[str]:
    out = subprocess.run([_bsdtar(), "-tf", str(archive)], capture_output=True, text=True, timeout=300,  # noqa: S603
                         encoding="utf-8", errors="replace")
    if out.returncode != 0:
        raise RuntimeError(f"cannot read archive: {out.stderr.strip()[:200]}")
    return [line for line in out.stdout.splitlines() if line.strip()]


def _announced_size_7z(archive: Path) -> int | None:
    """Total uncompressed size from the verbose listing (``-rw-r--r-- 0 0 0 <size> <date> <name>``), if parseable."""
    out = subprocess.run([_bsdtar(), "-tvf", str(archive)], capture_output=True, text=True, timeout=300,  # noqa: S603
                         encoding="utf-8", errors="replace")
    total = 0
    for line in out.stdout.splitlines():
        parts = line.split(None, 8)
        if len(parts) >= 6 and parts[0][:1] in "-d" and parts[4].isdigit():
            total += int(parts[4])
        elif line.strip():
            return None  # unexpected format: rely on the check after extraction
    return total


def _tree_size(root: Path) -> int:
    return sum(f.stat().st_size for f in root.rglob("*") if f.is_file())


def safe_extract(archive: Path, into: Path, kind: str = "zip", max_bytes: int | None = None) -> None:
    """Extract refusing absolute/parent-escaping members, links out of the tree and absurd expansion."""
    max_bytes = max_bytes or MAX_EXTRACTED_BYTES
    into.mkdir(parents=True, exist_ok=True)
    root = into.resolve()
    if kind == "zip":
        with zipfile.ZipFile(archive) as z:
            if sum(i.file_size for i in z.infolist()) > max_bytes:
                raise RuntimeError("archive expands beyond the safety limit")
            for info in z.infolist():
                _check_member(root, into, info.filename)
            z.extractall(into)  # noqa: S202 - members validated above
        return
    if kind == "7z":
        for name in _list_7z(archive):  # names first: nothing is written if one of them escapes
            _check_member(root, into, name)
        announced = _announced_size_7z(archive)
        if announced is not None and announced > max_bytes:
            raise RuntimeError("archive expands beyond the safety limit")
        done = subprocess.run([_bsdtar(), "-xf", str(archive), "-C", str(into)], capture_output=True,  # noqa: S603
                              timeout=3600)
        if done.returncode != 0:
            raise RuntimeError(f"extraction failed: {done.stderr.decode('utf-8', 'replace').strip()[:200]}")
        if _tree_size(into) > max_bytes:  # the listing can lie; the disk cannot
            shutil.rmtree(into, ignore_errors=True)
            raise RuntimeError("archive expands beyond the safety limit")
        return
    with tarfile.open(archive, "r:xz") as t:
        members = t.getmembers()
        if sum(m.size for m in members) > max_bytes:
            raise RuntimeError("archive expands beyond the safety limit")
        for m in members:
            _check_member(root, into, m.name)
        t.extractall(into, filter="data")  # "data" filter also rejects links/devices escaping the tree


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
    if spec.gated:
        print(f"  GATED   {spec.id}: the publisher requires an account and acceptance of its terms, so this script "
              f"never downloads it.\n          Get it yourself from {spec.url} and place it at "
              f"{models_root() / spec.dest}")
        return False
    models_root().mkdir(parents=True, exist_ok=True)
    print(f"  fetch   {spec.id}  ({spec.size_bytes / 1e6:.0f} MB)  {spec.license.spdx}")
    staging = models_root() / ".downloads"
    staging.mkdir(exist_ok=True)
    part = staging / f"{spec.id}.part"
    try:
        download(spec.url, part, spec.size_bytes)
    except OSError as exc:
        have = part.stat().st_size if part.exists() else 0
        print(f"  STOPPED {spec.id}: the internet connection is not working ({type(exc).__name__}: {exc}).\n"
              f"          {have / 1e6:.0f} MB are saved. Check your internet, then run the same command again: "
              f"it continues from there.")
        return False
    if part.stat().st_size != spec.size_bytes:
        print(f"  FAILED  {spec.id}: size {part.stat().st_size} != expected {spec.size_bytes}")
        part.unlink()
        return False
    digest = sha256_of(part)
    if spec.sha256 == PENDING:
        lock_hash(spec, digest)
        print(f"  note    first fetch: recorded sha256 {digest[:16]}… in config/models.lock.json")
    elif digest != spec.sha256:
        print(f"  FAILED  {spec.id}: sha256 {digest} != pinned {spec.sha256}. NOT installed.")
        part.unlink()
        return False
    dest = models_root() / spec.dest
    if spec.archive:
        unpack = staging / f"{spec.id}.unpack"
        shutil.rmtree(unpack, ignore_errors=True)
        safe_extract(part, unpack, spec.archive, spec.max_extracted_bytes)
        dest.mkdir(parents=True, exist_ok=True)
        for child in unpack.iterdir():  # move into place only once everything unpacked cleanly
            target = dest / child.name
            if target.exists():
                shutil.rmtree(target) if target.is_dir() else target.unlink()
            shutil.move(str(child), target)
        shutil.rmtree(unpack, ignore_errors=True)
        part.unlink()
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


def nvidia_driver() -> float | None:
    """The NVIDIA driver version (e.g. 566.07), or None when there is no NVIDIA GPU / nvidia-smi."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=driver_version", "--format=csv,noheader"],  # noqa: S603
                             capture_output=True, text=True, timeout=10).stdout.strip().splitlines()
        return float(out[0].strip()) if out else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def select_for_install(specs: list[ModelSpec], *, tier: Tier, driver: float | None,
                       include_optional: bool = False) -> tuple[list[ModelSpec], list[str]]:
    """What this machine should install, plus human-readable notes about anything it cannot.

    Entries of one ``group`` are alternatives: the one with the highest driver requirement that ``driver`` meets
    wins. With an unknown driver the most compatible (lowest requirement) is taken and the note says so.
    """
    notes: list[str] = []
    chosen: list[ModelSpec] = []
    groups: dict[str, list[ModelSpec]] = {}
    for s in specs:
        if s.min_tier > tier or (s.optional and not include_optional):
            continue
        if s.group:
            groups.setdefault(s.group, []).append(s)
        else:
            chosen.append(s)
    for name, members in groups.items():
        members.sort(key=lambda m: m.min_nvidia_driver or 0.0)
        if driver is None:
            chosen.append(members[0])
            notes.append(f"no NVIDIA driver detected: took the most compatible '{name}' build ({members[0].id}); "
                         "if it does not start, update the NVIDIA driver")
            continue
        fitting = [m for m in members if (m.min_nvidia_driver or 0.0) <= driver]
        if fitting:
            chosen.append(fitting[-1])
        else:
            notes.append(f"NVIDIA driver {driver:g} is too old for any '{name}' build (the oldest needs "
                         f"{members[0].min_nvidia_driver:g}): update the driver from https://www.nvidia.com/drivers")
    order = {s.id: i for i, s in enumerate(specs)}
    return sorted(chosen, key=lambda s: order[s.id]), notes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--all", action="store_true", help="also install optional / big / higher-tier entries")
    ap.add_argument("--only", nargs="+", metavar="ID", help="model ids, or a group name such as 'comfyui'")
    args = ap.parse_args(argv)

    everything = [s for s in load_specs() if s.platform in (None, current_platform())]
    tier, driver = worker_tier(), nvidia_driver()
    if args.only:
        known = {s.id for s in everything} | {s.group for s in everything if s.group}
        unknown = set(args.only) - known
        if unknown:
            print(f"unknown or other-platform ids: {sorted(unknown)}")
            return 2
        wanted: list[ModelSpec] = []
        for name in args.only:
            members = [s for s in everything if s.id == name or s.group == name]
            if members and all(s.group == name for s in members):  # a group: let the driver decide
                picked, notes = select_for_install(members, tier=Tier.T3, driver=driver, include_optional=True)
                for n in notes:
                    print(f"  note    {n}")
                wanted += picked
            else:
                wanted += members
        specs = list({s.id: s for s in wanted}.values())  # named twice, or by id and by group: once
        if not specs:
            return 1
    else:
        specs, notes = select_for_install(everything, tier=tier, driver=driver, include_optional=args.all)
        for n in notes:
            print(f"  note    {n}")

    if args.list:
        picked_ids = {s.id for s in select_for_install(everything, tier=tier, driver=driver,
                                                       include_optional=args.all)[0]}
        print(f"This machine: tier {tier.name}, NVIDIA driver {driver if driver else 'none'}")
        for s in everything:
            mark = "installed" if installed(s) else ("will fetch" if s.id in picked_ids else "skipped  ")
            why = "" if s.id in picked_ids or installed(s) else (
                " (optional)" if s.optional else f" (needs tier {s.min_tier.name})" if s.min_tier > tier else
                " (other build chosen for this driver)" if s.group else "")
            print(f"{mark}  {s.id:34} {s.size_bytes / 1e6:8.0f} MB  {s.license.spdx:16}{why}")
        return 0
    if args.check:
        return 0 if all(check(s) for s in specs) else 1

    commercial = get_settings().commercial_mode
    print(f"Model store: {models_root()}  (COMMERCIAL_MODE={commercial}, tier {tier.name}, "
          f"NVIDIA driver {driver if driver else 'none'})")
    return 0 if all(fetch(s, commercial) for s in specs) else 1


if __name__ == "__main__":
    sys.exit(main())
