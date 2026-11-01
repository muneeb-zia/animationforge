"""Story prop words -> the prop builders we have (pure Python; used inside Blender and by the story stage).

A storyboard names props in free text ("soup pot", "burnt spoon", "a stack of pancakes"). ``classify`` maps
that text to one builder *kind* by whole words (so "pan" never matches "pancake" or "panel"), most specific
first ("soup bowl" is a bowl, not a pot). Anything without a builder returns ``None`` and is reported to the
user instead of being silently dropped or faked.
"""

from __future__ import annotations

import re

# (words, kind) — checked in order; the first kind with a matching word wins.
PROP_WORDS: list[tuple[tuple[str, ...], str]] = [
    (("stove", "oven", "cooker", "hob", "burner", "range"), "stove"),
    (("fridge", "refrigerator", "freezer"), "fridge"),
    (("sink", "faucet", "tap"), "sink"),
    (("bowl", "dish"), "bowl"),
    (("plate", "tray", "platter"), "plate"),
    (("spoon", "ladle", "spatula", "whisk", "fork", "knife", "utensil", "chopsticks"), "utensil"),
    (("frying pan", "pan", "skillet", "wok"), "pan"),
    (("pot", "saucepan", "cauldron", "soup", "stew", "kettle", "teapot"), "pot"),
    (("cake", "cupcake", "pie", "dessert", "pancake", "donut", "doughnut"), "cake"),
    (("bread", "loaf", "baguette", "croissant", "sandwich", "burger", "pizza"), "bread"),
    (("fruit", "apple", "banana", "orange", "lemon", "vegetable", "carrot", "tomato", "onion"), "fruit"),
    (("bottle", "jar", "sauce", "ketchup", "wine", "juice", "milk", "oil"), "bottle"),
    (("cookie", "cookies", "biscuit", "biscuits"), "cookie"),  # after the jar: a "cookie jar" is a jar
    (("box", "crate", "package", "parcel", "gift", "present", "carton"), "box"),
    (("ball", "balloon"), "ball"),
    (("plant", "flower", "fern", "vase"), "plant"),
    (("table",), "table"),
    (("chair", "stool", "seat"), "chair"),
    (("lamp", "light"), "lamp"),
    (("computer", "laptop", "monitor", "screen", "desk"), "desk"),
    (("cup", "mug", "coffee", "tea", "glass"), "cup"),
    (("sofa", "couch"), "sofa"),
    (("book", "books", "shelf", "bookshelf"), "shelf"),
    (("tree",), "tree"),
    (("bench",), "bench"),
    (("sign", "board", "menu", "poster"), "sign"),
    (("car", "taxi"), "car"),
    (("flask", "beaker", "potion"), "flask"),
]

# Small things that stand on a counter or a table rather than on the floor.
TABLETOP = frozenset({"bowl", "plate", "utensil", "pan", "pot", "cake", "cookie", "bread", "fruit", "bottle", "cup",
                      "flask"})


def _pattern(word: str) -> re.Pattern[str]:
    return re.compile(r"\b" + re.escape(word).replace(r"\ ", r"\s+") + r"(?:e?s)?\b")


_COMPILED = [(tuple(_pattern(w) for w in words), kind) for words, kind in PROP_WORDS]


def classify(raw: str) -> str | None:
    """The builder kind for a prop description, or ``None`` when we have no builder for it."""
    text = re.sub(r"[_\-/]+", " ", str(raw or "").lower())   # ids like "soup_pot" and "frying-pan" are words
    for patterns, kind in _COMPILED:
        if any(p.search(text) for p in patterns):
            return kind
    return None


KINDS: tuple[str, ...] = tuple(dict.fromkeys(kind for _, kind in PROP_WORDS))


# Words that, found in a story's beats and dialogue, reliably mean "this object is in the scene". A smaller, safer list
# than PROP_WORDS: "light", "present", "tap", "range", "board", "seat", "oil", "glass" and "dish" are everyday words
# that are not objects in a sentence like "the boss presents the light-hearted plan".
MENTION_WORDS: tuple[str, ...] = (
    "soup", "stew", "pot", "saucepan", "kettle", "teapot", "pan", "skillet", "wok", "spoon", "ladle", "spatula", "whisk",
    "fork", "knife", "bowl", "plate", "tray", "platter", "stove", "oven", "fridge", "refrigerator", "sink",
    "cake", "cupcake", "pie", "dessert", "cookie", "pancake", "donut", "bread", "loaf", "pizza", "burger", "sandwich",
    "fruit", "apple", "banana", "orange", "carrot", "tomato", "bottle", "jar", "wine", "juice", "milk",
    "box", "crate", "package", "parcel", "gift", "ball", "balloon", "plant", "flower", "vase", "table", "chair", "stool",
    "lamp", "laptop", "computer", "monitor", "desk", "cup", "mug", "coffee", "tea", "sofa", "couch", "book", "books",
    "shelf", "bookshelf", "tree", "bench", "sign", "menu", "poster", "car", "taxi", "flask", "beaker", "potion", "phone",
)
_MENTION = [(w, _pattern(w)) for w in MENTION_WORDS]


def mentioned(text: str, *, limit: int = 8) -> list[str]:
    """Object words a piece of story text names, in order of first appearance, one per prop kind.

    "Bolt stirs the soup with a spoon, then serves the bowl" -> ["soup", "spoon", "bowl"]. A word whose kind was already
    named is skipped, so "soup", "pot" and "stew" give one cooking-pot prop (the kitchen already has one on the cooker)."""
    t = re.sub(r"[_\-/]+", " ", str(text or "").lower())
    found: list[tuple[int, str, str]] = []
    for word, pattern in _MENTION:
        m = pattern.search(t)
        kind = classify(word)
        if m and kind:
            found.append((m.start(), word, kind))
    out, seen = [], set()
    for _, word, kind in sorted(found):
        if kind not in seen:
            seen.add(kind)
            out.append(word)
    return out[:limit]


# What a character holds while doing an action, by the kind of set. ``None`` = nothing in hand.
def held_kind(action: str, template: str, scene_kinds: list[str]) -> str | None:
    """The prop kind a character holds during *action* in a *template* set, given the prop kinds in the scene."""
    pick = next((k for k in ("bowl", "plate", "cake", "bread", "fruit", "cup", "bottle", "box") if k in scene_kinds), None)
    if action == "interact":
        return "utensil" if template in ("kitchen", "home") else None
    if action == "pick_up":
        return pick or ("bowl" if template == "kitchen" else "box")
    if action in ("eat", "drink"):
        return "cup" if action == "drink" and template != "kitchen" else (pick or "bowl")
    if action == "throw":
        return "ball"
    if action == "phone_call":
        return "phone"
    if action == "repair":
        return "utensil"
    if action == "push":
        return "box"
    return None
