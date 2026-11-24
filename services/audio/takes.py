"""Retakes: the acting voice sometimes adds words of its own ("So close. Chalk!"). Listen to each take; if it did, record again.

Speech recognition mishears pet noises and giggles, so a line with no real words is never sent back, and the best take is kept
even when none is perfect: a slightly wrong line beats no film.

One thing is never kept, for a film made for small children: a take in which the listener hears a swear word the script
does not have. Benchmarking Chatterbox Turbo on 2026-11-24, whisper heard a cheerful "Look!" as one. Whether the voice
really said it or the listener misheard it, a parent would hear what whisper heard, so the take is thrown away (``clean``),
and when every take is, the line is recorded in the plain voice instead (``services.orchestrator.graph._best_take``).
"""

from __future__ import annotations

import difflib
import re
import subprocess
from pathlib import Path

MAX_TAKES = 3
GOOD = 0.8
UNUSABLE = -1.0  # the grade of a take that must not be kept
# sounds a voice makes on purpose: a pet's noise, a laugh, a sigh (the acting voice's [sigh] and [chuckle] tags), and the
# words whisper writes for them
NOISES = {"woof", "ha", "hee", "oof", "mmm", "um", "ah", "oh", "uh", "wah", "huh", "hmm", "heh", "hehe", "haha", "ahh", "mm",
          "laughs", "laughing", "laughter", "sighs", "sighing", "gasps", "chuckles", "chuckling", "giggles", "giggling"}
BLOCKED = {"fuck", "fucking", "fucked", "fucker", "shit", "shitty", "bitch", "bastard", "damn", "dammit", "goddamn", "crap",
           "ass", "asshole", "arse", "dick", "piss", "pissed", "cock", "pussy", "slut", "whore", "bloody", "bollocks", "wanker",
           "sex", "sexy"}
TAG = re.compile(r"\[[a-z ]+\]")  # an acting tag in the script ("[sigh] My tower fell") is a sound, not words
LAUGH = re.compile(r"^h[aeiou]{1,3}h?(?:-h[aeiou]{1,3}h?)+$")  # "he-hee", "ha-ha-ha": whisper's spelling of one laugh


# the same word as whisper may spell it: measured on Chatterbox Turbo takes (2026-11-24), "One block in!" came back as
# "1 block in", "Whoa!" as "Woah", "Shh." as "Shhh" and "okay" as "OK", and each counted as a wrong word and a retake
NUMBERS = dict(enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                         "sixteen seventeen eighteen nineteen twenty".split()))
SPELLINGS = {"woah": "whoa", "ok": "okay", "oh-kay": "okay", "mmhmm": "mhm", "yeah": "yes", "yep": "yes", "nope": "no"}


def _same(word: str) -> str:
    if word.isdigit():
        return NUMBERS.get(int(word), word)
    if re.fullmatch(r"sh+h", word) or word == "sh":
        return "shh"
    return SPELLINGS.get(word, word)


def words(text: str) -> list[str]:
    out: list[str] = []
    for token in re.findall(r"[a-z0-9']+(?:-[a-z0-9']+)*", TAG.sub(" ", text.lower())):
        out.extend(["haha"] if LAUGH.match(token) else [_same(w) for w in token.split("-")])
    return out


def judged(script: str) -> bool:
    """Is this line worth checking word by word? A bark or a laugh is not something a speech model can score."""
    real = [w for w in words(script) if w not in NOISES]
    return len(real) >= 2


def clean(script: str, heard: str) -> bool:
    """No word a child must not hear, unless the script itself says it."""
    allowed = set(words(script))
    return not any(w in BLOCKED and w not in allowed for w in words(heard))


def score(script: str, heard: str) -> float:
    """1 = exactly the script. Missing words and added words both cost, and an added word costs more than a misheard one.
    Laughs and sighs are not added words. A take that is not ``clean`` is ``UNUSABLE``."""
    if not clean(script, heard):
        return UNUSABLE
    want = [w for w in words(script) if w not in NOISES]
    got = [w for w in words(heard) if w not in NOISES]
    if not want:
        return 1.0
    match = difflib.SequenceMatcher(None, want, got).find_longest_match(0, len(want), 0, len(got)).size
    extra = max(0, len(got) - len(want))
    return max(0.0, match / len(want) - 0.25 * extra)


def listen(wav: Path) -> str | None:
    """What whisper.cpp hears in a clip, or None when it is not installed (then every take is accepted)."""
    root = Path(__file__).resolve().parents[2] / "models" / "whisper"
    binary, model = root / "Release" / "whisper-cli.exe", root / "ggml-base.en.bin"
    if not binary.is_file() or not model.is_file():
        return None
    out = subprocess.run([str(binary), "-m", str(model), "-f", str(wav), "-nt", "-np", "-l", "en"], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=120).stdout
    return " ".join(out.split())


__all__ = ["BLOCKED", "GOOD", "MAX_TAKES", "NOISES", "UNUSABLE", "clean", "judged", "listen", "score", "words"]
