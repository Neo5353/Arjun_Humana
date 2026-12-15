"""Runs one specialist agent on one step: DSPy ReAct over the agent's tools, shaped by its harness."""
from __future__ import annotations

import logging
from typing import Any

import dspy
from dspy.utils.callback import BaseCallback

from .. import llm
from ..harness.spec import Harness, compose_instructions
from . import demo
from .tools import ToolContext, make_tools

log = logging.getLogger("ah.runner")


class _Thoughts(BaseCallback):
    """Sends each ReAct thought to the step's trace as it happens."""

    def __init__(self, ctx: ToolContext):
        self.ctx = ctx

    def on_module_end(self, call_id: str, outputs: Any | None, exception: BaseException | None = None) -> None:
        if outputs is None:
            return
        try:
            thought = outputs.get("next_thought") if isinstance(outputs, dict) else getattr(outputs, "next_thought", None)
        except Exception:
            thought = None
        if thought:
            self.ctx.log("thought", str(thought))


def run_agent(h: Harness, task: str, context: str, ctx: ToolContext, lessons: list[str], max_iters: int | None = None) -> dict:
    """Blocking: call from a worker thread. Returns {"result", "artifacts", "trace"}."""
    if llm.mode() == "demo":
        result = demo.run(h, task, context, ctx, lessons)
        return {"result": result, "artifacts": list(ctx.created), "trace": ctx.trace}

    tools = make_tools(ctx, h.plugins, h.scripts)
    instructions = compose_instructions(h, lessons, [t.__name__ for t in tools])
    sig = dspy.Signature("task: str, context: str -> result: str", instructions)
    agent = dspy.ReAct(sig, tools=tools, max_iters=max_iters or h.max_iters)
    with dspy.context(lm=llm.lm(strong=h.strong_model), callbacks=[_Thoughts(ctx)]):
        pred = agent(task=task, context=context)
    result = str(getattr(pred, "result", "") or "").strip()
    reason = getattr(pred, "termination_reason", "")
    if reason and reason != "submit":
        ctx.log("info", f"Stopped: {reason}")
    ctx.log("final", result or "(no summary)")
    return {"result": result, "artifacts": list(ctx.created), "trace": ctx.trace}
