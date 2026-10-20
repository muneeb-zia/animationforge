"""Supply-chain audit: what would `pip install <requirements>` bring in, how old is each release, which licence?

Usage:
    python scripts/audit_deps.py "kokoro-onnx==0.6.1"          # audit explicit requirements
    python scripts/audit_deps.py --project ".[audio]"           # audit this project's extra
    python scripts/audit_deps.py --min-age-days 30 --strict ... # exit 1 if anything is flagged

Why this exists: a release published hours before you install it, on a package that was silent for years,
is exactly what an account-takeover looks like (see docs/PROVIDER_VERIFICATION.md, Phase 0 findings).
Nothing is installed: pip resolves in dry-run mode and PyPI's JSON API supplies upload times and licences.

Flags
  YOUNG    released less than --min-age-days ago
  COPYLEFT GPL/LGPL/AGPL: allowed only as a separate process (architecture §3); review how it is loaded
  NC       non-commercial wording in the licence metadata
  UNKNOWN  no licence metadata at all
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PYPI = "https://pypi.org/pypi/{name}/{version}/json"


def resolve(requirements: list[str], project: str | None) -> list[dict[str, Any]]:
    """Ask pip what it *would* install (everything, including already-installed packages)."""
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.json"
        args = [sys.executable, "-m", "pip", "install", "--dry-run", "--ignore-installed", "--quiet",
                "--report", str(report)]
        args += [project] if project else requirements
        subprocess.run(args, check=True, capture_output=True, text=True)
        return json.loads(report.read_text(encoding="utf-8"))["install"]


def fetch(item: dict[str, Any]) -> dict[str, Any]:
    meta = item["metadata"]
    name, version = meta["name"], meta["version"]
    row: dict[str, Any] = {"name": name, "version": version, "released": None, "age_days": None,
                           "license": "", "flags": []}
    try:
        with urllib.request.urlopen(PYPI.format(name=name, version=version), timeout=20) as r:
            data = json.load(r)
        files = data.get("urls") or []
        if files:
            ts = min(f["upload_time_iso_8601"] for f in files)
            released = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            row["released"] = released.date().isoformat()
            row["age_days"] = (datetime.now(UTC) - released).days
        info = data["info"]
        row["license"] = (info.get("license_expression") or _classifier_license(info)
                          or (info.get("license") or "")[:60]).strip()
    except Exception as exc:  # network trouble must not hide the rest of the report
        row["flags"].append(f"LOOKUP-FAILED({type(exc).__name__})")
    return row


def _classifier_license(info: dict[str, Any]) -> str:
    cls = [c.split("::")[-1].strip() for c in info.get("classifiers") or [] if c.startswith("License ::")]
    return ", ".join(cls)


def flag(row: dict[str, Any], min_age_days: int) -> None:
    lic = row["license"].lower()
    if row["age_days"] is not None and row["age_days"] < min_age_days:
        row["flags"].append("YOUNG")
    if any(k in lic for k in ("gpl", "gnu general", "gnu lesser", "affero")) and "mit" not in lic:
        row["flags"].append("COPYLEFT")
    if any(k in lic for k in ("non-commercial", "noncommercial", "-nc")):
        row["flags"].append("NC")
    if not lic:
        row["flags"].append("UNKNOWN")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("requirements", nargs="*", help="pip requirement specifiers")
    ap.add_argument("--project", help='audit a local project spec, e.g. ".[audio]"')
    ap.add_argument("--min-age-days", type=int, default=21)
    ap.add_argument("--strict", action="store_true", help="exit 1 if any package is flagged")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if not args.requirements and not args.project:
        ap.error("give requirements or --project")

    items = resolve(args.requirements, args.project)
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = sorted(pool.map(fetch, items), key=lambda r: r["name"].lower())
    for r in rows:
        flag(r, args.min_age_days)

    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        w = max(len(r["name"]) for r in rows)
        print(f"{'PACKAGE'.ljust(w)}  {'VERSION':<14} {'RELEASED':<11} {'AGE(d)':>6}  {'LICENSE':<28} FLAGS")
        for r in rows:
            age = "?" if r["age_days"] is None else str(r["age_days"])
            print(f"{r['name'].ljust(w)}  {r['version']:<14} {r['released'] or '?':<11} {age:>6}  "
                  f"{r['license'][:28]:<28} {' '.join(r['flags'])}")
    flagged = [r for r in rows if r["flags"]]
    return 1 if args.strict and flagged else 0


if __name__ == "__main__":
    sys.exit(main())
