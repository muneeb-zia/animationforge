"""Forge Monitor: a local page that shows what Claude and the machine are doing right now, so nobody has to stare at the chat.

    tools/monitor/.venv/Scripts/python.exe -I tools/monitor/monitor.py      ->  http://127.0.0.1:8020

It only reads things that already exist, so it is never out of date and never needs Claude to remember to report:

* **Claude's session log** (``~/.claude/projects/<this project>/<session>.jsonl``): every tool call with what it is for and
  how long it took, the task list as Claude keeps it, Claude's latest message and the latest brief;
* **each background job's output** (the session's ``tasks/<id>.output``, and the log file the command writes to): its latest
  lines, a progress bar and a time left wherever the output says how far it has got (``PARSERS``);
* **the machine**, every 2 s: GPU load, video memory, temperature and power (nvidia-smi), CPU, RAM, disk, and the processes
  of this project with what each one is (``LABELS``).

Your own computer only: it listens on 127.0.0.1, and nothing it reads leaves the machine. A script can make its progress
exact by printing ``PROGRESS <done>/<total>`` lines.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

try:
    import psutil
except ImportError:  # the readers below need no psutil; only the machine sampler does (tests import without it)
    psutil = None  # type: ignore[assignment]

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CLAUDE_PROJECTS = Path.home() / ".claude" / "projects"
CLAUDE_TEMP = Path(os.environ.get("TEMP", str(Path.home() / "AppData" / "Local" / "Temp"))) / "claude"
HISTORY = 300  # samples kept for the sparklines (10 minutes at 2 s)
CALLS = 250
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


# ── Claude's session ─────────────────────────────────────────────────────────

def project_dir() -> Path | None:
    """The Claude projects folder of this repository's parent (where Claude Code is started)."""
    key = re.sub(r"[^A-Za-z0-9]", "-", str(ROOT.parent))
    for cand in (CLAUDE_PROJECTS / key, CLAUDE_PROJECTS / key.replace("--", "-")):
        if cand.is_dir():
            return cand
    found = [p for p in CLAUDE_PROJECTS.glob("*") if p.is_dir() and p.name.lower().endswith(ROOT.parent.name.lower().replace("_", "-"))]
    return found[0] if found else None


def newest_session(folder: Path | None) -> Path | None:
    if folder is None:
        return None
    files = sorted(folder.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


def _ts(record: dict[str, Any]) -> float:
    """Seconds since the epoch from the log's UTC time ("2026-11-24T14:42:12.602Z")."""
    from datetime import datetime

    raw = record.get("timestamp")
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).timestamp() if raw else time.time()
    except ValueError:
        return time.time()


def _summary(name: str, args: dict[str, Any]) -> str:
    if not isinstance(args, dict):
        return ""
    for key in ("description", "file_path", "url", "query", "pattern", "prompt", "title", "task_id", "skill"):
        v = args.get(key)
        if isinstance(v, str) and v:
            return (Path(v).name if key == "file_path" else v)[:160]
    if name.endswith("update_plan"):
        return "task list updated"
    if name.endswith("wrap_up"):
        return str(args.get("recap", ""))[:160]
    first = next((v for v in args.values() if isinstance(v, str)), "")
    return first[:160]


def _texts(content: Any) -> list[str]:
    if isinstance(content, str):
        return [content]
    out = []
    for block in content or []:
        if isinstance(block, dict):
            if block.get("type") == "text":
                out.append(str(block.get("text", "")))
            elif block.get("type") == "tool_result":
                out.extend(_texts(block.get("content")))
    return out


