"""Story business: what each character does with the story's objects, shot by shot, and who holds what when.

A beat says "Mom takes coins from her purse and puts them in Sami's hand"; the film must SHOW it. Each character in a
shot gets at most one piece of business — ``{"do", "object", "to"}`` with ``do`` one of grab / give / drop / place /
throw / use / hold — from the storyboard's own fields (the LLM is asked for them) or, when it left them out, from the
beat text: clauses are attributed to the character they name (``acts_from_beat``'s rule), a verb is matched, and the
object is the scene prop (or any holdable noun) the clause mentions.

An **inventory** runs through the film: whoever picks something up still has it in the next shot, a gift changes
owner, a dropped or placed object is gone from the hands. The inventory also repairs business that contradicts it —
"Sami takes the coins" while Mom holds them becomes Mom giving them to Sami; someone who hands over or drops an object
they never had is given it at the start of the shot.
"""

from __future__ import annotations

import re
from typing import Any

DOES = ("grab", "give", "drop", "place", "throw", "use", "hold")

VERBS: dict[str, tuple[str, ...]] = {
    "give": ("give", "gives", "giving", "gave", "hand", "hands", "handing", "handed", "offer", "offers", "offering",
             "pass", "passes", "serve", "serves", "serving", "present", "presents", "donate", "donates", "share",
             "shares", "deliver", "delivers", "return", "returns"),
    "grab": ("pick up", "picks up", "picking up", "picked up", "pick", "picks", "grab", "grabs", "grabbing", "take",
             "takes", "taking", "took", "lift", "lifts", "collect", "collects", "snatch", "snatches", "find", "finds",
             "fetch", "fetches", "get", "gets", "accept", "accepts", "receive", "receives"),
    "drop": ("drop", "drops", "dropping", "dropped", "spill", "spills", "spilling", "spilled", "knock over",
             "knocks over", "fumble", "fumbles", "slip", "slips", "trip", "trips", "tumble", "lose grip"),
    "place": ("put", "puts", "putting", "place", "places", "placing", "set down", "sets down", "lay", "lays",
              "leave", "leaves", "plant", "plants", "drops it into", "slip into", "slips into"),
    "throw": ("throw", "throws", "throwing", "threw", "toss", "tosses", "tossing", "fling", "flings", "hurl",
              "hurls", "pitch", "pitches", "kick", "kicks"),
    "use": ("eat", "eats", "eating", "drink", "drinks", "drinking", "sip", "sips", "taste", "tastes", "bite",
            "bites", "read", "reads", "reading", "munch", "munches", "nibble", "nibbles"),
    "hold": ("carry", "carries", "carrying", "hold", "holds", "holding", "bring", "brings", "bringing", "clutch",
             "clutches", "clutching", "hug", "hugs", "show", "shows", "showing", "wave", "waves"),
}
# money and other small things stories hand around that are rarely in a scene's prop list
COMMON_OBJECTS = ("coin", "coins", "money", "cash", "change", "banknote", "note", "dollar", "dollars", "wallet",
                  "purse", "letter", "envelope", "card", "ticket", "flower", "flowers", "rose", "gift", "present",
                  "box", "ball", "apple", "sandwich", "bread", "cup", "mug", "bowl", "plate", "book", "key", "keys",
                  "phone", "toy", "teddy", "bottle", "food", "cookie", "cake", "soup", "coffee", "tea", "map", "hat")
FOOD_IN = {"soup": "soup bowl", "stew": "soup bowl", "coffee": "coffee cup", "tea": "tea cup", "cereal": "bowl"}
_CLAUSE = re.compile(r"[,;.!?]|\b(?:and then|and|then|while|as|before|after|so|but)\b", re.I)
_PRONOUN_TO = re.compile(r"\b(?:to|for|at)\s+(him|her|them)\b|\b(?:gives|hands|offers|passes|serves)\s+(him|her|them)\b",
                         re.I)


