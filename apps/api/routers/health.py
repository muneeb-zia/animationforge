"""AnimationForge API — health, providers and metrics endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import case, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.deps import get_registry, get_router
from apps.api.schemas import HealthResponse
from core.config import get_settings
from core.database import get_db, get_session_factory
from core.models import ProviderMetric
from core.security import require_api_key
from core.storage import storage_health
from forge_gateway.registry import MCPRegistry
from forge_gateway.router import MCPRouter
from services.orchestrator.policies import CAPABILITY_POLICY

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check(mcp_router: MCPRouter = Depends(get_router)) -> HealthResponse:
    """Aggregate health. Redis/MinIO only count when the deployment actually uses them."""
    settings = get_settings()

    db_status = "healthy"
    try:
        async with get_session_factory()() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        db_status = f"unhealthy: {exc}"

    redis_status = "not_used"
    if settings.job_runner == "celery":
        try:
            import redis.asyncio as aioredis

            r = aioredis.from_url(settings.redis_url)
            await r.ping()
            await r.aclose()
            redis_status = "healthy"
        except Exception as exc:
            redis_status = f"unhealthy: {exc}"

    minio_status = "not_used"
    if settings.storage_backend == "minio":
        minio_status = storage_health().get("status", "unknown")

    providers = await mcp_router.health_all()
    core_ok = all(s in ("healthy", "not_used") for s in (db_status, redis_status, minio_status))
    # The pipeline can run as long as render + mux + a story provider (template) are healthy.
    essentials = all(providers.get(p, {}).get("status") == "healthy"
                     for p in ("procedural2d", "ffmpeg", "template_story"))
    return HealthResponse(
        status="healthy" if core_ok and essentials else "degraded", version="0.2.0",
        database=db_status, redis=redis_status, minio=minio_status, providers=providers)


@router.get("/api/v1/providers", dependencies=[Depends(require_api_key)])
async def list_providers(registry: MCPRegistry = Depends(get_registry),
                         mcp_router: MCPRouter = Depends(get_router)) -> dict[str, Any]:
    health = await mcp_router.health_all()
    return {
        "providers": [{**p, "health": health.get(p["name"], {})} for p in registry.list_providers()],
        "policy": CAPABILITY_POLICY,
        "worker_tier": registry.worker_tier.name,
        "breakers": mcp_router.breakers.snapshot(),  # closed / open / half_open per provider
        "stats": mcp_router.stats(),
    }


@router.get("/api/v1/providers/metrics", dependencies=[Depends(require_api_key)])
async def provider_metrics(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    """Per provider+capability benchmark: calls, success rate, latency."""
    q = (select(ProviderMetric.provider, ProviderMetric.capability, func.count(),
                func.sum(case((ProviderMetric.success.is_(True), 1), else_=0)),
                func.avg(ProviderMetric.latency_ms), func.max(ProviderMetric.latency_ms))
         .group_by(ProviderMetric.provider, ProviderMetric.capability))
    rows = (await db.execute(q)).all()
    return [{"provider": r[0], "capability": r[1], "calls": r[2], "successes": int(r[3] or 0),
             "success_rate": round((r[3] or 0) / r[2], 3), "avg_latency_ms": round(float(r[4] or 0)),
             "max_latency_ms": r[5]} for r in rows]
