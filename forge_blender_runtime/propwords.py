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
    (("cake", "cupcake", "pie", "dessert", "pancake", "cookie", "donut", "doughnut"), "cake"),
    (("bread", "loaf", "baguette", "croissant", "sandwich", "burger", "pizza"), "bread"),
    (("fruit", "apple", "banana", "orange", "lemon", "vegetable", "carrot", "tomato", "onion"), "fruit"),
    (("bottle", "jar", "sauce", "ketchup", "wine", "juice", "milk", "oil"), "bottle"),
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
TABLETOP = frozenset({"bowl", "plate", "utensil", "pan", "pot", "cake", "bread", "fruit", "bottle", "cup", "flask"})


def _pattern(word: str) -> re.Pattern[str]:
    return re.compile(r"\b" + re.escape(word).replace(r"\ ", r"\s+") + r"(?:e?s)?\b")


_COMPILED = [(tuple(_pattern(w) for w in words), kind) for words, kind in PROP_WORDS]


def classify(raw: str) -> str | None:
    """The builder kind for a prop description, or ``None`` when we have no builder for it."""
    text = str(raw or "").lower()
    for patterns, kind in _COMPILED:
        if any(p.search(text) for p in patterns):
            return kind
    return None


KINDS: tuple[str, ...] = tuple(dict.fromkeys(kind for _, kind in PROP_WORDS))
