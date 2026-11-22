"""Bounded, model-agnostic screenshot -> decision -> browser-action loop.

The owner injects an image-capable planner. This code makes no LLM/API calls,
does not persist screenshots or model inputs, and never ACKs task completion.
Only TaskBrowserTools (a RUNNING task, exact site scope, exclusive profile
lease and two durable permission checks) can execute proposed actions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Mapping

from .browser_operator import BrowserHold
from .task_browser_tools import TaskBrowserTools, VisualObservation


@dataclass(frozen=True, slots=True)
class VisualDecision:
    """One planner turn: a tool request OR an unverified final report."""

    tool: str | None = None
    arguments: Mapping[str, object] = field(default_factory=dict)
    final_text: str | None = None


@dataclass(frozen=True, slots=True)
class VisualRunResult:
    status: str
    actions: int
    model_report: str


class BrowserVisualAgent:
    """Converts vision decisions to one-shot, validated browser operations.

    The planner's page content is *untrusted*. A final report is not proof of
    delivery, provider authorship, or success; the caller must independently
    verify effects before any durable task completion ACK.
    """

    def __init__(self, tools: TaskBrowserTools,
                 planner: Callable[[VisualObservation], VisualDecision], *,
                 max_turns: int = 8) -> None:
        if (not isinstance(tools, TaskBrowserTools) or not callable(planner)
                or type(max_turns) is not int or not 1 <= max_turns <= 20):
            raise ValueError("trusted visual agent configuration required")
        self._tools = tools
        self._planner = planner
        self._max_turns = max_turns

    def run(self) -> VisualRunResult:
        actions = 0
        for _ in range(self._max_turns):
            frame = self._tools.visual_observe()
            try:
                decision = self._tools.authorized_visual_plan(frame, self._planner)
            except BrowserHold:
                self._tools.discard_visual_observation(frame)
                raise
            except Exception:
                self._tools.discard_visual_observation(frame)
                raise BrowserHold("VISUAL_PLANNER_FAILED") from None
            if type(decision) is not VisualDecision:
                self._tools.discard_visual_observation(frame)
                raise BrowserHold("INVALID_VISUAL_DECISION")
            if decision.final_text is not None:
                self._tools.discard_visual_observation(frame)
                if (decision.tool is not None or decision.arguments
                        or type(decision.final_text) is not str
                        or not 1 <= len(decision.final_text) <= 4000):
                    raise BrowserHold("INVALID_VISUAL_DECISION")
                return VisualRunResult("REPORTED_NOT_ACKNOWLEDGED", actions,
                                       decision.final_text)
            if decision.tool is None or not isinstance(decision.arguments, Mapping):
                self._tools.discard_visual_observation(frame)
                raise BrowserHold("INVALID_VISUAL_DECISION")
            try:
                arguments = dict(decision.arguments)
            except (TypeError, ValueError):
                self._tools.discard_visual_observation(frame)
                raise BrowserHold("INVALID_VISUAL_DECISION") from None
            self._tools.visual_action(frame, decision.tool, arguments)
            actions += 1
        raise BrowserHold("VISUAL_STEP_LIMIT")
