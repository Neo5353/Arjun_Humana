"""SQLite storage: workflows, chat, artifacts, lessons and harness versions."""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlmodel import Field, Session, SQLModel, create_engine, select

from .config import DATA_DIR

engine = create_engine(f"sqlite:///{DATA_DIR / 'arjun_humana.db'}", connect_args={"check_same_thread": False, "timeout": 30})
_state_lock = threading.Lock()


def now() -> datetime:
    return datetime.now(timezone.utc)


def uid() -> str:
    return uuid.uuid4().hex[:12]


class Workflow(SQLModel, table=True):
    id: str = Field(default_factory=uid, primary_key=True)
    title: str = "New workflow"
    state: str = "{}"  # {"plan": {...}, "history": [...], "notes": [...]}
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)

    def get_state(self) -> dict:
        return json.loads(self.state or "{}")

    def set_state(self, st: dict) -> None:
        self.state = json.dumps(st, default=str)
        self.updated_at = now()


class Message(SQLModel, table=True):
    id: str = Field(default_factory=uid, primary_key=True)
    workflow_id: str = Field(index=True)
    role: str  # user | assistant
    text: str = ""
    actions: str = "[]"
    artifacts: str = "[]"
    created_at: datetime = Field(default_factory=now)


class Artifact(SQLModel, table=True):
    id: str = Field(default_factory=uid, primary_key=True)
    workflow_id: str = Field(index=True)
    key: str = Field(index=True)
    kind: str  # document | table | chart | code | review
    title: str
    version: int = 1
    data: str = "{}"
    agent: str = ""
    step_id: str = ""
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)


class Lesson(SQLModel, table=True):
    """Harnessing-level memory: what an agent learned on one task, reused on later ones."""
    id: str = Field(default_factory=uid, primary_key=True)
    agent: str = Field(index=True)  # an agent name, or "all"
    text: str
    tags: str = "[]"
    evidence: str = ""
    workflow_id: str = ""
    uses: int = 0
    active: bool = True
    created_at: datetime = Field(default_factory=now)


class HarnessVersion(SQLModel, table=True):
    """A version of an agent's harness. Version 0 is the YAML file; later versions are edits or adopted refinements."""
    id: str = Field(default_factory=uid, primary_key=True)
    agent: str = Field(index=True)
    version: int
    spec: str  # JSON of the full harness
    status: str = "proposed"  # active | proposed | rejected | superseded
    source: str = "refinement"  # refinement | edit
    note: str = ""
    gain: float = 0.0
    workflow_id: str = ""
    created_at: datetime = Field(default_factory=now)


def init_db() -> None:
    SQLModel.metadata.create_all(engine)


def update_state(workflow_id: str, fn) -> dict:
    """Read-modify-write a workflow's state under a lock (agents run in parallel threads)."""
    with _state_lock, Session(engine) as s:
        wf = s.get(Workflow, workflow_id)
        st = wf.get_state()
        fn(st)
        wf.set_state(st)
        s.add(wf)
        s.commit()
        return st


def save_message(workflow_id: str, role: str, text: str, actions: list | None = None, artifacts: list | None = None,
                 mid: str | None = None) -> str:
    with Session(engine) as s:
        m = Message(id=mid or uid(), workflow_id=workflow_id, role=role, text=text,
                    actions=json.dumps(actions or []), artifacts=json.dumps(artifacts or []))
        s.add(m)
        s.commit()
        return m.id


def messages(workflow_id: str) -> list[dict]:
    with Session(engine) as s:
        rows = s.exec(select(Message).where(Message.workflow_id == workflow_id).order_by(Message.created_at)).all()
        return [{"id": m.id, "role": m.role, "text": m.text, "actions": json.loads(m.actions),
                 "artifacts": json.loads(m.artifacts)} for m in rows]


def artifact_metas(workflow_id: str) -> list[dict]:
    with Session(engine) as s:
        rows = s.exec(select(Artifact).where(Artifact.workflow_id == workflow_id).order_by(Artifact.created_at)).all()
        return [meta(a) for a in rows]


def meta(a: Artifact) -> dict[str, Any]:
    return {"id": a.id, "key": a.key, "kind": a.kind, "title": a.title, "version": a.version, "agent": a.agent, "step_id": a.step_id}
