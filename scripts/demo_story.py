"""Load a hand-written, three-act demo story into AnimationForge.

"The Night Pip Kept the Lights On" — ~66 s, 3 characters, 3 scenes, 12 shots.

Usage (server must be running, e.g. via run.bat):
    python scripts/demo_story.py              # create project, load story, stop at the story gate
    python scripts/demo_story.py --auto       # also approve every gate and wait for the final MP4
    python scripts/demo_story.py --auto --draft   # same, but fast 480p draft render
    python scripts/demo_story.py --auto --3d      # the Phase 2 acceptance film: 3D (Blender), 720p final
Options: --base http://127.0.0.1:8000  --api-key KEY  --voice-off
"""

from __future__ import annotations

import argparse
import sys
import time

import httpx

BRIEF = (
    "Pip, an old repair robot due to be retired, proves his worth when a city-wide blackout hits. "
    "A warm three-act story: a workshop farewell, a dark city at night, and a bright new morning."
)

CHARACTERS = [
    {"id": "pip", "name": "Pip", "role": "hero", "kind": "robot", "voice": "male",
     "description": "Dented, kind old repair robot with a warm amber glow.",
     "personality": "humble, stubbornly hopeful",
     "colors": {"primary": "#F2A33A", "secondary": "#2B2D42", "accent": "#FFE29A"}, "accessories": []},
    {"id": "amara", "name": "Dr. Amara", "role": "mentor", "kind": "human", "voice": "female",
     "description": "Brilliant engineer who built Pip and must decommission him.",
     "personality": "warm, tired, secretly sentimental",
     "colors": {"primary": "#3A86FF", "secondary": "#1B263B", "accent": "#FFBE0B"},
     "accessories": ["glasses"]},
    {"id": "juno", "name": "Juno", "role": "sidekick", "kind": "creature", "voice": "neutral",
     "description": "Curious little lab creature who adores Pip.",
     "personality": "excitable, brave when it counts",
     "colors": {"primary": "#8338EC", "secondary": "#22223B", "accent": "#06D6A0"}, "accessories": []},
]

SCENES = [
    {"id": "workshop", "name": "The Workshop", "environment": "lab", "time_of_day": "evening",
     "description": "A cluttered repair lab at sunset, benches full of half-fixed gadgets.",
     "props": ["lamp", "box", "clock", "laptop"]},
    {"id": "blackout", "name": "Blackout City", "environment": "city", "time_of_day": "night",
     "description": "A skyline plunged into darkness, only stars overhead.",
     "props": ["lamp", "box"]},
    {"id": "dawn", "name": "New Morning", "environment": "park", "time_of_day": "morning",
     "description": "A bright park at sunrise as the city wakes up.",
     "props": ["plant", "flower", "ball"]},
]


def P(cid, pos, action="idle", emotion="neutral"):
    return {"character_id": cid, "position": pos, "action": action, "emotion": emotion}


def L(cid, text):
    return {"character_id": cid, "text": text}


SHOTS = [
    # ── ACT I: the farewell ──
    {"scene_id": "workshop", "duration": 5, "camera": "push_in", "beat": "Pip works late, unaware of his fate",
     "characters": [P("pip", "center", "walk_in", "happy"), P("juno", "right", "wave", "excited")],
     "dialogue": [L("juno", "Pip! You fixed every lamp in the whole district again!")]},
    {"scene_id": "workshop", "duration": 6, "camera": "static", "beat": "Dr. Amara delivers the bad news",
     "characters": [P("amara", "left", "think", "sad"), P("pip", "right", "talk", "neutral")],
     "dialogue": [L("amara", "Pip, the city's new smart grid goes live tonight. We won't need repair bots anymore."),
                  L("pip", "I understand. It was an honour to keep the lights on.")]},
    {"scene_id": "workshop", "duration": 5, "camera": "pull_out", "beat": "Juno refuses to accept it",
     "characters": [P("juno", "left", "jump", "surprised"), P("amara", "right", "talk", "sad")],
     "dialogue": [L("juno", "But that's not fair! Pip is the best fixer in the world!")]},
    # ── ACT II: the blackout ──
    {"scene_id": "blackout", "duration": 5, "camera": "pan_right", "beat": "The smart grid fails",
     "characters": [P("amara", "left", "think", "surprised"), P("juno", "right", "idle", "surprised")],
     "dialogue": [L("amara", "The whole grid just crashed. Every light in the city is out!")]},
    {"scene_id": "blackout", "duration": 6, "camera": "push_in", "beat": "Everyone panics; Pip steps up",
     "characters": [P("amara", "left", "talk", "sad"), P("pip", "right", "talk", "excited")],
     "dialogue": [L("amara", "The new system can't restart itself. We have no manual backup."),
                  L("pip", "I do. I remember every wire by heart.")]},
    {"scene_id": "blackout", "duration": 5, "camera": "pan_left", "beat": "Pip and Juno race to the substation",
     "characters": [P("pip", "center", "walk_in", "excited"), P("juno", "right", "jump", "excited")],
     "dialogue": [L("juno", "Hurry, Pip! The whole city is counting on you!")]},
    {"scene_id": "blackout", "duration": 6, "camera": "push_in", "beat": "Darkest moment: the last fuse",
     "characters": [P("pip", "left", "think", "sad"), P("juno", "right", "talk", "surprised")],
     "dialogue": [L("pip", "The last fuse is burnt out. I have nothing to replace it with."),
                  L("juno", "Use your own glow, Pip. You were always bright enough!")]},
    {"scene_id": "blackout", "duration": 6, "camera": "pull_out", "beat": "Pip sacrifices his glow and relights the city",
     "characters": [P("pip", "center", "celebrate", "excited"), P("juno", "right", "wave", "happy")],
     "dialogue": [L("pip", "Here goes everything. Light, come back!")]},
    # ── ACT III: the new morning ──
    {"scene_id": "dawn", "duration": 6, "camera": "static", "beat": "Dawn: the city is saved",
     "characters": [P("amara", "left", "wave", "happy"), P("pip", "right", "idle", "happy")],
     "dialogue": [L("amara", "You saved millions of people last night, and you did it without any code.")]},
    {"scene_id": "dawn", "duration": 6, "camera": "push_in", "beat": "Amara reverses her decision",
     "characters": [P("amara", "left", "talk", "happy"), P("pip", "right", "talk", "surprised")],
     "dialogue": [L("amara", "I'm cancelling your retirement. The city needs you, and so do I."),
                  L("pip", "Then I'll gladly stay. Someone has to keep the lights on.")]},
    {"scene_id": "dawn", "duration": 5, "camera": "pan_right", "beat": "Joy and friendship",
     "characters": [P("juno", "left", "jump", "excited"), P("pip", "center", "celebrate", "happy"),
                    P("amara", "right", "wave", "happy")],
     "dialogue": [L("juno", "I knew it! Best team in the whole city!")]},
    {"scene_id": "dawn", "duration": 5, "camera": "pull_out", "beat": "Closing image",
     "characters": [P("pip", "center", "wave", "happy"), P("juno", "left", "idle", "happy"),
                    P("amara", "right", "idle", "happy")],
     "dialogue": [L("pip", "Old, dented, and still shining. Not a bad ending.")]},
]

