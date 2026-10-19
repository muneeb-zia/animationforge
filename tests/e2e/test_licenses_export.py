"""Every export ships LICENSES.json (architecture §3): what was used, under which licence."""

from __future__ import annotations

import json

import pytest

from tests.e2e.test_pipeline import BRIEF, wait_for

pytestmark = pytest.mark.e2e


async def test_export_includes_licenses_json(client):
    pid = (await client.post("/api/v1/projects", json={**BRIEF, "duration_seconds": 6})).json()["id"]
    await client.post(f"/api/v1/projects/{pid}/generate",
                      json={"quality": "preview", "resolution": "320x180", "auto_approve": True})
    s = await wait_for(client, pid, lambda s: s["run_state"] == "completed")

    path = s["final_output"].get("licenses")
    assert path and path.endswith("LICENSES.json")
    body = await client.get(f"/api/v1/projects/{pid}/files/{path}")
    assert body.status_code == 200
    rep = json.loads(body.content)

    assert rep["commercial_mode"] is True and rep["violations"] == []
    names = {c["name"]: c for c in rep["components"]}
    # one entry per provider that actually served this run, with a real (non-unknown) licence
    assert {"procedural2d", "ffmpeg", "template_story"} <= set(names)
    assert all(c["license_class"] != "unknown" for c in rep["components"])
    assert names["ffmpeg"]["license_class"] == "copyleft"
