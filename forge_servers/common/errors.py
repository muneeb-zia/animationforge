"""Coded tool errors.

The MCP SDK shows a client only the text of an *anticipated* failure (``ToolError``) and hides every
other exception behind ``Error executing tool X``. That is right for security, wrong for operations, so
every tool is wrapped in ``guard``: it converts whatever went wrong into a ``ToolError`` whose text is
``[CODE] short message``. The gateway parses the code (see ``forge_gateway.mcp_provider``) to decide
whether to fall back, whether the breaker should count the failure, and what the user is told.

Messages are bounded and carry no tracebacks; the full traceback goes to the server's stderr log.
"""

from __future__ import annotations

import functools
import logging
import sys
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

from core.errors import ErrorCode, ProviderInvocationError, SandboxViolationError

log = logging.getLogger("forge.tool")
F = TypeVar("F", bound=Callable[..., Awaitable[Any]])

MAX_MESSAGE = 400


class ForgeToolError(ToolError):
    """A failure with a stable code, reported to the client as ``[CODE] message``."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        self.code = code
        super().__init__(f"[{code.value}] {message[:MAX_MESSAGE]}")


def invalid(message: str) -> ForgeToolError:
    return ForgeToolError(ErrorCode.INVALID_INPUT, message)


def unavailable(message: str) -> ForgeToolError:
    return ForgeToolError(ErrorCode.ENGINE_UNAVAILABLE, message)


def guard(fn: F) -> F:
    """Wrap an async tool so every failure surfaces as a coded ``ToolError``."""

    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return await fn(*args, **kwargs)
        except ToolError:
            raise
        except SandboxViolationError as exc:
            raise ForgeToolError(ErrorCode.INVALID_INPUT, str(exc)) from exc
        except ValidationError as exc:
            raise ForgeToolError(ErrorCode.INVALID_INPUT, f"invalid arguments: {exc.error_count()} problem(s)") from exc
        except FileNotFoundError as exc:
            raise ForgeToolError(ErrorCode.INVALID_INPUT, f"file not found: {exc.filename or exc}") from exc
        except TimeoutError as exc:
            raise ForgeToolError(ErrorCode.TIMEOUT, "the engine timed out") from exc
        except ProviderInvocationError as exc:  # raised by shared helpers (ffmpeg wrapper)
            raise ForgeToolError(ErrorCode.ENGINE_ERROR, str(exc)) from exc
        except Exception as exc:
            log.exception("tool %s crashed", fn.__name__)
            print(f"[forge] tool {fn.__name__} crashed: {type(exc).__name__}", file=sys.stderr, flush=True)
            raise ForgeToolError(ErrorCode.ENGINE_ERROR, f"{type(exc).__name__}: {exc}") from exc

    return wrapper  # type: ignore[return-value]
