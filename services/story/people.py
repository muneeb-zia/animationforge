"""Who a character is, physically: age group, build and gender, read from the story's own words.

A grandmother and her grandson must not share one body. The storyboard may state ``age`` / ``build`` directly (the
LLM is asked to); otherwise they are read from the character's name, role and description. Descriptions often
mention *other* people too ("Sami's mother, worried about her 8-year-old son"), so the cue that comes first wins:
the subject of a description is named before the people it relates to.
"""

from __future__ import annotations

import re
from typing import Any

AGES = ("child", "teen", "adult", "elder")
BUILDS = ("slim", "average", "heavy")

_AGE_WORDS = {
    "child": ("boy", "girl", "kid", "child", "son", "daughter", "toddler", "little one", "baby", "schoolboy",
              "schoolgirl", "youngster", "nephew", "niece", "grandson", "granddaughter", "lad", "lass", "kiddo"),
    "teen": ("teen", "teenager", "teenage", "adolescent", "high school", "high-school"),
    "elder": ("grandmother", "grandfather", "grandma", "grandpa", "granny", "gran", "nana", "grandparent",
              "old man", "old woman", "old lady", "old gentleman", "elderly", "senior", "retired", "pensioner",
              "white-haired", "grey-haired", "gray-haired", "white hair", "grey hair", "gray hair", "wrinkled",
              "sixties", "seventies", "eighties", "nineties"),  # not bare "old": "8-year-old", "old friend"
    "adult": ("man", "woman", "mother", "mom", "mum", "mommy", "mummy", "father", "dad", "daddy", "lady",
              "gentleman", "wife", "husband", "adult", "parent", "twenties", "thirties", "forties", "fifties",
              "chef", "boss", "manager", "doctor", "teacher", "officer", "barista", "waiter", "waitress", "worker",
              "clerk", "shopkeeper", "baker", "engineer", "scientist", "nurse", "farmer", "driver"),
}
_FEMALE = ("she", "her", "woman", "girl", "mother", "mom", "mum", "mommy", "mummy", "lady", "wife", "daughter",
           "grandmother", "grandma", "granny", "nana", "gran", "sister", "aunt", "queen", "princess", "niece",
           "granddaughter", "waitress", "actress", "female", "lass", "madam", "miss", "mrs", "ms")
_MALE = ("he", "him", "his", "man", "boy", "father", "dad", "daddy", "gentleman", "husband", "son", "grandfather",
         "grandpa", "brother", "uncle", "king", "prince", "nephew", "grandson", "male", "lad", "sir", "mr")
_HEAVY = ("chubby", "plump", "stout", "heavy", "heavyset", "rotund", "portly", "burly", "fat", "stocky",
          "big-bellied", "pot-bellied", "round-bellied")  # not "big"/"round": "big heart", "round glasses"
_SLIM = ("thin", "slim", "skinny", "slender", "lanky", "wiry", "frail", "gaunt", "bony", "petite", "willowy")
_BEARD = ("beard", "bearded", "stubble", "unshaven", "scruffy")
_SCRUFFY = ("homeless", "beggar", "ragged", "tattered", "worn", "shabby", "scruffy", "vagabond", "tramp")


def _first(text: str, words: tuple[str, ...]) -> int | None:
    """Position of the earliest whole-word match of any of *words* in *text*, or None."""
    best = None
    for w in words:
        m = re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", text)
        if m and (best is None or m.start() < best):
            best = m.start()
    return best


_NUMBER_WORDS = {"five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
                 "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
                 "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
                 "ninety": 90}


def _years(text: str) -> tuple[int, int] | None:
    """(position, age) of the first stated age: "8-year-old", "aged 70", "70 years old", "about seventy",
    "in his seventies" is a word cue (``_AGE_WORDS``)."""
    m = re.search(r"(\d{1,3})\s*-?\s*(?:years?|yrs?)\s*-?\s*old|aged\s+(\d{1,3})|\b(?:about|around|nearly|almost|"
                  r"over|age|aged)\s+(\d{1,3})\b", text)
    found = []
    if m:
        found.append((m.start(), int(m.group(1) or m.group(2) or m.group(3))))
    w = re.search(r"\b(" + "|".join(_NUMBER_WORDS) + r")(?:[\s-]+(?:years?[\s-]+old|year|yrs?)|\b)", text)
    if w and (re.search(r"(?:years?|yrs?)", text[w.end() - 6:w.end() + 1]) or
              re.search(r"\b(?:about|around|nearly|almost|over|aged?)\s+$", text[:w.start()])):
        found.append((w.start(), _NUMBER_WORDS[w.group(1)]))
    return min(found) if found else None


def age_group(years: int) -> str:
    return "child" if years < 13 else "teen" if years < 20 else "elder" if years >= 62 else "adult"


def _text(char: dict[str, Any]) -> str:
    # name and role first: "Grandma Rose" / role "grandson" decide before a description that names others
    return " | ".join(str(char.get(k) or "") for k in ("name", "role", "description", "personality")).lower()


def infer_age(char: dict[str, Any]) -> str:
    stated = str(char.get("age") or "").strip().lower()
    if stated in AGES:
        return stated
    if stated.isdigit():
        return age_group(int(stated))
    text = _text(char)
    # Strong cues (a stated age, "grandmother", "boy", "mom") beat weak ones ("man", "chef"): "homeless man, about
    # seventy" is old; "Sami's mom, mother of an 8-year-old boy" is the mother (her strong cue comes first).
    strong = [(pos, group) for group, words in _AGE_WORDS.items()
              if (pos := _first(text, tuple(w for w in words if w not in _WEAK))) is not None]
    years = _years(text)
    if years is not None:
        strong.append((years[0], age_group(years[1])))
    if strong:
        return min(strong)[1]
    return "adult"


_WEAK = ("man", "woman", "lady", "gentleman", "adult", "chef", "boss", "manager", "doctor", "teacher", "officer",
         "barista", "waiter", "waitress", "worker", "clerk", "shopkeeper", "baker", "engineer", "scientist", "nurse",
         "farmer", "driver")


def infer_gender(char: dict[str, Any]) -> str:
    voice = str(char.get("voice") or char.get("gender") or "").lower()
    if voice in ("male", "female"):
        return voice
    text = _text(char)
    f, m = _first(text, _FEMALE), _first(text, _MALE)
    if f is None and m is None:
        return "neutral"
    if m is None or (f is not None and f < m):
        return "female"
    return "male"


def infer_build(char: dict[str, Any]) -> str:
    stated = str(char.get("build") or "").strip().lower()
    if stated in BUILDS:
        return stated
    text = _text(char)
    h, s = _first(text, _HEAVY), _first(text, _SLIM)
    if h is None and s is None:
        return "average"
    return "heavy" if s is None or (h is not None and h < s) else "slim"


def body_plan(char: dict[str, Any]) -> dict[str, Any]:
    """``{"age", "build", "gender", "beard", "scruffy"}`` for a storyboard character (humans only matter)."""
    text = _text(char)
    return {"age": infer_age(char), "build": infer_build(char), "gender": infer_gender(char),
            "beard": _first(text, _BEARD) is not None, "scruffy": _first(text, _SCRUFFY) is not None}
