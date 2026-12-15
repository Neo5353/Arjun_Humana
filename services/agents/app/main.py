"""Arjun_Humana backend: `uv run uvicorn app.main:app --reload --port 8000`."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlmodel import Session, select

from . import config, llm
from .db import Workflow, engine, init_db
from .routers import api

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("ah")


def mark_interrupted() -> int:
    """Runs cut off by a restart can't resume; mark them so the plan pane doesn't spin forever."""
    n = 0
    with Session(engine) as s:
        for w in s.exec(select(Workflow)).all():
            st = w.get_state()
            p = st.get("plan") or {}
            if p.get("status") == "running":
                p["status"] = "interrupted"
                for step in p.get("steps", []):
                    if step.get("status") in ("running", "queued"):
                        step["status"] = "skipped"
                        step["error"] = "The server restarted during this run."
                w.set_state(st)
                s.add(w)
                n += 1
        s.commit()
    return n


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    n = mark_interrupted()
    d = llm.describe()
    log.info("Arjun_Humana backend ready · model=%s · refine_k=%d · data=%s%s", d["label"], config.REFINE_K, config.DATA_DIR,
             f" · {n} interrupted run(s) marked" if n else "")
    yield


app = FastAPI(title="Arjun_Humana API", version="0.1.0", lifespan=lifespan)
app.include_router(api.router)