class Session:
    """Everything worth showing from Claude's session log, read incrementally."""

    BACKGROUND = re.compile(r"(?:Command running in background with ID|Monitor started \(task|moved to the background \(ID): ?(\w+)")
    NOTE = re.compile(r"<task-id>(\w+)</task-id>.*?<status>(\w+)</status>", re.S)
    STOPPED = re.compile(r"Successfully stopped task: (\w+)")

    def __init__(self, path: Path | None = None) -> None:
        self.fixed = path
        self.path: Path | None = None
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self.offset = 0
        self.calls: dict[str, dict[str, Any]] = {}
        self.order: deque[str] = deque(maxlen=CALLS)
        self.tasks: dict[str, dict[str, Any]] = {}
        self.plan: list[dict[str, str]] = []
        self.said = ""
        self.said_at = 0.0
        self.brief = ""
        self.brief_at = 0.0
        self.session_id = ""

    def poll(self) -> None:
        path = self.fixed or newest_session(project_dir())
        if path is None:
            return
        with self.lock:
            if path != self.path:
                self.path = path
                self.reset()
            with path.open("rb") as f:
                f.seek(self.offset)
                chunk = f.read()
            end = chunk.rfind(b"\n")
            if end < 0:
                return
            self.offset += end + 1
            for raw in chunk[: end + 1].splitlines():
                try:
                    self._take(json.loads(raw))
                except (ValueError, TypeError, KeyError, AttributeError):
                    continue

    def _take(self, rec: dict[str, Any]) -> None:
        self.session_id = rec.get("sessionId") or self.session_id
        msg = rec.get("message") or {}
        at = _ts(rec)
        # finished-job notices and messages typed while Claude works arrive as queue records, not as user messages
        queued = rec.get("content") if rec.get("type") == "queue-operation" else (rec.get("attachment") or {}).get("prompt")
        if isinstance(queued, str):
            if rec.get("type") != "queue-operation" or rec.get("operation") == "enqueue":
                self._user_text(queued, at)
            return
        if rec.get("type") == "assistant":
            for block in msg.get("content") or []:
                if block.get("type") == "tool_use":
                    name = str(block.get("name", ""))
                    args = block.get("input") or {}
                    self.calls[block["id"]] = {"id": block["id"], "tool": name.split("__")[-1], "server": name.split("__")[1] if name.startswith("mcp__") else "",
                                               "what": _summary(name, args), "start": at, "end": None, "error": False,
                                               "background": bool(args.get("run_in_background")), "command": str(args.get("command", ""))[:4000]}
                    self.order.append(block["id"])
                    if name.endswith("update_plan"):
                        self._plan(args)
                    elif name.endswith("wrap_up"):
                        for item in self.plan:
                            if item["status"] == "in_progress":
                                item["status"] = "completed"
                elif block.get("type") == "text" and str(block.get("text", "")).strip():
                    self.said, self.said_at = str(block["text"]).strip()[:1200], at
        elif rec.get("type") == "user":
            content = msg.get("content")
            if isinstance(content, str):
                self._user_text(content, at)
                return
            for block in content or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_result":
                    call = self.calls.get(block.get("tool_use_id", ""))
                    text = "\n".join(_texts(block.get("content")))
                    if call:
                        call["end"], call["error"] = at, bool(block.get("is_error"))
                        m = self.BACKGROUND.search(text)
                        if m:
                            self.tasks.setdefault(m.group(1), {"id": m.group(1), "what": call["what"], "command": call["command"],
                                                               "tool": call["tool"], "start": call["start"], "end": None, "status": "running"})
                    for m in self.STOPPED.finditer(text):
                        self._finish(m.group(1), "stopped", at)
                elif block.get("type") == "text":
                    self._user_text(str(block.get("text", "")), at)

    def _user_text(self, text: str, at: float) -> None:
        for task_id, status in self.NOTE.findall(text):
            self._finish(task_id, status, at)
        clean = re.sub(r"<system-reminder>.*?</system-reminder>", "", text, flags=re.S).strip()
        if clean and "<task-notification>" not in text and not clean.startswith("<"):
            self.brief, self.brief_at = clean[:1500], at

    def _finish(self, task_id: str, status: str, at: float) -> None:
        t = self.tasks.get(task_id)
        if t and t["status"] == "running":
            t["status"], t["end"] = ("done" if status == "completed" else status), at

    def _plan(self, args: dict[str, Any]) -> None:
        if args.get("items"):
            self.plan = [{"content": str(i.get("content", "")), "status": str(i.get("status", "pending"))} for i in args["items"]]
            return
        if args.get("advance"):
            cur = next((i for i, x in enumerate(self.plan) if x["status"] == "in_progress"), None)
            if cur is not None:
                self.plan[cur]["status"] = "completed"
            nxt = next((x for x in self.plan if x["status"] == "pending"), None)
            if nxt:
                nxt["status"] = "in_progress"
        for n in args.get("done") or []:
            if 0 < int(n) <= len(self.plan):
                self.plan[int(n) - 1]["status"] = "completed"
        if args.get("start") and 0 < int(args["start"]) <= len(self.plan):
            for x in self.plan:
                if x["status"] == "in_progress":
                    x["status"] = "pending"
            self.plan[int(args["start"]) - 1]["status"] = "in_progress"

    def task_output(self, task_id: str) -> Path | None:
        if not self.session_id:
            return None
        hits = list(CLAUDE_TEMP.glob(f"*/{self.session_id}/tasks/{task_id}.output"))
        return hits[0] if hits else None