def _norm(t: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", t.lower()).strip() + " "


def _find_verb(clause: str) -> tuple[int, str] | None:
    """(position, do) of the earliest business verb in a clause; longer phrases win at the same spot."""
    t = _norm(clause)
    best: tuple[int, int, str] | None = None
    for do, verbs in VERBS.items():
        for v in verbs:
            i = t.find(" " + v + " ")
            if i >= 0 and (best is None or (i, -len(v)) < (best[0], -best[1])):
                best = (i, len(v), do)
    return (best[0], best[2]) if best else None


def _object_in(clause: str, candidates: list[str], after: int = 0) -> str | None:
    """The object a clause names — the first one after the verb (its direct object: "places the coins in the
    hat" is about the coins): a scene prop (matched by its head noun), or a common small object word. A scene prop
    named for a food is the prop ("soup" -> the soup bowl), else the food's usual container."""
    t = _norm(clause)
    best: tuple[int, int, str] | None = None  # (position, prop first, name)

    def consider(i: int, rank: int, name: str) -> None:
        nonlocal best
        if i < 0:
            return
        key = (i if i >= after else i + 10_000, rank, name)  # before the verb only if nothing follows it
        if best is None or key < best:
            best = key

    for name in candidates:
        words = [w for w in re.sub(r"[^a-z0-9 ]+", " ", name.lower()).split() if len(w) > 2]
        if not words:
            continue
        for w in {words[-1], words[-1].rstrip("s"), words[-1] + "s", *words[:-1]}:
            consider(t.find(" " + w + " "), 0 if w in (words[-1], words[-1].rstrip("s"), words[-1] + "s") else 1,
                     name)
    for w in COMMON_OBJECTS:
        consider(t.find(" " + w + " "), 2, FOOD_IN.get(w, w))
    return best[2] if best else None


_TITLES = re.compile(r"\b(Mr|Mrs|Ms|Dr|St|Prof|Sr|Jr)\.", re.I)
ROLE_NOUNS = ("mom", "mum", "mother", "dad", "father", "grandma", "grandmother", "grandpa", "grandfather", "granny",
              "chef", "boss", "teacher", "doctor", "waiter", "waitress", "barista", "customer", "boy", "girl", "kid",
              "man", "woman", "baby", "son", "daughter", "friend", "robot", "dog", "cat", "officer", "nurse",
              "shopkeeper", "stranger", "beggar", "king", "queen", "wizard", "farmer", "driver", "student")


def aliases(cid: str, name: str, role: str = "", description: str = "") -> set[str]:
    """Every way a beat may refer to a character: id, full name, each part of a multi-word name ("Walter" for
    "Mr. Walter"), and the role noun ("the chef", "Mom", "the homeless man")."""
    out = {cid.replace("_", " "), name}
    parts = [p for p in re.split(r"[\s.]+", _TITLES.sub(r"\1", name)) if len(p) > 2 and p.lower() not in
             ("mr", "mrs", "ms", "dr", "the")]
    out |= set(parts)
    text = f" {role} {description[:60]} ".lower()
    found = [(m.start(), noun) for noun in ROLE_NOUNS if (m := re.search(rf"\b{noun}\b", text))]
    if found:  # the first role noun in the text only: "Sami's mom, kind to every boy" is the mom, not a boy
        out.add(min(found)[1])
    if "homeless" in text:
        out |= {"homeless man", "homeless woman", "homeless"}
    return {a for a in out if a.strip()}


def business_from_beat(beat: str, cast: list[str], names: dict[str, Any], props: list[str]) -> dict[str, dict[str, Any]]:
    """``{character: {"do", "object", "to"}}`` read from a beat (one piece of business per character). *names*
    maps each id to its name or to a set of aliases (``aliases``)."""
    if not beat.strip() or not cast:
        return {}
    beat = _TITLES.sub(r"\1", beat)  # "Mr. Walter" must not end a clause

    def words_for(cid: str) -> set[str]:
        n = names.get(cid, "")
        found = set(n) if isinstance(n, (set, list, tuple)) else {str(n)}
        return {_TITLES.sub(r"\1", w) for w in found | {cid.replace("_", " ")} if w and w.strip()}

    pattern = {cid: re.compile(r"\b(?:" + "|".join(re.escape(w) for w in sorted(words_for(cid), key=len, reverse=True))
                               + r")(?:'s)?\b", re.I) for cid in cast}
    subject = cast[0] if len(cast) == 1 else None
    out: dict[str, dict[str, Any]] = {}
    for clause in _CLAUSE.split(beat):
        if not clause or not clause.strip():
            continue
        hits = sorted((m.start(), cid) for cid, rx in pattern.items() if (m := rx.search(clause)))
        verb = _find_verb(clause)
        if hits and (verb is None or hits[0][0] <= verb[0] + 1 or subject is None):
            subject = hits[0][1]  # the first character named before the verb is the clause's subject
        if subject is None or verb is None:
            continue
        do = verb[1]
        others = [cid for _, cid in hits if cid != subject]
        if do == "place" and others:  # "puts the coins in Sami's hand" is handing them over
            do = "give"
        obj = _object_in(clause, props, after=verb[0]) or (out.get(subject) or {}).get("object")  # "puts THEM in"
        if obj is None:
            continue
        biz: dict[str, Any] = {"do": do, "object": obj}
        if do == "give":
            if not others and _PRONOUN_TO.search(clause):
                others = [c for c in cast if c != subject][:1]
            if others:
                biz["to"] = others[0]
            elif len(cast) == 2:
                biz["to"] = next(c for c in cast if c != subject)
        prev = out.get(subject)
        if prev is None or PRIORITY[do] > PRIORITY[prev["do"]]:  # the business that changes the story wins
            out[subject] = biz
    return out


# when one beat gives a character two things to do, the one that changes the story is the one shown
PRIORITY = {"give": 6, "drop": 5, "throw": 5, "place": 4, "use": 3, "grab": 2, "hold": 1}

# Things people wear, places and furniture: never business. (A small model filled "object": "yellow hoodie" for the
# boy wearing it, and the film would have had him carry his own hoodie.)
NOT_HANDLED = ("hoodie", "coat", "jacket", "shirt", "dress", "skirt", "trousers", "pants", "jeans", "scarf", "apron",
               "uniform", "sweater", "jumper", "cardigan", "shoe", "shoes", "boots", "glasses", "tie", "gloves",
               "bench", "lamp", "street", "sidewalk", "road", "table", "chair", "sofa", "car", "tree", "house", "door",
               "wall", "window", "kitchen", "stove", "fridge", "counter", "bed", "building", "shop", "park")


def handleable(name: str, worn: set[str] | None = None) -> bool:
    """Can a character pick this up and hand it over? Not clothing, furniture or places, and not something a
    character wears (``worn``: the cast's accessories)."""
    n = name.lower().strip()
    if not n or n in (worn or set()):
        return False
    head = re.sub(r"[^a-z ]+", " ", n).split()
    return bool(head) and head[-1] not in NOT_HANDLED and head[-1].rstrip("s") not in NOT_HANDLED


def run_inventory(shots: list[dict[str, Any]]) -> None:
    """Make the business of a whole film consistent (in place) and record who holds what as each shot starts.

    *shots*: ``[{"cast": [ids], "business": {cid: biz}}]``; each gets ``"holding": {object: cid}`` (at its start,
    only holders in the shot) and repaired ``business``."""
    holding: dict[str, str] = {}
    for sh in shots:
        cast = sh["cast"]
        biz = sh.setdefault("business", {})
        for cid, b in list(biz.items()):  # "asks for money to give to Mr. Walter" (who is not here): an intention
            if b["do"] == "give" and (b.get("to") not in cast or b.get("to") == cid):
                del biz[cid]
        for cid, b in list(biz.items()):
            obj = b["object"]
            owner = holding.get(obj)
            if b["do"] == "grab" and owner in cast and owner != cid:
                # taking it from someone who has it = them handing it over (unless they are busy with something else)
                if owner not in biz or (biz[owner]["do"] == "hold" and biz[owner]["object"] == obj):
                    biz[owner] = {"do": "give", "object": obj, "to": cid}
                    del biz[cid]
            elif b["do"] in ("give", "drop", "place", "throw", "use", "hold") and owner != cid:
                holding[obj] = cid  # they have it as the shot starts (the story implies it)
            if b["do"] == "give" and (b.get("to") not in cast or b.get("to") == cid):
                b["do"] = "hold"
                b.pop("to", None)
        sh["holding"] = {o: c for o, c in holding.items() if c in cast}
        for cid, b in biz.items():
            obj = b["object"]
            if b["do"] in ("grab", "use", "hold"):
                holding[obj] = cid
            elif b["do"] == "give":
                holding[obj] = b["to"]
            elif b["do"] in ("drop", "place", "throw"):
                holding.pop(obj, None)
