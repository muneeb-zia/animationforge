"""AnimationForge API — live project events over Server-Sent Events (SSE).

``GET /api/v1/projects/{id}/events`` streams what is happening to a project as it happens: provider
progress (``job.progress``), fallbacks (``provider.fallback``), pipeline stages and approval gates.
It replaces polling ``/status`` for anything that wants smooth progress.

SSE rather than WebSockets because the traffic is one-way, it works through plain HTTP proxies, and the
browser's ``EventSource`` reconnects automatically. ``EventSource`` cannot set headers, so the API key may
be passed as ``?api_key=`` (the same convention the media endpoints already use).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.events import hub, sse_stream
from core.models import Project
from core.security import require_api_key

router = APIRouter(tags=["events"])


@router.get("/api/v1/projects/{project_id}/events", dependencies=[Depends(require_api_key)])
async def project_events(project_id: str, request: Request, db: AsyncSession = Depends(get_db)) -> StreamingResponse:
    try:
        pid = uuid.UUID(project_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Project not found") from exc
    if await db.get(Project, pid) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return StreamingResponse(
        sse_stream(hub, project_id, request.is_disconnected),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"})