# ── progress of a job, read from its output ─────────────────────────────────

def tail(path: Path | None, size: int = 8000) -> str:
    if path is None or not path.is_file():
        return ""
    with path.open("rb") as f:
        f.seek(max(0, path.stat().st_size - size))
        return f.read().decode("utf-8", "replace")


def whole(path: Path | None, limit: int = 4_000_000) -> str:
    if path is None or not path.is_file() or path.stat().st_size > limit:
        return tail(path, 200_000)
    return path.read_text(encoding="utf-8", errors="replace")


def expand(command: str) -> str:
    """The command with its own shell variables filled in (``M="/c/..."; ... > "$M/data/x.log"``), Git Bash paths made Windows."""
    names = dict(re.findall(r"(?:^|[;&\s])([A-Za-z_]\w*)=\"([^\"]*)\"", command))
    for k, v in sorted(names.items(), key=lambda kv: -len(kv[0])):
        command = command.replace("${" + k + "}", v).replace("$" + k, v)
    return re.sub(r"(?<![\w:])/([a-zA-Z])/", lambda m: m.group(1).upper() + ":/", command)


def logs_of(command: str) -> list[Path]:
    """Files the command writes its output to (``> data/x.log``), resolved against the project."""
    out = []
    command = expand(command)
    for m in re.finditer(r">>?\s*(\"[^\"]+\"|'[^']+'|[^\s;&|]+)", command):
        p = m.group(1).strip("\"'")
        if p in ("/dev/null", "&1", "&2") or p.startswith("&"):
            continue
        path = Path(p) if Path(p).is_absolute() else ROOT / p
        if path.suffix in (".log", ".txt", ".out") and path.is_file():
            out.append(path)
    return out


def _arg(command: str, flag: str) -> str | None:
    try:
        words = shlex.split(command, posix=True)
    except ValueError:
        words = command.split()
    for i, w in enumerate(words):
        if w == flag and i + 1 < len(words):
            return words[i + 1]
        if w.startswith(flag + "="):
            return w.split("=", 1)[1]
    return None


def _clock(text: str) -> float:
    parts = [float(x) for x in text.split(":") if x.replace(".", "", 1).isdigit()]
    secs = 0.0
    for p in parts:
        secs = secs * 60 + p
    return secs


