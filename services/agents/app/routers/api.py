"""HTTP API. The web app proxies /api/* here."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlmodel import Session, select

from .. import config, llm
from ..agents import orchestrator
from ..db import Artifact, Workflow, artifact_metas, engine, messages, save_message
from ..events import Emitter, sse
from ..harness import store
from ..harness.spec import COMPONENTS, Harness

router = APIRouter()


@router.get("/health")
def health():
    return {"ok": True, "llm": llm.describe(), "refine_k": config.REFINE_K}


# --- workflows ------------------------------------------------------------------------

@router.get("/workflows")
def list_workflows():
    with Session(engine) as s:
        rows = s.exec(select(Workflow).order_by(Workflow.updated_at.desc())).all()
        out = []
        for w in rows:
            p = w.get_state().get("plan") or {}
            out.append({"id": w.id, "title": w.title, "status": p.get("status", "new"), "goal": p.get("goal", ""),
                        "steps": len(p.get("steps", [])), "updated_at": w.updated_at})
        return out


@router.post("/workflows")
def create_workflow():
    with Session(engine) as s:
        w = Workflow()
        s.add(w)
        s.commit()
        return {"id": w.id}


@router.delete("/workflows/{wid}")
def delete_workflow(wid: str):
    if wid in orchestrator.BUSY:
        raise HTTPException(409, "This workflow is running. Wait for it to finish.")
    with Session(engine) as s:
        w = s.get(Workflow, wid)
        if not w:
            raise HTTPException(404, "Workflow not found")
        from ..db import Message
        for model in (Artifact, Message):
            for row in s.exec(select(model).where(model.workflow_id == wid)).all():
                s.delete(row)
        s.delete(w)
        s.commit()
    return {"ok": True}


@router.get("/workflows/{wid}")
def get_workflow(wid: str):
    with Session(engine) as s:
        w = s.get(Workflow, wid)
        if not w:
            raise HTTPException(404, "Workflow not found")
        st = w.get_state()
        return {"id": w.id, "title": w.title, "plan": st.get("plan"), "history": st.get("history", []),
                "messages": messages(wid), "artifacts": artifact_metas(wid), "busy": wid in orchestrator.BUSY,
                "llm": llm.describe()}


@router.get("/workflows/{wid}/artifacts/{key:path}")
def get_artifact(wid: str, key: str):
    with Session(engine) as s:
        a = s.exec(select(Artifact).where(Artifact.workflow_id == wid, Artifact.key == key)).first()
        if not a:
            raise HTTPException(404, "Artifact not found")
        return {"key": a.key, "kind": a.kind, "title": a.title, "version": a.version, "agent": a.agent,
                "step_id": a.step_id, "data": json.loads(a.data)}


class ChatIn(BaseModel):
    text: str


@router.post("/workflows/{wid}/chat")
async def chat(wid: str, body: ChatIn):
    text = body.text.strip()
    if not text:
        raise HTTPException(422, "Type a message first.")
    with Session(engine) as s:
        if not s.get(Workflow, wid):
            raise HTTPException(404, "Workflow not found")
    if wid in orchestrator.BUSY:
        raise HTTPException(409, "The agents are still working on this workflow. Wait for them to finish.")
    orchestrator.BUSY.add(wid)
    save_message(wid, "user", text)
    em = Emitter(wid)
    # The run is its own task, so it finishes even if the browser disconnects.
    asyncio.create_task(orchestrator.handle(wid, text, em))

    async def stream():
        while True:
            ev = await em.q.get()
            if ev["type"] == "__close__":
                break
            yield sse(ev)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# --- Harness Studio ---------------------------------------------------------------------

@router.get("/harness")
def harness_overview():
    out = []
    for a in store.agents():
        h = store.load(a)
        vs = store.versions(a)
        out.append({"agent": a, "harness": h.to_dict(), "base": store.base(a).to_dict(), "versions": vs,
                    "proposed": sum(1 for v in vs if v["status"] == "proposed")})
    return {"components": COMPONENTS, "agents": out, "lessons": store.lessons(), "refine_k": config.REFINE_K,
            "adopt_min_gain": config.ADOPT_MIN_GAIN, "llm": llm.describe()}


class HarnessIn(BaseModel):
    spec: dict
    note: str = "Edited in Harness Studio"


@router.put("/harness/{agent}")
def edit_harness(agent: str, body: HarnessIn):
    if agent not in store.agents():
        raise HTTPException(404, "Unknown agent")
    try:
        Harness.from_dict({**body.spec, "agent": agent})
    except TypeError as e:
        raise HTTPException(422, f"Invalid harness: {e}") from e
    return store.save_edit(agent, body.spec, body.note)


@router.post("/harness/{agent}/reset")
def reset_harness(agent: str):
    if agent not in store.agents():
        raise HTTPException(404, "Unknown agent")
    store.reset(agent)
    return {"ok": True}


@router.post("/harness/versions/{vid}/adopt")
def adopt_version(vid: str):
    try:
        return store.adopt(vid)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


@router.post("/harness/versions/{vid}/reject")
def reject_version(vid: str):
    try:
        store.reject(vid)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return {"ok": True}


@router.delete("/lessons/{lid}")
def retire_lesson(lid: str):
    store.retire_lesson(lid)
    return {"ok": True}
