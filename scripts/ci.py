"""Continuous integration, run the same way on a laptop and on a CI server: every gate, in order, one summary.

    python scripts/ci.py                    lint, types, unit, contract and production-line API tests (about 10 minutes)
    python scripts/ci.py --golden           ...and every end-to-end pipeline (about 20 more) and the films' golden gates
                                            (about 8 more: episodes, takes, critic, music)
    python scripts/ci.py --golden --renders ...and the nightly golden render (GPU: real frames against references)
    python scripts/ci.py --only lint,types  some gates
    python scripts/ci.py --update-types     accept today's type errors as the baseline (after fixing some, to lower it)

Types are a ratchet. The code had 216 mypy errors in 57 files when CI began (2026-11-19); fixing them all at once would
be a large change with its own risk. ``config/ci/mypy_baseline.json`` holds them without line numbers, so code that
moves does not break the build: a new error fails it, a fixed one passes, and ``--update-types`` lowers the baseline.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
LINT_EXCLUDE = "tools,models,data,assets_library,.venv,data_demo3d"
TYPE_PACKAGES = ["apps", "core", "services", "forge_servers", "forge_gateway", "forge_blender_runtime", "scripts"]
TYPE_BASELINE = ROOT / "config" / "ci" / "mypy_baseline.json"
ENV = {**os.environ, "PYTHONUTF8": "1", "FORGE_SKELETON": os.environ.get("FORGE_SKELETON", "toon")}


LOGS = ROOT / "data" / "ci"  # each gate's full output, for reading a failure without running it again


def run(cmd: list[str], timeout: int) -> tuple[int, str]:
    done = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", env=ENV,
                          stdin=subprocess.DEVNULL, timeout=timeout, check=False)
    out = (done.stdout or "") + (done.stderr or "")
    LOGS.mkdir(parents=True, exist_ok=True)
    (LOGS / f"{CURRENT[0]}.log").write_text(out, encoding="utf-8")
    return done.returncode, out


CURRENT = ["ci"]  # the gate running now, which names its log


def lint() -> tuple[bool, str]:
    code, out = run([PY, "-m", "ruff", "check", "--exclude", LINT_EXCLUDE, "--output-format", "concise", "."], 300)
    return code == 0, out.strip().splitlines()[-1] if out.strip() else "clean"


def type_errors() -> Counter[str]:
    _code, out = run([PY, "-m", "mypy", *TYPE_PACKAGES, "--ignore-missing-imports", "--no-error-summary"], 900)
    found: Counter[str] = Counter()
    for line in out.splitlines():
        m = re.match(r"^(.+?):\d+(?::\d+)?: error: (.*)$", line.strip())
        if m:
            found[f"{m.group(1).replace(os.sep, '/')}: {m.group(2)}"] += 1
    return found


def types(update: bool) -> tuple[bool, str]:
    found = type_errors()
    if update or not TYPE_BASELINE.is_file():
        TYPE_BASELINE.parent.mkdir(parents=True, exist_ok=True)
        TYPE_BASELINE.write_text(json.dumps(dict(sorted(found.items())), indent=1) + "\n", encoding="utf-8")
        return True, f"baseline written: {sum(found.values())} errors"
    base = Counter(json.loads(TYPE_BASELINE.read_text(encoding="utf-8")))
    new = found - base
    fixed = sum((base - found).values())
    if new:
        shown = "; ".join(f"{k} (x{v})" for k, v in list(new.items())[:5])
        return False, f"{sum(new.values())} new type error(s): {shown}"
    return True, f"{sum(found.values())} known errors, none new" + (f"; {fixed} fixed (run --update-types to lower the baseline)" if fixed else "")


def pytest_gate(args: list[str], timeout: int) -> tuple[bool, str]:
    code, out = run([PY, "-m", "pytest", "-p", "no:cacheprovider", "-q", *args], timeout)
    tail = [ln for ln in out.strip().splitlines() if re.search(r"\d+ (passed|failed|error)", ln)]
    if tail:
        return code == 0, tail[-1].strip("= ")
    last = out.strip().splitlines()[-1][-200:] if out.strip() else "no output"
    return False, f"stopped before pytest's summary (exit code {code}): {last}"


GATES = {
    "lint": lambda a: lint(),
    "types": lambda a: types(a.update_types),
    "tests": lambda a: pytest_gate(["tests/unit", "tests/contract", "tests/e2e/test_production_lines_api.py"], 2400),
    "e2e": lambda a: pytest_gate(["tests/e2e", "-rfs"], 3600),  # every line through the API, real engines where installed
    "golden": lambda a: pytest_gate(["-m", "golden", "tests/golden", "-rfs"], 3600),
    "renders": lambda a: renders(),
}


def renders() -> tuple[bool, str]:
    """The nightly golden render (GPU machine): real frames against their references."""
    code, out = run([PY, "scripts/golden_render.py"], 3600)
    marks = [ln for ln in out.splitlines() if ln.startswith(("PASS ", "FAIL ", "SKIP "))]
    failed = [ln for ln in marks if ln.startswith("FAIL")]
    return code == 0, "; ".join(failed) if failed else f"{len(marks)} frames match their references"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--golden", action="store_true", help="also run the films' golden gates")
    ap.add_argument("--renders", action="store_true", help="also run the golden render (GPU machine, nightly)")
    ap.add_argument("--only", default="", help="comma-separated gates: " + ",".join(GATES))
    ap.add_argument("--update-types", action="store_true", help="write the type-error baseline from today's errors")
    a = ap.parse_args()
    wanted = [g for g in (a.only.split(",") if a.only else ["lint", "types", "tests"] + (["e2e", "golden"] if a.golden else []) + (["renders"] if a.renders else [])) if g]
    unknown = [g for g in wanted if g not in GATES]
    if unknown:
        raise SystemExit(f"unknown gate(s) {unknown}; choose from {list(GATES)}")
    rows, ok_all = [], True
    for gate in wanted:
        t0 = time.time()
        CURRENT[0] = gate
        try:
            ok, detail = GATES[gate](a)
        except subprocess.TimeoutExpired:
            ok, detail = False, "timed out"
        ok_all &= ok
        rows.append((gate, ok, time.time() - t0, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {gate:7s} {time.time() - t0:6.0f} s  {detail}", flush=True)
    print(("CI passed" if ok_all else "CI FAILED") + f" ({len(rows)} gates; full output in {LOGS.relative_to(ROOT)})")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