def progress(command: str, text: str, elapsed: float) -> dict[str, Any]:
    """{fraction, done, total, eta (s), stage} from what a job has printed so far; empty when it does not say."""
    out: dict[str, Any] = {}
    if "voicedesign" in command and "design.py" in command:  # Qwen3-TTS voice design: a take every ~10 min on the CPU
        cast = (_arg(command, "--only") or "mimi,tobi,leo,biscuit,mama,papa,nana,narrator").split(",")
        n = int(_arg(command, "--takes") or 3)
        folder = ROOT / (_arg(command, "--out") or "data/voicedesign/v1")
        want = [folder / f"{c}_{k + 1}.wav" for c in cast if c for k in range(n)]
        have = sum(p.is_file() for p in want)
        took = [float(x) for x in re.findall(r'"took": ([\d.]+)', text) if float(x) > 0]
        mean = sum(took) / len(took) if took else 700.0
        out = {"done": have, "total": len(want), "fraction": have / max(1, len(want)), "eta": (len(want) - have) * mean,
               "stage": f"one take ≈ {mean / 60:.0f} min on the CPU"}
    elif "make_reel" in command or "make_episode" in command:
        done = text.count('"film":')
        total = len([x for x in (_arg(command, "--only") or "").split(",") if x]) or _reel_size()
        stages = re.findall(r"^\s+\d+s\s+(.+?)\s+\[", text, re.M)
        out = {"done": done, "total": total, "fraction": done / max(1, total), "stage": stages[-1] if stages else ""}
        if done:
            out["eta"] = elapsed / done * (total - done)
    elif "pytest" in command or "ci.py" in command:
        pcts = re.findall(r"\[\s*(\d+)%\]", text)
        if pcts:
            f = int(pcts[-1]) / 100
            out = {"fraction": f, "stage": f"tests {pcts[-1]}%"}
            if f > 0:
                out["eta"] = elapsed * (1 - f) / f
        summary = re.findall(r"=+ (.*(?:passed|failed).*?) =+", text)
        gates = re.findall(r"^(PASS|FAIL)\s+(\w+)", text, re.M)
        if summary:
            out["stage"] = summary[-1]
        elif gates:
            out["stage"] = ", ".join(f"{g} {s.lower()}" for s, g in gates)
    exact = re.findall(r"PROGRESS (\d+)/(\d+)", text)
    if exact:
        d, t = map(int, exact[-1])
        out.update({"done": d, "total": t, "fraction": d / max(1, t)})
        if d:
            out["eta"] = elapsed / d * (t - d)
    bars = re.findall(r"(\d{1,3})%\|[^|\r\n]*\|\s*([\d.]+\w*)/([\d.]+\w*)\s*\[([\d:]+)<([\d:?]+)", text)
    if bars and "fraction" not in out:
        pct, a, b, _, left = bars[-1]
        out = {"fraction": int(pct) / 100, "stage": f"{a}/{b}", "eta": _clock(left) if "?" not in left else None}
    return out


def _reel_size() -> int:
    try:
        return len(json.loads((ROOT / "config" / "testreel" / "reel.json").read_text(encoding="utf-8"))["clips"])
    except (OSError, ValueError, KeyError):
        return 0


def last_lines(text: str, n: int = 4) -> list[str]:
    lines = []
    for raw in re.split(r"[\r\n]+", text):
        line = re.sub(r"\x1b\[[0-9;]*m", "", raw).strip()
        if line and not line.startswith("warning: in the working copy"):
            lines.append(line[:220])
    return lines[-n:]


# ── the machine ──────────────────────────────────────────────────────────────

# what a process is, from its command line (first match wins)
LABELS: list[tuple[str, str]] = [
    (r"voicedesign.*design\.py", "Voice design (Qwen3-TTS, CPU)"),
    (r"tools[\\/]voice[\\/]worker\.py", "Acting voice engine (Chatterbox)"),
    (r"tools[\\/]voice[\\/]bench\.py", "Voice benchmark"),
    (r"apps\.api\.main", "Film app (API)"),
    (r"forge_servers[\\/.]?(\w+)", "MCP server: forge-{0}"),
    (r"make_reel\.py", "Test reel driver"),
    (r"make_episode\.py", "Episode driver"),
    (r"pytest", "Tests (pytest)"),
    (r"ci\.py", "CI"),
    (r"snapshot_download|fetch_\w+\.py", "Download"),
    (r"pip(\.exe)? install|-m pip", "Package install"),
    (r"monitor\.py", "This monitor"),
]
NAMES = {"blender.exe": "Blender (render)", "ffmpeg.exe": "ffmpeg (video/audio)", "whisper-cli.exe": "Whisper (listening check)",
         "godot.exe": "Godot (previs)", "git.exe": "git"}


