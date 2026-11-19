"""One quality report per film, stored with it: every check the film went through, its verdict, and what people decided.

Written when a job completes (``graph.complete``), for every production line, from what the job recorded on its way: the
story review, the dress rehearsal and the walk-throughs (episodes), the foot contact of the motion, the picture check, the
takes and their doubts (Shorts), the narration, the sound, the video's own QC and the licences. A JSON file for machines
and a page for people, both in the film's ``final`` folder, both stored as assets of the project.

A check is ``pass``, ``warn`` (someone should know; the film went out), ``fail`` (it went out only because someone forced
it, or a check of the finished file failed) or ``skipped`` (the check could not run here: said, never hidden).
"""

from __future__ import annotations

import datetime as dt
import html
import json
from pathlib import Path
from typing import Any

SCHEMA = "animationforge.film_report/1"
ORDER = {"fail": 0, "warn": 1, "skipped": 2, "pass": 3}
BAD_LICENCES = {"non-commercial", "proprietary", "freemium-saas", "unknown"}


def _check(name: str, status: str, summary: str, items: list[str] | None = None, report: str | None = None) -> dict[str, Any]:
    return {"check": name, "status": status, "summary": summary, "items": items or [], **({"report": report} if report else {})}


def _prefixed(warnings: list[str], prefix: str) -> list[str]:
    return [w[len(prefix):].strip() for w in warnings if w.startswith(prefix)]


def checks_of(state: Any, root: Path) -> list[dict[str, Any]]:
    """Every check this film's line ran, from the job's recorded state (``PipelineState``) and its files under *root*."""
    kind = str(state.brief.get("kind") or "story")
    forced = bool(state.brief.get("force"))
    warnings = list(state.warnings)
    seen = "passed by auto-approve, nobody looked" if state.auto_approve else "seen and approved by a person"
    out: list[dict[str, Any]] = []

    if kind in ("episode", "documentary"):
        notes = _prefixed(warnings, "Story review:")
        out.append(_check("story review", "warn" if notes else "pass", f"{len(notes)} note(s) on the writing" if notes else "ready to shoot", notes))

    if kind == "episode":
        reh = state.motion.get("rehearsal") or {}
        if reh:
            n = int(reh.get("faults", 0))
            out.append(_check("dress rehearsal", "fail" if n else "pass", f"{n} contact fault(s), rendered anyway (force)" if n else
                              "no body through a body, feet on the floor, no jump across a cut", _prefixed(warnings, "Dress rehearsal:"), reh.get("report")))
        else:
            out.append(_check("dress rehearsal", "skipped", "no rehearsal was recorded"))

    walk = (state.previs or {}).get("walkthroughs")
    if walk:
        refused, found = int(walk["refused"]), int(walk["found"])
        status = "fail" if refused else "warn" if found else "pass"
        summary = (f"{refused} walk-through(s) rendered anyway (force)" if refused else
                   f"{found} walk-through(s), each allowed by the episode with its reason" if found else "nobody walks through the set")
        out.append(_check("walk-throughs", status, summary, _prefixed(warnings, "Walk-through:"), walk.get("report")))
    elif kind == "episode":
        out.append(_check("walk-throughs", "skipped", "; ".join(_prefixed(warnings, "Walk-throughs not checked")) or "no animatic was made"))
    elif (state.previs or {}).get("overlaps"):
        n = len(state.previs["overlaps"])
        out.append(_check("overlaps", "warn", f"the animatic found {n} overlap(s); the preview was {seen}", [o.get("text", "") for o in state.previs["overlaps"][:10]]))

    if state.motion.get("shots"):
        failed = list(state.motion.get("foot_qc_failed") or [])
        out.append(_check("foot contact", "warn" if failed else "pass", f"{len(failed)} actor(s) slide or sink" if failed else "every planted foot stays planted", failed))

    if kind == "documentary":
        flagged = [f"{p['id']}: {', '.join(p['notes'])}" for p in state.scenes if p.get("notes")]
        out.append(_check("pictures", "warn" if flagged else "pass", f"{len(flagged)} picture(s) flagged, {seen}" if flagged else "no picture flagged", flagged))
        moving = [r for r in state.shots if r.get("takes")]
        hard = [f"{r['id']} ({r['image']}): no take passed; take {r['chosen'] + 1} of {len(r['takes'])} was used" for r in moving if not r["clean"]]
        doubted = [f"{r['id']} ({r['image']}): {'; '.join(r['doubts'])}" for r in moving if r["clean"] and r.get("doubts")]
        total = sum(len(r["takes"]) for r in moving)
        out.append(_check("takes", "warn" if hard or doubted else "pass",
                          f"{len(moving)} moving shot(s), {total} take(s) filmed; {len(hard)} with no clean take, {len(doubted)} doubted, {seen} at the takes review"
                          if hard or doubted else f"{len(moving)} moving shot(s), {total} take(s) filmed, every one used passed", hard + doubted))
        fluffed = [f"line {ln['index'] + 1}: {ln['text'][:60]} ({ln['heard']:.0%} heard)" for ln in state.story.get("lines", []) if ln.get("heard", 1.0) < 0.6]
        out.append(_check("narration", "warn" if fluffed else "pass", f"{len(fluffed)} line(s) the word check could not hear clearly" if fluffed else "every line heard", fluffed))
        gap = state.audio.get("voice_gap_db")
        if gap is not None:
            ok = 19.0 <= float(gap) <= 21.0
            out.append(_check("sound", "pass" if ok else "warn", f"the music sits {gap} dB under the narrator (aim 20)"))

    qc = state.final_output.get("qc") or {}
    if qc.get("status"):
        status = {"pass": "pass", "warn": "warn"}.get(str(qc["status"]), "fail")
        out.append(_check("video", status, "the file decodes, runs its length, keeps sound in sync, no black or frozen picture, loudness right"
                          if status == "pass" else f"QC {qc['status']}", list(qc.get("summary") or []), qc.get("report")))
    else:
        out.append(_check("video", "skipped", "the quality check of the finished file did not run"))

    lic_rel = state.final_output.get("licenses")
    if lic_rel and (root / lic_rel).is_file():
        lic = json.loads((root / lic_rel).read_text(encoding="utf-8"))
        bad = [f"{c['name']}: {c['license_class']}" for c in lic["components"] if c["license_class"] in BAD_LICENCES]
        bad += [f"{v['name']}: {v['reason']}" for v in lic.get("violations") or []]
        notices = [f"{c['name']}: {c['notice']}" for c in lic["components"] if c.get("notice")]
        out.append(_check("licences", "fail" if bad else "warn" if notices else "pass",
                          f"{len(lic['components'])} component(s); " + ("not cleared for commercial use" if bad else
                                                                         f"{len(notices)} with terms to pass on" if notices else "all cleared"),
                          bad + notices, lic_rel))
    if forced:
        out.append(_check("forced", "fail", "this film was made with force: a refusing check was overridden"))
    return out