STORYBOARD = {
    "title": "The Night Pip Kept the Lights On",
    "logline": "An old repair robot about to be retired saves a blacked-out city and earns his place forever.",
    "style_guide": {"style": "warm storybook 2D animation", "mood": "hopeful, bittersweet"},
    "music": {"mood": "dramatic", "tempo": 96},
    "characters": CHARACTERS, "scenes": SCENES, "shots": SHOTS,
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--api-key", default="")
    ap.add_argument("--auto", action="store_true", help="approve all gates and wait for the MP4")
    ap.add_argument("--draft", action="store_true", help="fast 480p draft render")
    ap.add_argument("--voice-off", action="store_true")
    ap.add_argument("--3d", dest="three_d", action="store_true",
                    help="render in 3D with Blender (style 'friendly 3D cartoon') instead of the 2D storybook look")
    a = ap.parse_args()
    style = "friendly 3D cartoon, Pixar-like" if a.three_d else "warm storybook 2D animation"

    headers = {"X-API-Key": a.api_key} if a.api_key else {}
    c = httpx.Client(base_url=a.base, headers=headers, timeout=60)
    api = "/api/v1/projects"
    total = round(sum(s["duration"] for s in SHOTS))

    try:
        p = c.post(api, json={
            "name": "The Night Pip Kept the Lights On", "brief": BRIEF, "duration_seconds": total,
            "style": style, "audience": "families", "voice": not a.voice_off,
            "music": True}).raise_for_status().json()
    except httpx.HTTPError as exc:
        print(f"Cannot reach the server at {a.base}: {exc}\nStart it with run.bat first.")
        return 1
    pid = p["id"]
    c.post(f"{api}/{pid}/generate", json={
        "quality": "preview" if a.draft else "final",
        "resolution": "854x480" if a.draft else "1280x720", "auto_approve": False}).raise_for_status()
    print(f"Project {pid} created — waiting for the story stage…")

    while True:  # wait for the story gate, then replace the AI draft with the hand-written story
        s = c.get(f"{api}/{pid}/status").json()
        if s["awaiting"] == "story":
            break
        if s["run_state"] == "failed":
            print("Failed:", s["error"])
            return 1
        time.sleep(1)
    r = c.put(f"{api}/{pid}/storyboard", json=STORYBOARD)
    r.raise_for_status()
    print(f"Story loaded: {len(SHOTS)} shots, 3 characters, 3 scenes, ~{total}s.")
    ui = f"{a.base}/#p={pid}"

    if not a.auto:
        print(f"\nOpen {ui}\nReview the storyboard, then approve each stage in the UI.")
        return 0

    t0, last = time.time(), None
    while True:
        s = c.get(f"{api}/{pid}/status").json()
        if (s["run_state"], s["step_label"]) != last:
            last = (s["run_state"], s["step_label"])
            print(f"{time.time() - t0:6.0f}s  {s['progress']:4.0%}  {s['step_label']}")
        if s["run_state"] == "awaiting_approval":
            c.post(f"{api}/{pid}/artifacts/{s['awaiting']}/approve").raise_for_status()
        elif s["run_state"] == "completed":
            print(f"\nDone! {s['final_output']['duration']:.1f}s film in {time.time() - t0:.0f}s.\nWatch/download: {ui}")
            print(f"File: data/projects/{pid}/{s['final_output']['video']}")
            return 0
        elif s["run_state"] == "failed":
            print("Failed:", s["error"])
            return 1
        time.sleep(1.5)


if __name__ == "__main__":
    sys.exit(main())