def label_of(name: str, cmd: str) -> str | None:
    low = name.lower()
    if low in NAMES:
        return NAMES[low]
    if not low.startswith("python") or ("animationforge" not in cmd.lower() and "animations_builder" not in cmd.lower()
                                        and not re.search(r"tools[\\/]|scripts[\\/]|forge_|apps\.api", cmd)):
        return None
    for pattern, label in LABELS:
        m = re.search(pattern, cmd, re.I)
        if m:
            return label.format(*(g for g in m.groups() if g)) if "{0}" in label else label
    return "Python: " + Path(cmd.split()[-1].strip('"')).name if cmd else "Python"


def gpu() -> dict[str, Any]:
    try:
        raw = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW).stdout
        name, util, used, total, temp, power = [x.strip() for x in raw.splitlines()[0].split(",")]
        apps = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
                              capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW).stdout
        per = {}
        for line in apps.splitlines():
            bits = [x.strip() for x in line.split(",")]
            if len(bits) == 2 and bits[0].isdigit() and bits[1].replace(".", "").isdigit():
                per[int(bits[0])] = float(bits[1])
        num = lambda s: float(s) if s.replace(".", "", 1).isdigit() else None  # noqa: E731
        return {"name": name, "util": num(util), "used": num(used), "total": num(total), "temp": num(temp), "power": num(power), "per": per}
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return {}