def verdict(checks: list[dict[str, Any]]) -> str:
    worst = min((ORDER[c["status"]] for c in checks), default=ORDER["pass"])
    return {0: "fail", 1: "warn"}.get(worst, "pass")


def build(state: Any, root: Path, *, project_id: str, title: str) -> dict[str, Any]:
    checks = checks_of(state, root)
    reviews = [{"gate": g, "decision": "approved", "by": "auto-approve" if state.auto_approve else "a person"}
               for g, ok in state.approvals.items() if ok]
    return {"schema": SCHEMA, "project_id": project_id, "title": title, "kind": str(state.brief.get("kind") or "story"),
            "made": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "verdict": verdict(checks), "checks": checks,
            "reviews": reviews, "notes_from_review": {g: f for g, f in state.feedback.items() if f}, "warnings": list(state.warnings),
            "video": state.final_output.get("video"), "versions": dict(state.versions)}


def page(report: dict[str, Any]) -> str:
    """The report as a self-contained page (every value escaped)."""
    e = html.escape
    colour = {"pass": "#1f7a4d", "warn": "#9a6b00", "fail": "#b3261e", "skipped": "#5f6368"}
    rows = "".join(
        f"<tr><td>{e(c['check'])}</td><td><b style='color:{colour[c['status']]}'>{e(c['status'])}</b></td><td>{e(c['summary'])}"
        + ("<ul>" + "".join(f"<li>{e(i)}</li>" for i in c["items"]) + "</ul>" if c["items"] else "")
        + (f"<div class='r'>report: {e(c['report'])}</div>" if c.get("report") else "") + "</td></tr>" for c in report["checks"])
    reviews = "".join(f"<li>{e(r['gate'])}: {e(r['decision'])} by {e(r['by'])}</li>" for r in report["reviews"]) or "<li>none</li>"
    notes = "".join(f"<li>{e(g)}: {e(f)}</li>" for g, f in report["notes_from_review"].items())
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Quality report</title><style>body{{font:14px/1.5 system-ui,sans-serif;margin:24px;max-width:960px;color:#1d1d1f;background:#fff}}"
            "table{border-collapse:collapse;width:100%}td{border-top:1px solid #ddd;padding:8px;vertical-align:top}td:first-child{white-space:nowrap}"
            "ul{margin:4px 0 0 18px;padding:0}.r{color:#5f6368;font-size:12px}h1{margin:0 0 4px}.v{font-size:18px}</style></head><body>"
            f"<h1>{e(report['title'])}</h1><div class='r'>{e(report['kind'])} · {e(report['made'])} · project {e(report['project_id'])}</div>"
            f"<p class='v'>Verdict: <b style='color:{colour[report['verdict']]}'>{e(report['verdict'])}</b></p>"
            f"<table>{rows}</table><h2>Reviews</h2><ul>{reviews}</ul>" + (f"<h2>Notes sent back at review</h2><ul>{notes}</ul>" if notes else "")
            + "</body></html>")


def write(ctx: Any) -> dict[str, str]:
    """Write this job's report beside its film; the ``final_output`` keys that point at it."""
    ver = ctx.version("final")
    out_dir = ctx.dir / "final"
    out_dir.mkdir(parents=True, exist_ok=True)
    report = build(ctx.state, ctx.dir, project_id=ctx.project_id, title=str(ctx.state.story.get("title") or ctx.state.brief.get("project_name") or ""))
    data, view = out_dir / f"film_report_v{ver}.json", out_dir / f"film_report_v{ver}.html"
    data.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    view.write_text(page(report), encoding="utf-8")
    return {"film_report": ctx.asset("film_report", data, "orchestrator", ver, verdict=report["verdict"]),
            "film_report_page": ctx.asset("film_report_page", view, "orchestrator", ver), "verdict": report["verdict"]}
