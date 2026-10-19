"""AnimationForge core — custom exception hierarchy."""

from __future__ import annotations

from typing import Any


class AnimationForgeError(Exception):
    """Base exception for all AnimationForge errors."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details = details or {}


# ── Provider / MCP errors ───────────────────────────────


class ProviderError(AnimationForgeError):
    """An MCP provider returned an error or is unreachable."""


class ProviderNotFoundError(ProviderError):
    """No provider is registered for the requested capability."""


class ProviderHealthError(ProviderError):
    """A provider failed its health check."""


class ProviderInvocationError(ProviderError):
    """A provider's invoke() call failed."""


class LicenseViolationError(ProviderError):
    """A provider/model/asset was enabled against the licence policy (architecture §3)."""


# ── Pipeline / orchestration errors ─────────────────────


class PipelineError(AnimationForgeError):
    """Something went wrong in the animation pipeline."""


class StageFailedError(PipelineError):
    """A specific pipeline stage failed after exhausting retries."""


# ── Validation errors ───────────────────────────────────


class ValidationError(AnimationForgeError):
    """Input or schema validation failed."""


# ── Storage errors ──────────────────────────────────────


class StorageError(AnimationForgeError):
    """MinIO / object-storage operation failed."""


# ── Not found ───────────────────────────────────────────


class NotFoundError(AnimationForgeError):
    """Requested resource does not exist."""
