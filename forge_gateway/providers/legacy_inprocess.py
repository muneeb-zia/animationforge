"""The MVP's in-process providers, registered as the Tier-0 fallback beneath the MCP servers.

These are the zero-install providers the product started with (local Ollama, template story, the
procedural 2D renderer, OS voice + procedural music, FFmpeg). They stay first-class: every capability a
forge-* MCP server offers that also existed in the MVP keeps one of these as its fallback, so a missing or
crashed engine degrades the film instead of failing the run. They implement the same ``MCPProvider``
contract as ``ManifestProvider``, which is why the router treats both kinds identically.

Scores live here (code) for the in-process providers and in ``config/mcp_servers/*.yaml`` for MCP servers.
"""

from __future__ import annotations

from core.config import get_settings
from forge_gateway.providers.blender import BlenderMCPProvider
from forge_gateway.providers.builtin import (
    FFmpegProvider,
    LocalAudioProvider,
    OllamaStoryProvider,
    ProceduralRenderProvider,
    TemplateStoryProvider,
)
from forge_gateway.providers.claude import ClaudeStoryProvider
from forge_gateway.providers.comfyui import ComfyUIMCPProvider
from forge_gateway.providers.godot import GodotMCPProvider
from forge_gateway.providers.pinoc import PINOCMCPProvider
from forge_gateway.providers.threews import ThreeWSMCPProvider
from forge_gateway.providers.unity import UnityMCPProvider
from forge_gateway.registry import MCPRegistry, ProviderScore


def register_legacy(registry: MCPRegistry) -> None:
    """Register the built-in providers. Ollama outranks the template so a real LLM is used when present;
    the router falls back to the template automatically when it is not. Claude (paid) outranks both, but is
    registered switched off unless the owner opted in (CLAUDE_ENABLED=true): the free install never spends money."""
    # cost 0.8, not 1.0: paid, but opted into — the ranking must put the better writer first once it is wanted
    # (0.865 vs Ollama's 0.825); with it off or failing, the router falls through to Ollama, then the template.
    registry.register(ClaudeStoryProvider(), score=ProviderScore(
        quality=1.0, speed=0.6, cost=0.8, reliability=0.95, license=0.9, consistency=0.95),
        enabled=get_settings().claude_enabled)
    registry.register(OllamaStoryProvider(), score=ProviderScore(
        quality=0.9, speed=0.5, reliability=0.8, consistency=0.6),
        enabled=get_settings().story_mode != "director")  # MVP 2: no Ollama anywhere
    registry.register(TemplateStoryProvider(), score=ProviderScore(
        quality=0.2, speed=1.0, reliability=1.0, consistency=0.3))
    registry.register(ProceduralRenderProvider(), score=ProviderScore(
        quality=0.5, speed=0.9, reliability=0.95, consistency=1.0))
    registry.register(LocalAudioProvider(), score=ProviderScore(
        quality=0.5, speed=0.9, reliability=0.9))
    registry.register(FFmpegProvider(), score=ProviderScore(
        quality=0.9, speed=0.9, reliability=0.95))


def register_external_stubs(registry: MCPRegistry) -> None:
    """Adapters for engines that are not wired yet (Blender/ComfyUI/Godot) or are licence-blocked
    (Unity/PINOC/three.ws). Off unless ``ENABLE_EXTERNAL_PROVIDERS=true``; the licence gate still applies."""
    ext = get_settings().enable_external_providers
    registry.register(BlenderMCPProvider(), score=ProviderScore(
        quality=0.95, speed=0.4, reliability=0.8), enabled=ext)
    registry.register(ComfyUIMCPProvider(), score=ProviderScore(
        quality=0.85, speed=0.5, reliability=0.7), enabled=ext)
    registry.register(GodotMCPProvider(), score=ProviderScore(
        quality=0.6, speed=0.8, reliability=0.7), enabled=ext)
    registry.register(UnityMCPProvider(), score=ProviderScore(
        quality=0.85, speed=0.5, reliability=0.6, license=0.7), enabled=ext)
    registry.register(PINOCMCPProvider(), score=ProviderScore(
        quality=0.7, speed=0.6, cost=0.8, reliability=0.5), enabled=ext)
    registry.register(ThreeWSMCPProvider(), score=ProviderScore(
        quality=0.6, speed=0.7, cost=0.8, reliability=0.5), enabled=ext)
