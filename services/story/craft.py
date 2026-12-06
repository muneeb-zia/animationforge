"""Story review: a senior animator's notes on a storyboard, as deterministic checks.

The Director (Claude) writes a draft; ``review`` reads it the way a head of story reads a board — does the film pass
the silent-film test, does the hero object change hands on screen, does the camera tell the story, do the listeners
act — and returns notes for one revision round. The same checks catch what the engine would silently repair (a
hand-over to someone who is not in the shot, a close-up of a character who is not there), so the model learns why
its intention would have been lost instead of the film quietly losing it.

Pure functions over the raw draft (what the model asked for) and the coerced ``Storyboard`` (what the engine will
render). Notes are short imperative sentences, most important first.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from services.story.schemas import Storyboard, estimate_speech_seconds

STATIC_ACTIONS = ("idle", "talk")
MAX_WORDS = 14
WORDS_PER_SECOND = 2.2   # above this the speech stretches the shots and the film runs long
MAX_NOTES = 8


def _raw_shots(raw: Any) -> list[dict[str, Any]]:
    shots = raw.get("shots") if isinstance(raw, dict) else None
    return [s for s in shots if isinstance(s, dict)] if isinstance(shots, list) else []


def review(raw: Any, sb: Storyboard, *, duration: float) -> list[str]:
    """Notes on a draft, most important first (``[]`` = ready to shoot)."""
    notes: list[str] = []
    names = {c.id: c.name for c in sb.characters}
    raws = _raw_shots(raw)

    # 1. What the engine had to drop: the model's intention would be lost.
    for i, rs in enumerate(raws[:len(sb.shots)]):
        sh = sb.shots[i]
        cast = {p.character_id for p in sh.characters}
        kept = {p.character_id for p in sh.characters if p.business}  # the engine may rename ("soup" -> "soup bowl")
        for rp in rs.get("characters") or []:
            if not isinstance(rp, dict) or not rp.get("business"):
                continue
            cid, do, obj = str(rp.get("character_id") or ""), str(rp.get("business")), str(rp.get("object") or "")
            if do == "give" and rp.get("to") and rp["to"] not in cast:
                notes.append(f"Shot {i + 1}: {names.get(cid, cid)} gives the {obj or 'object'} to "
                             f"{names.get(rp['to'], rp['to'])}, who is not in that shot; put the receiver in the shot.")
            elif obj and cid not in kept and do != "hold":
                holder = sh.holding.get(obj) or next((h for o, h in sh.holding.items() if obj in o or o in obj), "")
                if holder and holder != cid:
                    notes.append(f"Shot {i + 1}: {names.get(cid, cid)} cannot {do} the {obj}: "
                                 f"{names.get(holder, holder)} already holds the {obj} at that point (from an earlier shot). "
                                 "Keep who-holds-what consistent from shot to shot.")
                    continue
                notes.append(f"Shot {i + 1}: the engine cannot animate '{do} {obj}' as written (it must be a small "
                             f"object a hand can hold, named by its plain noun); fix the object or the business.")
        subject = str(rs.get("subject") or "")
        if rs.get("shot") in ("close_up", "medium", "over_shoulder") and subject and subject not in cast:
            notes.append(f"Shot {i + 1}: the {rs['shot'].replace('_', ' ')} is about {names.get(subject, subject)}, "
                         "who is not in that shot.")

    # 2. The silent-film test: the story must be carried by what characters do.
    business = [(i, p) for i, sh in enumerate(sb.shots) for p in sh.characters if p.business and p.object]
    if not business and not any(sh.gags for sh in sb.shots):  # a gag prop is a hero object too
        notes.append("Nothing changes hands on screen: give the story a hero object and show it being picked up, "
                     "handed over, dropped or used (business), so it reads with the sound off.")
    still = [i + 1 for i, sh in enumerate(sb.shots)
             if all(p.action in STATIC_ACTIONS and not p.acting for p in sh.characters)]
    if len(still) > max(1, len(sb.shots) // 3):
        notes.append(f"Shots {', '.join(map(str, still))}: everyone only talks or stands. Show the beat with an "
                     "action, and let the listener react (nod, shake_head, fold_arms, flinch, think).")

    # 3. Shot grammar.
    sizes = [str(sh.setups[0].get("size") or "") if sh.setups else sh.shot for sh in sb.shots]  # the director's set-ups count
    every_size = {str(c.get("size") or "") for sh in sb.shots for c in sh.setups} | set(sizes)
    monotonous = len(sb.shots) >= 4 and len({s for s in every_size if s}) < 2
    if monotonous:
        notes.append("Every shot has the same framing. Open wide, go closer (medium, close_up, over_shoulder) as the "
                     "tension rises, and come back out for the ending.")
    if sizes and sizes[0] in ("close_up", "medium", "over_shoulder"):
        notes.append("The film opens close: start on a wide or two_shot so the audience knows where they are and "
                     "who is there.")
    def framed(sh: Any, end: int) -> tuple[str, str]:
        """The framing at one end of a shot (0 = its first frame, -1 = its last): the director's set-ups when it has
        them (Shh! Hiccups!: a two-shot label over set-ups ending wide is not a jump cut into the next two-shot)."""
        if sh.setups:
            return str(sh.setups[end].get("size") or ""), str(sh.setups[end].get("subject") or "")
        return sh.shot, sh.subject

    for i in range(1, len(sb.shots) if not monotonous else 0):
        (size, who), after = framed(sb.shots[i - 1], -1), framed(sb.shots[i], 0)
        if size and (size, who) == after and size != "wide":
            notes.append(f"Shots {i} and {i + 1} repeat the same {size.replace('_', ' ')}"
                         f"{' of ' + names.get(who, who) if who else ''}: change the framing or "
                         "the subject (it reads as a jump cut).")
            break
    closest = {sh.shot for sh in sb.shots} | {str(c.get("size") or "") for sh in sb.shots for c in sh.setups}
    if business and len(sb.shots) >= 4 and "close_up" not in closest:
        notes.append("There is no close-up: give the key reaction (just after the main business) a close_up.")
    # Wides show where everyone is, not how anyone feels: E7's ending held the same wide for four shots (audit, 2026-11-24).
    # Camera grammar from the research: no more than two wides in a row, and the acting shot closer.
    run = longest = end = 0
    for i, size in enumerate(sizes):
        run = run + 1 if size == "wide" else 0
        if run > longest:
            longest, end = run, i
    if not monotonous and longest >= 3:
        notes.append(f"Shots {end - longest + 2} to {end + 1} are {longest} wides in a row: cut in closer (medium, close_up, "
                     "over_shoulder) for the reactions, and save the wide for a new place or the ending.")
    if not monotonous and len(sizes) >= 6 and sum(s == "wide" for s in sizes) > len(sizes) // 2:
        notes.append("More than half the shots are wides: the faces and hands carry the story, so most shots should be "
                     "medium or closer.")

    # 4. Acting: emotions should travel.
    for c in sb.characters:
        emos = [p.emotion for sh in sb.shots for p in sh.characters if p.character_id == c.id]
        if len(emos) >= 3 and len(set(emos)) == 1:
            notes.append(f"{c.name} feels '{emos[0]}' in every shot: let the emotion change with the story.")
            break

    # 5. Dialogue: short, and not so much of it that the film runs long.
    long_lines = [(i + 1, d) for i, sh in enumerate(sb.shots) for d in sh.dialogue if len(d.text.split()) > MAX_WORDS]
    if long_lines:
        i, d = long_lines[0]
        notes.append(f"Shot {i}: \"{d.text[:60]}\" is {len(d.text.split())} words; keep lines under {MAX_WORDS}.")
    # What the model wrote, not what survived: the engine drops lines that do not fit the running time.
    said = [str(d.get("text") or "") for rs in raws for d in (rs.get("dialogue") or []) if isinstance(d, dict)]
    words = sum(len(t.split()) for t in said)
    speech = sum(estimate_speech_seconds(t) for t in said if t)
    kept = sum(len(sh.dialogue) for sh in sb.shots)
    if duration > 0 and (words / duration > WORDS_PER_SECOND or speech > 0.85 * duration or kept < len(said)):
        cut = f"; {len(said) - kept} of {len(said)} lines would be cut to fit" if kept < len(said) else ""
        notes.append(f"Too much talk for {int(duration)} s ({words} words{cut}): cut lines and let actions and "
                     "silent beats carry the story.")

    # 6. Cast size.
    counts = Counter(p.character_id for sh in sb.shots for p in sh.characters)
    unused = [names[c.id] for c in sb.characters if counts[c.id] == 0 and not c.offscreen]
    if unused:
        notes.append(f"{', '.join(unused)} never appears in a shot.")
    return notes[:MAX_NOTES]


__all__ = ["review"]
