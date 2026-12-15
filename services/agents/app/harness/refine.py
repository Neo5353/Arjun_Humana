"""Harness² recursion, implemented on DSPy.

Task-level recursion (before a step runs):
  Propose  the improver model suggests K small, additive changes to the agent's harness for this task
  Probe    the agent runs a short sandboxed trial with the base harness and with each candidate;
           a judge scores each trial against the step's instructions (0-10)
  Compose  every candidate that beat the base harness is merged into the harness used for the step

Harnessing-level recursion (after the workflow):
  Reflect  the improver turns the run's evidence (review verdict, probe scores) into lessons that
           later tasks retrieve, and offers refinements that clearly helped as new harness versions,
           which a person adopts or rejects in Harness Studio.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from typing import Any, Callable

from .. import config, llm
from ..harness import store
from .spec import Harness, apply_overlay, describe_overlay, overlay_is_empty

log = logging.getLogger("ah.refine")


# --- Propose -----------------------------------------------------------------------

def propose(h: Harness, task: str, lessons: list[str], k: int) -> list[dict]:
    def demo() -> list[dict]:
        words = [w for w in task.replace(",", " ").split() if len(w) > 4][:4]
        cands = [
            {"label": "Instruction checklist", "rationale": "Trials often skip part of the step instructions.",
             "overlay": {"guardrails": ["Before submitting, re-read the step instructions and confirm each item is covered."],
                         "skills": [{"name": "step_checklist", "when": "the step lists several items",
                                     "steps": ["list the items in the instructions", "produce each item", "tick them off in the summary"]}]}},
            {"label": "Audience framing", "rationale": "Outputs are stronger when they name the reader and purpose.",
             "overlay": {"system_prompt_addendum": "State who the output is for and what decision it supports in its first lines.",
                         "memory": [f"This task concerns: {' '.join(words)}" if words else "Keep outputs short and decision-oriented."]}},
            {"label": "Assumption log", "rationale": "Unverified claims are the most common review failure.",
             "overlay": {"guardrails": ["List assumptions in their own section, separate from verified facts."]}},
        ]
        return cands[:k]

    pred = llm.predict(
        "agent_harness, task, lessons, k -> candidates_json",
        "You improve AI agents by editing their harness, never the model. Propose k small, additive refinements to this "
        "agent's harness that would make it do THIS task better. Each refinement may add: system_prompt_addendum (str), "
        "guardrails (list[str]), memory (list[str]), tool_guidance ({tool: str}), skills ([{name, when, steps: [str]}]). "
        "Keep each refinement to 1-3 additions. Return a JSON list of {label, rationale, overlay}.",
        demo, strong=True, agent_harness=h.to_dict(), task=task, lessons=lessons, k=str(k))
    if isinstance(pred, list):
        return pred
    cands = llm.parse_json(getattr(pred, "candidates_json", ""), [])
    good = [c for c in cands if isinstance(c, dict) and isinstance(c.get("overlay"), dict) and not overlay_is_empty(c["overlay"])]
    return good[:k] or demo()


# --- Probe -------------------------------------------------------------------------

def judge(task: str, result: str, artifacts_text: str) -> tuple[float, str]:
    pred = llm.predict(
        "step_instructions, agent_summary, artifacts -> score: float, rationale: str",
        "Score from 0 to 10 how well the artifacts fulfil the step instructions: completeness, correctness, clarity, and "
        "whether claims are supported. 10 is excellent. Be strict and consistent.",
        lambda: None, strong=False, step_instructions=task, agent_summary=result, artifacts=artifacts_text[:12000])
    if pred is None:
        return 0.0, "judge unavailable"
    try:
        return max(0.0, min(10.0, float(pred.score))), str(pred.rationale)[:300]
    except (TypeError, ValueError):
        return 0.0, "judge returned no score"


def _demo_score(label: str, overlay: dict | None) -> float:
    if not overlay:
        return 6.0
    bump = int(hashlib.sha1(label.encode()).hexdigest()[:2], 16) % 3 * 0.5  # 0, 0.5 or 1.0
    return min(9.0, 6.0 + 0.5 * len(describe_overlay(overlay)) + bump)


def probe_one(h: Harness, overlay: dict | None, label: str, task: str, context: str, lessons: list[str],
              make_ctx: Callable[[], Any], run_agent: Callable[..., dict]) -> dict:
    """Blocking: a short sandboxed trial run, then a judge score."""
    if llm.mode() == "demo":
        return {"label": label, "score": _demo_score(label, overlay), "rationale": "Simulated score (demo mode).", "simulated": True}
    ctx = make_ctx()
    try:
        out = run_agent(apply_overlay(h, overlay), task, context, ctx, lessons, max_iters=min(4, h.max_iters))
        from ..agents.tools import render
        arts = "\n\n".join(f"## {a['title']} ({a['kind']})\n{render(a)}" for a in ctx.sandbox_artifacts.values())
        score, why = judge(task, out["result"], arts or "(no artifacts)")
    except Exception as e:
        log.warning("probe %s failed: %s", label, e)
        score, why = 0.0, f"trial failed: {str(e)[:120]}"
    return {"label": label, "score": score, "rationale": why, "simulated": False}


# --- Compose -----------------------------------------------------------------------

def compose(candidates: list[dict], baseline: float) -> tuple[dict, list[str], float]:
    """Merge every candidate that beat the baseline, best first. Returns (overlay, chosen labels, gain)."""
    winners = sorted([c for c in candidates if c["score"] > baseline], key=lambda c: -c["score"])
    merged: dict[str, Any] = {}
    for c in winners:
        o = c["overlay"]
        if o.get("system_prompt_addendum"):
            merged["system_prompt_addendum"] = (merged.get("system_prompt_addendum", "") + "\n" + o["system_prompt_addendum"]).strip()
        for key in ("guardrails", "memory", "skills"):
            merged.setdefault(key, [])
            merged[key] += [x for x in o.get(key) or [] if x not in merged[key]]
        for t, g in (o.get("tool_guidance") or {}).items():
            merged.setdefault("tool_guidance", {})[t] = g
    gain = (winners[0]["score"] - baseline) if winners else 0.0
    return merged, [c["label"] for c in winners], round(gain, 2)


async def refine_step(h: Harness, task: str, context: str, lessons: list[str], make_ctx: Callable[[], Any],
                      run_agent: Callable[..., dict], on_update: Callable[[dict], None]) -> tuple[dict, dict]:
    """Propose -> Probe -> Compose for one step. Returns (overlay to apply, report for the plan pane)."""
    k = config.REFINE_K
    report: dict[str, Any] = {"k": k, "phase": "proposing", "candidates": [], "baseline": None, "chosen": [], "gain": 0.0,
                              "simulated": llm.mode() == "demo"}
    on_update(report)
    cands = await asyncio.to_thread(propose, h, task, lessons, k)
    report["candidates"] = [{"label": c.get("label", f"Candidate {i + 1}"), "rationale": c.get("rationale", ""),
                             "changes": describe_overlay(c["overlay"]), "overlay": c["overlay"], "score": None} for i, c in enumerate(cands)]
    report["phase"] = "probing"
    on_update(report)
    if llm.mode() == "demo":
        await asyncio.sleep(config.DEMO_PACE * 2)
    jobs = [asyncio.to_thread(probe_one, h, None, "Base harness", task, context, lessons, make_ctx, run_agent)]
    jobs += [asyncio.to_thread(probe_one, h, c["overlay"], c["label"], task, context, lessons, make_ctx, run_agent) for c in report["candidates"]]
    results = await asyncio.gather(*jobs)
    report["baseline"] = results[0]["score"]
    report["baseline_rationale"] = results[0]["rationale"]
    for c, r in zip(report["candidates"], results[1:]):
        c["score"], c["rationale_score"] = r["score"], r["rationale"]
    overlay, chosen, gain = compose(report["candidates"], report["baseline"])
    report.update(phase="composed", chosen=chosen, gain=gain, overlay=overlay)
    on_update(report)
    return overlay, report


# --- Reflect (harnessing-level) ------------------------------------------------------

def reflect(workflow_id: str, request: str, steps: list[dict], review: dict | None) -> dict:
    """Write lessons from this run and propose harness versions for refinements that clearly helped."""
    evidence = {
        "request": request,
        "steps": [{"agent": s["agent"], "title": s["title"], "status": s["status"], "summary": s.get("summary", ""),
                   "refinement": {k: (s.get("refinement") or {}).get(k) for k in ("baseline", "chosen", "gain")}} for s in steps],
        "review": review,
    }

    def demo() -> list[dict]:
        out = []
        for s in steps:
            ref = s.get("refinement") or {}
            if ref.get("chosen"):
                first = next((c for c in ref["candidates"] if c["label"] == ref["chosen"][0]), None)
                if first and first["changes"]:
                    out.append({"agent": s["agent"], "text": f"{first['changes'][0]} (helped on: {request[:60]})",
                                "tags": [s["agent"], *first["label"].lower().split()]})
        for c in (review or {}).get("checks", []):
            if not c.get("ok"):
                out.append({"agent": "all", "text": f"Reviewer flagged: {c['item']}. {c.get('note', '')}".strip(), "tags": ["review"]})
        return out

    pred = llm.predict(
        "run_evidence -> lessons_json",
        "You maintain the long-term memory of a team of AI agents. From this run's evidence, write 1-5 lessons that would "
        "help on FUTURE, different tasks: concrete, general, one sentence each, grounded in the evidence (review failures, "
        "refinements that raised probe scores). Return a JSON list of {agent, text, tags}; agent is one agent name or 'all'.",
        demo, strong=True, cot=True, run_evidence=evidence)
    raw = pred if isinstance(pred, list) else llm.parse_json(getattr(pred, "lessons_json", ""), [])
    known = set(store.agents()) | {"all"}
    added = []
    for l in raw[:5] if isinstance(raw, list) else []:
        if isinstance(l, dict) and l.get("text") and l.get("agent") in known:
            saved = store.add_lesson(l["agent"], str(l["text"]), [str(t) for t in l.get("tags") or []][:6],
                                     json.dumps(evidence["review"] or {})[:500], workflow_id)
            if saved:
                added.append(saved)

    proposals = []
    if (review or {}).get("verdict") != "fail":
        for s in steps:
            ref = s.get("refinement") or {}
            if ref.get("gain", 0) >= config.ADOPT_MIN_GAIN and not overlay_is_empty(ref.get("overlay")):
                current = store.load(s["agent"])
                new = apply_overlay(current, ref["overlay"])
                if new.to_dict() != current.to_dict() and not _pending_same(s["agent"], new):
                    note = f"From “{request[:80]}”: {', '.join(ref['chosen'])} raised the probe score by {ref['gain']:+.1f}."
                    vid = store.propose(s["agent"], new, note, ref["gain"], workflow_id)
                    proposals.append({"id": vid, "agent": s["agent"], "note": note, "gain": ref["gain"]})
    return {"lessons": added, "proposals": proposals}


def _pending_same(agent: str, h: Harness) -> bool:
    want = {k: v for k, v in h.to_dict().items() if k != "version"}
    return any(v["status"] == "proposed" and {k: x for k, x in v["spec"].items() if k != "version"} == want for v in store.versions(agent))