class Machine:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.history: deque[dict[str, Any]] = deque(maxlen=HISTORY)
        self.now: dict[str, Any] = {}
        self.procs: dict[int, psutil.Process] = {}
        self.rows: list[dict[str, Any]] = []
        psutil.cpu_percent(None)

    @staticmethod
    def _tidy(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """One row per real process, saying who started it.

        On Windows a venv's python.exe is a launcher that starts the real interpreter with the same command line: the pair
        shows as one row (the interpreter, which does the work). An MCP server started by Claude's chat and one started by
        the film app look the same, so each row says whose it is."""
        by_pid = {r["pid"]: r for r in rows}
        launchers = set()
        for r in rows:
            try:
                parent = psutil.Process(r["pid"]).parent()
            except psutil.Error:
                parent = None
            if parent is not None and parent.pid in by_pid and by_pid[parent.pid]["label"] == r["label"]:
                launchers.add(parent.pid)
                r["age"] = by_pid[parent.pid]["age"]
            owner = ""
            p = parent
            for _ in range(6):
                if p is None:
                    break
                try:
                    name, cmd = p.name().lower(), " ".join(p.cmdline()).lower()
                except psutil.Error:
                    break
                if "apps.api.main" in cmd:
                    owner = "film app"
                    break
                if "claude" in name or "claude" in cmd:
                    owner = "Claude chat"
                    break
                try:
                    p = p.parent()
                except psutil.Error:
                    break
            r["owner"] = owner
        out = [r for r in rows if r["pid"] not in launchers]
        out.sort(key=lambda r: (-r["cpu"], -r["ram"]))
        return out

    def sample(self) -> None:
        g = gpu()
        vm = psutil.virtual_memory()
        disk = psutil.disk_usage(str(ROOT.anchor))
        rows = []
        seen = set()
        for p in psutil.process_iter(["pid", "name", "cmdline", "create_time", "memory_info"]):
            try:
                cmd = " ".join(p.info["cmdline"] or [])
                label = label_of(p.info["name"] or "", cmd)
                if label is None:
                    continue
                seen.add(p.pid)
                proc = self.procs.setdefault(p.pid, p)
                cpu = proc.cpu_percent(None) / psutil.cpu_count()
                rows.append({"pid": p.pid, "label": label, "cpu": round(cpu, 1), "ram": round(p.info["memory_info"].rss / 2**20),
                             "gpu": g.get("per", {}).get(p.pid), "age": time.time() - p.info["create_time"], "cmd": cmd[:300]})
            except (psutil.Error, TypeError, AttributeError):
                continue
        self.procs = {k: v for k, v in self.procs.items() if k in seen}
        rows = self._tidy(rows)
        now = {"t": time.time(), "cpu": psutil.cpu_percent(None), "ram_used": round(vm.used / 2**30, 1), "ram_total": round(vm.total / 2**30, 1),
               "disk_free": round(disk.free / 2**30, 1), "gpu": {k: v for k, v in g.items() if k != "per"}}
        with self.lock:
            self.now, self.rows = now, rows
            self.history.append({"t": now["t"], "cpu": now["cpu"], "gpu": g.get("util"), "vram": g.get("used"),
                                 "ram": now["ram_used"]})


# ── the page ─────────────────────────────────────────────────────────────────

def state(session: Session, machine: Machine) -> dict[str, Any]:
    now = time.time()
    with session.lock:
        calls = [dict(session.calls[i]) for i in list(session.order)[-60:]][::-1]
        tasks = [dict(t) for t in session.tasks.values()]
        plan = [dict(x) for x in session.plan]
        said, said_at, brief, brief_at = session.said, session.said_at, session.brief, session.brief_at
        sid, path = session.session_id, session.path
    jobs = []
    for t in sorted(tasks, key=lambda x: (x["status"] != "running", -x["start"]))[:40]:
        out = session.task_output(t["id"])
        logs = logs_of(t["command"])
        ended = re.findall(r"\[exited with code (\d+)\]", tail(out, 400))
        if t["status"] == "running" and ended:  # the job's own output says it is over (its notice may not be logged yet)
            t["status"], t["end"] = ("done" if ended[-1] == "0" else "failed"), out.stat().st_mtime if out else now
        quiet = now - max([p.stat().st_mtime for p in [*logs, *([out] if out and out.is_file() else [])]] or [t["start"]])
        if t["status"] == "running" and now - t["start"] > 6 * 3600 and quiet > 3 * 3600:
            t["status"], t["end"] = "lost", now - quiet  # from an earlier sitting: no ending recorded, silent for hours
        text = "\n".join(whole(p) for p in logs) + "\n" + tail(out)
        elapsed = (t["end"] or now) - t["start"]
        job = {**{k: t[k] for k in ("id", "what", "tool", "status", "start", "end")}, "elapsed": elapsed,
               "lines": last_lines(tail(logs[-1]) if logs else tail(out)), "logs": [str(p.relative_to(ROOT)) if ROOT in p.parents else str(p) for p in logs],
               "command": t["command"][:600]}
        if t["status"] == "running":
            job["progress"] = progress(t["command"], text, elapsed)
        else:
            exit_code = re.findall(r"exit=(\d+)|\[exited with code (\d+)\]", tail(out))
            job["exit"] = int(next(x for x in exit_code[-1] if x)) if exit_code else None
        jobs.append(job)
    with machine.lock:
        return {"now": now, "session": sid, "log": str(path) if path else None, "plan": plan, "said": said, "said_at": said_at,
                "brief": brief, "brief_at": brief_at, "calls": calls, "jobs": jobs, "machine": machine.now,
                "history": list(machine.history), "processes": machine.rows}


def make_handler(session: Session, machine: Machine) -> type[BaseHTTPRequestHandler]:
    page = HERE / "index.html"

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/api/state"):
                body = json.dumps(state(session, machine)).encode()
                kind = "application/json"
            elif self.path in ("/", "/index.html"):
                body = page.read_bytes()
                kind = "text/html; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: Any) -> None:
            pass

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8020)
    ap.add_argument("--session", type=Path, help="a session log to follow instead of the newest one")
    a = ap.parse_args()
    session, machine = Session(a.session), Machine()

    def loop() -> None:
        while True:
            try:
                session.poll()
            except OSError:
                pass
            try:
                machine.sample()
            except Exception:  # noqa: BLE001 - a failed sample must never stop the page
                pass
            time.sleep(2.0)

    session.poll()
    threading.Thread(target=loop, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(session, machine))
    print(f"Forge Monitor on http://127.0.0.1:{a.port}  (session log: {session.path})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
