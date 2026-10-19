"""Golden regression tests: deterministic outputs must not drift unintentionally.

Regenerate intentionally with:  python tests/golden/test_golden.py --update
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from services.render.characters import make_identity  # noqa: E402
from services.shot import build_timeline  # noqa: E402
from services.story.schemas import template_storyboard  # noqa: E402

pytestmark = pytest.mark.golden
GOLD = Path(__file__).parent / "golden.json"


def produce() -> dict:
    sb = template_storyboard("A cheerful barista robot saves a busy morning with fast coffee.",
                             duration=15, brand_colors=["#FF7A00", "#111111"], title="Coffee Rush")
    ids = {c.id: make_identity(c.model_dump()).to_dict() for c in sb.characters}
    tl = build_timeline(sb, ids, width=1280, height=720, fps=24)
    return {"story": sb.model_dump(), "characters": ids,
            "shot_plan": [{k: s[k] for k in ("id", "scene_id", "start", "duration", "camera")}
                          for s in tl["shots"]]}


def test_matches_golden():
    assert GOLD.exists(), "run: python tests/golden/test_golden.py --update"
    assert produce() == json.loads(GOLD.read_text(encoding="utf-8"))


if __name__ == "__main__" and "--update" in sys.argv:
    GOLD.write_text(json.dumps(produce(), indent=2, sort_keys=True), encoding="utf-8")
    print("updated", GOLD)
