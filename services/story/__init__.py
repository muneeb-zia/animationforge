"""AnimationForge story service — brief -> validated storyboard."""

from __future__ import annotations

import json
from typing import Any

from services.motion.vocabulary import ACTION_WORDS
from services.story.schemas import Storyboard, coerce_storyboard, template_storyboard

SYSTEM_PROMPT = """You are a senior animation story artist. Turn the client's brief into a short
animated film storyboard. Reply with ONE JSON object and nothing else.

Schema (use exactly these keys and allowed values):
{
  "title": "short title",
  "logline": "one sentence",
  "style_guide": {"style": "visual style", "mood": "warm"},
  "music": {"mood": "upbeat|calm|dramatic|playful|mysterious", "tempo": 110},
  "characters": [
    {"id": "hero", "name": "Name", "role": "protagonist", "kind": "robot|human|creature",
     "description": "look and personality", "personality": "traits",
     "colors": {"primary": "#RRGGBB", "secondary": "#RRGGBB", "accent": "#RRGGBB"},
     "voice": "male|female|neutral", "accessories": ["apron"]},
    {"id": "customer", "name": "Name", "role": "supporting", "kind": "human",
     "description": "look", "personality": "traits", "colors": {"primary": "#RRGGBB",
     "secondary": "#RRGGBB", "accent": "#RRGGBB"}, "voice": "female", "accessories": []}
  ],
  "scenes": [
    {"id": "main", "name": "Scene name", "description": "what we see",
     "environment": "cafe|office|street|home|park|space|lab|city|generic",
     "time_of_day": "morning|day|evening|night", "props": ["coffee cup", "plant"]}
  ],
  "shots": [
    {"scene_id": "main", "duration": 4, "camera": "static|push_in|pull_out|pan_left|pan_right",
     "beat": "what happens",
     "characters": [{"character_id": "hero", "position": "left",
                     "action": "ACTIONS",
                     "emotion": "happy|neutral|surprised|sad|excited"},
                    {"character_id": "customer", "position": "right", "action": "talk",
                     "emotion": "surprised"}],
     "dialogue": [{"character_id": "customer", "text": "A short spoken line."},
                  {"character_id": "hero", "text": "A short reply."}]}
  ]
}

Rules: exactly 2 or 3 characters (a hero plus at least one other character so they can talk to each
other), 1-3 scenes, {shots} shots, total duration about {duration} seconds. Every character who speaks
in a shot must also appear in that shot's "characters" list. Choose the scene environment that matches
the brief (coffee shop = cafe, laptop work = office, outdoors = park, etc.) and vary camera moves and
character actions between shots (an action is one word from the list; use the one closest to what the
character does: "drink" for sipping coffee, "pick_up" for grabbing something, "run_in" for rushing in). The film must have a clear beginning, problem, and happy ending.
Every shot needs a beginning-middle-end feel across the film. Keep dialogue short (max 14 words
per line, 1-2 lines per shot). Use ids exactly as defined. Use the brand colours for the hero."""


def build_messages(brief: dict[str, Any], duration: float, feedback: str = "") -> list[dict[str, str]]:
    shots = max(3, min(10, round(duration / 4)))
    system = (SYSTEM_PROMPT.replace("{shots}", str(shots)).replace("{duration}", str(int(duration)))
              .replace('"ACTIONS"', '"' + "|".join(ACTION_WORDS) + '"'))
    brand = brief.get("brand") or {}
    user = {
        "project_name": brief.get("project_name"),
        "brief": brief.get("brief") or brief.get("text"),
        "style": brief.get("style"),
        "audience": brief.get("audience"),
        "tone": brand.get("tone"),
        "brand_colors": brand.get("colors"),
        "duration_seconds": duration,
    }
    content = json.dumps({k: v for k, v in user.items() if v}, ensure_ascii=False)
    if feedback:
        content += f"\n\nThe client rejected the previous draft. Apply this feedback:\n{feedback}"
    return [{"role": "system", "content": system}, {"role": "user", "content": content}]


__all__ = ["Storyboard", "build_messages", "coerce_storyboard", "template_storyboard"]
