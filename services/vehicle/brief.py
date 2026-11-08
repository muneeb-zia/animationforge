"""A plain-language brief -> a vehicle shot spec ("a red coupe drifting down a mountain road at night").

Deterministic keyword rules, not a language model: the same words always give the same shot, it works offline with
no GPU, and every decision is explainable. Brand and franchise names are *recognised* so the user is understood
("Toyota AE86" means a small 80s hatchback) but are never reproduced: the car is a generic silhouette with no logos,
and the response says so (``notes``). That keeps the product clear of trademark and copyright problems.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from typing import Any

MIN_SECONDS, MAX_SECONDS = 3.0, 90.0

# word -> body type. Model names stand for the *shape* the user means.
BODIES: dict[str, tuple[str, ...]] = {
    "hatchback": ("hatchback", "hatch", "ae86", "hachi-roku", "hachiroku", "corolla", "civic", "golf", "kei car",
                  "80s", "eighties", "retro car", "old school", "jdm", "initial d"),
    "coupe": ("coupe", "coupé", "sports car", "sportscar", "supercar", "supra", "skyline", "gt-r", "gtr", "rx-7",
              "rx7", "silvia", "s13", "s14", "s15", "180sx", "mustang", "camaro", "porsche", "ferrari", "lamborghini",
              "mclaren", "nsx", "s2000", "miata", "mx-5", "racing car", "race car", "gt car", "muscle car"),
    "sedan": ("sedan", "saloon", "limousine", "limo", "taxi", "cab", "police car", "family car"),
    "suv": ("suv", "jeep", "4x4", "off-road", "offroad", "pickup", "pick-up", "truck", "van", "land cruiser", "rally"),
}
VEHICLE_WORDS = ("car", "cars", "vehicle", "automobile", "hatchback", "coupe", "sedan", "suv", "jeep", "truck",
                 "pickup", "van", "supercar", "sportscar", "race car", "racing car", "drift car", "taxi")
BRANDS = ("toyota", "honda", "nissan", "mazda", "subaru", "mitsubishi", "suzuki", "datsun", "ford", "chevrolet",
          "chevy", "dodge", "porsche", "ferrari", "lamborghini", "mclaren", "bmw", "mercedes", "audi", "volkswagen",
          "vw", "tesla", "lexus", "jaguar", "aston martin", "bugatti", "koenigsegg", "ae86", "initial d",
          "fast and furious", "mario kart", "need for speed", "gran turismo")
COLORS: dict[str, str] = {
    "white": "#F2F2F0", "black": "#1B1B1F", "red": "#C62828", "blue": "#1E5BC6", "navy": "#1B2A5A",
    "green": "#2E7D32", "yellow": "#F2C230", "orange": "#EF6C00", "silver": "#B8BDC4", "grey": "#7A7F87",
    "gray": "#7A7F87", "purple": "#6A3FA0", "pink": "#E26A9E", "teal": "#1C8C8C", "gold": "#C9A227",
    "brown": "#6D4C41", "maroon": "#7B1E2B", "cyan": "#22B8CF", "lime": "#7CB342",
}
DEFAULT_PAINT = {"hatchback": ("#F2F2F0", "#16161A"), "coupe": ("#C62828", None), "sedan": ("#B8BDC4", None),
                 "suv": ("#2E5E3A", None)}
TIMES = (("night", ("night", "midnight", "after dark", "moonlit", "neon")),
         ("evening", ("dusk", "sunset", "evening", "golden hour", "twilight", "sundown")),
         ("morning", ("dawn", "sunrise", "morning", "daybreak")),
         ("day", ("daytime", "noon", "midday", "afternoon", "sunny", "bright day", "in the day")))
DRIFT_WORDS = ("drift", "drifting", "drifts", "slide", "sliding", "powerslide", "touge", "tandem", "oversteer",
               "sideways", "drifted")
MODES = (("drift", DRIFT_WORDS),
         ("race", ("race", "races", "raced", "racing", "speed", "speeds", "speeding", "sprint", "sprints", "chase",
                   "chases", "fast", "full throttle", "flat out", "overtake", "overtakes", "zoom", "zooms")),
         ("cruise", ("cruise", "cruising", "drive along", "driving along", "road trip", "leisurely", "slowly",
                     "relaxed")))
CAMERAS = (("aerial", ("aerial", "drone", "overhead", "bird's eye", "from above", "top-down", "top down")),
           ("front_low", ("front view", "head-on", "head on", "from the front", "low front")),
           ("side_track", ("side view", "side-on", "tracking shot", "profile shot", "from the side")),
           ("roadside", ("roadside", "fly-by", "flyby", "fly by", "pass by")),
           ("chase", ("chase cam", "chase camera", "behind the car", "from behind", "follow cam", "following")),
           ("rear_low", ("rear view", "rear low", "low rear")))
STYLES = (("toon", ("toon", "anime", "cel", "cel-shaded", "cel shaded", "cartoon outline")),
          ("clay", ("clay", "claymation", "plasticine")))
LOCATIONS = (("city", ("city", "downtown", "street", "streets", "urban", "neon", "tokyo", "skyscraper", "skyscrapers",
                        "metropolis", "new york", "shibuya", "night city", "town")),
             ("desert", ("desert", "canyon", "dunes", "sand", "sandy", "mesa", "nevada", "arizona", "outback", "sahara",
                         "route 66", "badlands")),
             ("snow", ("snow", "snowy", "winter", "ice", "icy", "alps", "alpine", "frozen", "blizzard", "glacier")),
             ("coast", ("coast", "coastal", "beach", "seaside", "ocean", "sea", "cliff", "cliffs", "shore", "bay",
                        "island", "harbour", "harbor")),
             ("mountain", ("mountain", "mountains", "touge", "mountain pass", "hills", "hillside", "forest")))
PERSON_WORDS = ("robot", "chef", "boy", "girl", "man", "woman", "kid", "child", "customer", "boss", "teacher",
                "student", "dialogue", "says", "said", "conversation", "talks", "talking", "story about", "dog", "cat")
NUMBER_WORDS = {"one": 1, "single": 1, "two": 2, "three": 3, "four": 4}


@dataclass
class VehicleBrief:
    body: str = "hatchback"
    car_model: str | None = None   # a model the user installed under assets_library/cars/<name>/
    color: str = "#F2F2F0"
    stripe: str | None = None
    spoiler: bool = False
    time_of_day: str = "evening"
    location: str = "mountain"
    mode: str = "drift"
    camera: str = "cinematic"
    style: str = "pixar_like"
    duration_s: float = 6.0
    corners: int = 2
    hairpin: bool = False
    slowmo: bool = True
    physics: bool = False
    duel: bool = False
    rival_model: str | None = None
    drift_angle_deg: float = 34.0
    seed: int = 0
    title: str = "Mountain drift"
    notes: list[str] = field(default_factory=list)
    found: set[str] = field(default_factory=set)   # fields the words actually chose (not defaults)

    def spec(self) -> dict[str, Any]:
        """The ``VehicleSpec`` fields (no title/notes; no stripe when there is none)."""
        d = asdict(self)
        d.pop("title")
        d.pop("notes")
        d.pop("found")
        if d["stripe"] is None:
            d.pop("stripe")
        if d["car_model"] is None:
            d.pop("car_model")
        if not d["physics"]:
            d.pop("physics")
        if not d["duel"]:
            d.pop("duel")
        if d["rival_model"] is None:
            d.pop("rival_model")
        if d["location"] == "mountain":  # the original location: absent, so earlier shots keep their cache keys
            d.pop("location")
        return d


def _has(text: str, words: tuple[str, ...]) -> bool:
    return any(re.search(r"(?<![a-z0-9])" + re.escape(w.strip()) + r"(?![a-z0-9])", text) for w in words)


def looks_like_vehicle_brief(text: str) -> bool:
    """True when the brief is about a vehicle shot rather than a story with characters: a vehicle word, and either
    an action that only makes sense for one (drift, race...) or a brand/model, and no people or dialogue."""
    t = " " + re.sub(r"\s+", " ", text.lower()) + " "
    named_body = any(_has(t, w) for w in BODIES.values())
    if not (_has(t, VEHICLE_WORDS) or _has(t, BRANDS) or named_body):
        return False
    if _has(t, PERSON_WORDS):
        return False
    action = _has(t, DRIFT_WORDS) or _has(t, MODES[1][1]) or _has(t, ("road", "mountain", "highway", "pass", "track"))         or any(_has(t, words) for _, words in LOCATIONS)
    return action or _has(t, BRANDS)


def parse(text: str, *, duration_s: float | None = None, style: str = "",
          overrides: dict[str, Any] | None = None) -> VehicleBrief:
    t = " " + re.sub(r"\s+", " ", text.lower()) + " "
    b = VehicleBrief()
    notes = b.notes
    for body, words in BODIES.items():
        if _has(t, words):
            b.body = body
            b.found.add("body")
            break
    else:
        notes.append("No car type found: using a small hatchback.")
    named = sorted(w for w in BRANDS if _has(t, (w,)))
    if named:
        notes.append("Brand/franchise names (" + ", ".join(named) + ") are understood as a body shape only: the car is "
                     "a generic design with no logos, badges or characters from any brand or franchise.")
    paint, stripe = DEFAULT_PAINT[b.body]
    chosen = next((w for w in COLORS if _has(t, (w,))), None)
    if chosen:
        paint = COLORS[chosen]
        b.found.add("color")
        stripe = "#16161A" if chosen == "white" and b.body == "hatchback" else None
    b.color, b.stripe = paint, stripe
    b.spoiler = _has(t, ("spoiler", "wing", "body kit", "bodykit", "tuned", "modified")) or b.body == "coupe"
    for tod, words in TIMES:
        if _has(t, words):
            b.time_of_day = tod
            b.found.add("time_of_day")
            break
    for loc, words in LOCATIONS:
        if _has(t, words):
            b.location = loc
            b.found.add("location")
            break
    for mode, words in MODES:
        if _has(t, words):
            b.mode = mode
            b.found.add("mode")
            break
    for cam, words in CAMERAS:
        if _has(t, words):
            b.camera = cam
            b.found.add("camera")
            break
    for st, words in STYLES:
        if _has(t, words):
            b.style = st
            b.found.add("style")
            break
    else:
        if re.search(r"\btoon\b|anime|\bcel\b", style.lower()):
            b.style = "toon"
            b.found.add("style")
        elif "clay" in style.lower():
            b.style = "clay"
            b.found.add("style")
    d = float(duration_s) if duration_s else 6.0
    m = re.search(r"(\d+(?:\.\d+)?)\s*-?\s*(?:s|sec|secs|second|seconds)\b", t)
    if m:
        d = float(m.group(1))
        b.found.add("duration_s")
    if not MIN_SECONDS <= d <= MAX_SECONDS:
        clipped = min(MAX_SECONDS, max(MIN_SECONDS, d))
        notes.append(f"A vehicle shot runs {MIN_SECONDS:g}-{MAX_SECONDS:g} s: {d:g} s was changed to {clipped:g} s.")
        d = clipped
    b.duration_s = round(d, 2)
    if _has(t, ("no slow motion", "without slow motion", "no slow-mo", "no slowmo", "real time", "no speed ramp")):
        b.slowmo = False
        b.found.add("slowmo")
    elif _has(t, ("slow motion", "slow-motion", "slow mo", "slow-mo", "slowmo", "speed ramp", "bullet time")):
        b.slowmo = True
        b.found.add("slowmo")
    b.hairpin = _has(t, ("hairpin", "switchback", "tight corner"))
    if b.hairpin:
        b.found.add("hairpin")
    b.corners = 2 if d < 9 else 3 if d < 14 else 4
    if b.mode == "cruise":
        b.corners = 1
    m = re.search(r"(\d|one|single|two|three|four)\s+(?:sharp\s+|tight\s+|big\s+)?(?:corner|corners|turn|turns|bend|bends)",
                  t)
    if m:
        b.corners = max(0, min(4, int(m.group(1)) if m.group(1).isdigit() else NUMBER_WORDS[m.group(1)]))
        b.found.add("corners")
    b.seed = int(hashlib.sha256(re.sub(r"\W+", " ", t).strip().encode()).hexdigest(), 16) % 1000
    stop = {"a", "an", "the", "of", "in", "on", "at", "through", "down", "along"}
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in stop]
    b.title = " ".join(words[:5]).capitalize() or "Vehicle shot"
    for key, value in (overrides or {}).items():
        if hasattr(b, key) and value is not None and key not in ("notes", "title"):
            setattr(b, key, value)
    return b
