"""The orchestrator: routes each chat message, plans, runs the specialists and reports back.

A run streams AG-UI events: chat text, STATE_SNAPSHOT with the plan (plan pane), CUSTOM
"artifact" (artifact pane), CUSTOM "trace" (each agent's thoughts and tool calls) and CUSTOM
"reflection" (lessons and proposed harness versions).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from sqlmodel import Session

from .. import config, llm
from ..db import Workflow, artifact_metas, engine, save_message, uid, update_state
from ..events import Emitter
from ..harness import refine, store
from ..harness.spec import apply_overlay
from . import planner
from .runner import run_agent
from .tools import ToolContext, get_artifact, render

log = logging.getLogger("ah.orchestrator")

BUSY: set[str] = set()  # workflows with a run in progress


class Run:
    def __init__(self, workflow_id: str, em: Emitter):
        self.wid = workflow_id
        self.em = em
        self.plan: dict[str, Any] = {}

    # --- state ----------------------------------------------------------------------

    def snapshot(self) -> None:
        self.em.emit("STATE_SNAPSHOT", snapshot={"plan": self.plan})

    def save(self) -> None:
        plan = json.loads(json.dumps(self.plan, default=str))
        update_state(self.wid, lambda st: st.__setitem__("plan", plan))

    def step(self, sid: str) -> dict:
        return next(s for s in self.plan["steps"] if s["id"] == sid)

    async def say(self, text: str, artifacts: list[str] | None = None, actions: list[dict] | None = None) -> None:
        mid = uid()
        await self.em.text(mid, text)
        if artifacts or actions:
            self.em.custom("message_extra", {"messageId": mid, "artifacts": artifacts or [], "actions": actions or []})
        save_message(self.wid, "assistant", text, actions, artifacts, mid=mid)

    # --- entry point ----------------------------------------------------------------

    async def handle(self, text: str) -> None:
        with Session(engine) as s:
            wf = s.get(Workflow, self.wid)
            st = wf.get_state()
            if wf.title == "New workflow":
                wf.title = text.strip()[:60]
                s.add(wf)
                s.commit()
        self.plan = st.get("plan") or {}
        arts = artifact_metas(self.wid)
        intent = await asyncio.to_thread(planner.route, text, bool(self.plan), [a["title"] for a in arts])
        if intent == "question":
            await self.answer(text, arts)
            return
        previous = ""
        if intent == "revise" and arts:
            previous = "Existing artifacts (revise these rather than starting over; keep their titles so they update in place):\n" + \
                "\n".join(f"- {a['key']}: {a['title']} (by {a['agent']})" for a in arts) + \
                f"\nEarlier request: {self.plan.get('request', '')}"
        await self.run_request(text, previous)

    async def answer(self, question: str, arts: list[dict]) -> None:
        def context() -> str:
            parts = [f"Request: {self.plan.get('request', '')}"]
            for s in self.plan.get("steps", []):
                parts.append(f"Step {s['id']} {s['title']} ({s['agent']}, {s['status']}): {s.get('summary', '')}")
            for a in arts[:12]:
                full = get_artifact(ToolContext(self.wid, "", "orchestrator"), a["key"])
                parts.append(f"## Artifact {a['title']} ({a['kind']})\n{render(full)[:3000] if full else ''}")
            return "\n".join(parts)
        ctx_text = await asyncio.to_thread(context)
        reply = await asyncio.to_thread(planner.answer, question, ctx_text)
        await self.say(reply)

    # --- planning and execution ------------------------------------------------------

    async def run_request(self, request: str, previous: str) -> None:
        p = await asyncio.to_thread(planner.plan, request, previous)
        if self.plan.get("request"):
            prior = {k: self.plan.get(k) for k in ("request", "goal", "status", "finished_at")}
            update_state(self.wid, lambda st: st.setdefault("history", []).append(prior))
        self.plan = {"id": uid(), "request": request, "goal": p["goal"], "status": "running", "started_at": time.time(),
                     "finished_at": None, "mode": llm.mode(), "refine_k": config.REFINE_K, "reflection": None,
                     "steps": [{**s, "status": "queued", "started_at": None, "finished_at": None, "duration": None, "summary": "",
                                "artifacts": [], "trace": [], "refinement": None, "lessons": [], "harness_version": None,
                                "error": ""} for s in p["steps"]]}
        self.save()
        self.snapshot()
        names = {h.agent: h.title for h in store.specialists()}
        lines = "\n".join(f"{i + 1}. **{s['title']}** ({names.get(s['agent'], s['agent'])})" for i, s in enumerate(self.plan["steps"]))
        await self.say(f"Here's the plan for **{p['goal']}**:\n\n{lines}\n\nYou can follow each step in the plan pane.")

        while True:
            pending = [s for s in self.plan["steps"] if s["status"] == "queued"]
            if not pending:
                break
            done = {s["id"] for s in self.plan["steps"] if s["status"] == "done"}
            dead = {s["id"] for s in self.plan["steps"] if s["status"] in ("failed", "skipped")}
            for s in pending:
                if set(s["depends_on"]) & dead:
                    s.update(status="skipped", error="A step it depends on did not finish.")
            ready = [s for s in pending if s["status"] == "queued" and set(s["depends_on"]) <= done]
            if not ready:
                if not [s for s in self.plan["steps"] if s["status"] == "queued"]:
                    break
                for s in self.plan["steps"]:
                    if s["status"] == "queued":
                        s.update(status="skipped", error="Its dependencies could not be resolved.")
                break
            await asyncio.gather(*(self.run_step(s["id"]) for s in ready))
            self.save()
            self.snapshot()

        await self.finish(request)

    async def run_step(self, sid: str) -> None:
        s = self.step(sid)
        s.update(status="running", started_at=time.time())
        h = store.load(s["agent"])
        s["harness_version"] = h.version
        lessons = [l["text"] for l in await asyncio.to_thread(store.relevant_lessons, s["agent"], s["instructions"])]
        s["lessons"] = lessons
        self.snapshot()
        context = self.context_for(s)
        try:
            if config.REFINE_K > 0:
                def on_update(rep: dict) -> None:
                    s["refinement"] = rep
                    self.snapshot()
                overlay, _ = await refine.refine_step(
                    h, s["instructions"], context, lessons,
                    lambda: ToolContext(self.wid, sid, s["agent"], emit=None, sandbox=True), run_agent, on_update)
                h = apply_overlay(h, overlay)
            ctx = ToolContext(self.wid, sid, s["agent"], emit=self.em.custom)
            s["trace"] = ctx.trace
            out = await asyncio.to_thread(run_agent, h, s["instructions"], context, ctx, lessons)
            s.update(status="done", summary=out["result"], artifacts=out["artifacts"])
        except Exception as e:
            log.exception("step %s failed", sid)
            s.update(status="failed", error=str(e)[:300])
        s["finished_at"] = time.time()
        s["duration"] = round(s["finished_at"] - s["started_at"], 1)
        self.snapshot()

    def context_for(self, s: dict) -> str:
        lines = [f"Request: {self.plan['request']}", f"Goal: {self.plan['goal']}", f"Your step: {s['title']}"]
        deps = [self.step(d) for d in s["depends_on"]]
        if deps:
            lines.append("Work your step builds on:")
            for d in deps:
                lines.append(f"- {d['title']} ({d['agent']}): {d['summary']} Artifacts: {', '.join(d['artifacts']) or 'none'}")
        return "\n".join(lines)

    async def finish(self, request: str) -> None:
        review = None
        for s in reversed(self.plan["steps"]):
            for key in s["artifacts"]:
                if key.startswith("review:"):
                    a = await asyncio.to_thread(get_artifact, ToolContext(self.wid, "", ""), key)
                    review = a["data"] if a else None
                    break
            if review:
                break
        failed = [s for s in self.plan["steps"] if s["status"] in ("failed", "skipped")]
        self.plan.update(status="failed" if failed and all(s["status"] != "done" for s in self.plan["steps"]) else
                         ("done_with_errors" if failed else "done"), finished_at=time.time(), review_verdict=(review or {}).get("verdict"))
        self.save()
        self.snapshot()

        summary = await asyncio.to_thread(planner.summarize, request, self.plan["steps"], review)
        made = list(dict.fromkeys(k for s in self.plan["steps"] for k in s["artifacts"]))
        await self.say(summary, artifacts=made)

        try:
            ref = await asyncio.to_thread(refine.reflect, self.wid, request, self.plan["steps"], review)
        except Exception as e:
            log.exception("reflection failed")
            ref = {"lessons": [], "proposals": [], "error": str(e)[:200]}
        self.plan["reflection"] = ref
        self.save()
        self.snapshot()
        self.em.custom("reflection", ref)
        if ref.get("lessons") or ref.get("proposals"):
            bits = []
            if ref["lessons"]:
                bits.append(f"saved **{len(ref['lessons'])} lesson(s)** the agents will use on later tasks")
            if ref["proposals"]:
                agents = ", ".join(sorted({p["agent"] for p in ref["proposals"]}))
                bits.append(f"proposed **{len(ref['proposals'])} harness improvement(s)** for {agents}, waiting for your review")
            await self.say("Harness² reflection: " + " and ".join(bits) + ".",
                           actions=[{"id": "studio", "label": "Open Harness Studio", "href": "/harness"}] if ref["proposals"] else None)


async def handle(workflow_id: str, text: str, em: Emitter) -> None:
    run = Run(workflow_id, em)
    em.emit("RUN_STARTED", threadId=workflow_id, runId=uid())
    try:
        await run.handle(text)
        em.emit("RUN_FINISHED", threadId=workflow_id)
    except Exception as e:
        log.exception("run failed")
        if run.plan.get("status") == "running":
            run.plan["status"] = "failed"
            run.save()
            run.snapshot()
        em.emit("RUN_ERROR", message=f"Something went wrong: {str(e)[:200]}")
    finally:
        BUSY.discard(workflow_id)
        em.close()
