"""The production lines: which steps a project walks, and in what order its review gates come.

Every line is the same state machine (``runner.py``: persisted after each step, paused at gates, retried, resumable):

    story        a brief -> a film written by a story model (graph.STEPS)
    vehicle      a brief -> one car shot (vehicle_steps.VEHICLE_STEPS)
    episode      a series episode the director wrote -> a kids' cartoon (episode_steps.EPISODE_STEPS)
    documentary  a Short's document -> a faceless documentary Short (documentary_steps.DOC_STEPS)

A brief's ``kind`` picks the line. Rejecting a gate rewinds to the stage the line names for it (``REWIND``), and clears the
approvals of that gate and every gate after it in the line's own order.
"""

from __future__ import annotations

from typing import Any

from services.orchestrator.graph import Step
from services.orchestrator.policies import REWIND_TO
from services.orchestrator.states import PipelineStage

KINDS = ("story", "vehicle", "episode", "documentary")


def kind_of(brief: dict[str, Any] | None) -> str:
    kind = str((brief or {}).get("kind") or "story")
    return kind if kind in KINDS else "story"


def _line(brief: dict[str, Any] | None) -> tuple[list[Step], dict[PipelineStage, int], dict[str, str]]:
    from services.orchestrator import graph as g

    kind = kind_of(brief)
    if kind == "vehicle":
        from services.orchestrator.vehicle_steps import VEHICLE_INDEX, VEHICLE_STEPS

        return VEHICLE_STEPS, VEHICLE_INDEX, {}
    if kind == "episode":
        from services.orchestrator.episode_steps import EPISODE_INDEX, EPISODE_REWIND, EPISODE_STEPS

        return EPISODE_STEPS, EPISODE_INDEX, EPISODE_REWIND
    if kind == "documentary":
        from services.orchestrator.documentary_steps import DOC_INDEX, DOC_REWIND, DOC_STEPS

        return DOC_STEPS, DOC_INDEX, DOC_REWIND
    return g.STEPS, g.STEP_INDEX, {}


def steps_for(brief: dict[str, Any] | None) -> tuple[list[Step], dict[PipelineStage, int]]:
    """The step list and stage index for a project's brief."""
    steps, index, _ = _line(brief)
    return steps, index


def gate_order(brief: dict[str, Any] | None) -> list[str]:
    """The line's review gates, in the order a project meets them."""
    out: list[str] = []
    for step in _line(brief)[0]:
        if step.gate and step.gate not in out:
            out.append(step.gate)
    return out


def rewind_for(brief: dict[str, Any] | None, gate: str) -> str:
    """The stage a rejected gate rewinds to: the run goes on from the step after it."""
    return _line(brief)[2].get(gate) or REWIND_TO[gate]
