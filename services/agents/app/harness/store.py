"""Harness versions and the lesson store (Harness² harnessing-level memory)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml
from sqlmodel import Session, select

from ..config import HARNESS_DIR
from ..db import HarnessVersion, Lesson, engine
from .spec import Harness


def _file(agent: str) -> Path:
    return HARNESS_DIR / f"{agent}.yaml"


def agents() -> list[str]:
    names = sorted(p.stem for p in HARNESS_DIR.glob("*.yaml"))
    return ["orchestrator"] + [n for n in names if n != "orchestrator"] if "orchestrator" in names else names


def base(agent: str) -> Harness:
    return Harness.from_dict({**yaml.safe_load(_file(agent).read_text()), "agent": agent, "version": 0})


def load(agent: str) -> Harness:
    """The active harness: the latest adopted or edited version, else the YAML file."""
    with Session(engine) as s:
        v = s.exec(select(HarnessVersion).where(HarnessVersion.agent == agent, HarnessVersion.status == "active")
                   .order_by(HarnessVersion.version.desc())).first()
        if v:
            return Harness.from_dict({**json.loads(v.spec), "version": v.version})
    return base(agent)


def specialists() -> list[Harness]:
    return [load(a) for a in agents() if a != "orchestrator"]


def versions(agent: str) -> list[dict]:
    with Session(engine) as s:
        rows = s.exec(select(HarnessVersion).where(HarnessVersion.agent == agent).order_by(HarnessVersion.version.desc())).all()
        return [{"id": v.id, "version": v.version, "status": v.status, "source": v.source, "note": v.note, "gain": v.gain,
                 "workflow_id": v.workflow_id, "created_at": v.created_at, "spec": json.loads(v.spec)} for v in rows]


def _next_version(s: Session, agent: str) -> int:
    v = s.exec(select(HarnessVersion).where(HarnessVersion.agent == agent).order_by(HarnessVersion.version.desc())).first()
    return (v.version if v else 0) + 1


def propose(agent: str, spec: Harness, note: str, gain: float, workflow_id: str) -> str:
    with Session(engine) as s:
        v = HarnessVersion(agent=agent, version=_next_version(s, agent), spec=json.dumps(spec.to_dict()), status="proposed",
                           source="refinement", note=note, gain=gain, workflow_id=workflow_id)
        s.add(v)
        s.commit()
        return v.id


def _activate(s: Session, v: HarnessVersion) -> None:
    for old in s.exec(select(HarnessVersion).where(HarnessVersion.agent == v.agent, HarnessVersion.status == "active")).all():
        old.status = "superseded"
        s.add(old)
    v.status = "active"
    s.add(v)


def adopt(version_id: str) -> dict:
    with Session(engine) as s:
        v = s.get(HarnessVersion, version_id)
        if not v or v.status != "proposed":
            raise ValueError("Only a proposed version can be adopted")
        _activate(s, v)
        s.commit()
        return {"agent": v.agent, "version": v.version}


def reject(version_id: str) -> None:
    with Session(engine) as s:
        v = s.get(HarnessVersion, version_id)
        if not v or v.status != "proposed":
            raise ValueError("Only a proposed version can be rejected")
        v.status = "rejected"
        s.add(v)
        s.commit()


def save_edit(agent: str, spec: dict, note: str = "Edited in Harness Studio") -> dict:
    h = Harness.from_dict({**spec, "agent": agent})
    with Session(engine) as s:
        v = HarnessVersion(agent=agent, version=_next_version(s, agent), spec=json.dumps(h.to_dict()), status="proposed",
                           source="edit", note=note)
        s.add(v)
        s.flush()
        _activate(s, v)
        s.commit()
        return {"agent": agent, "version": v.version}


def reset(agent: str) -> None:
    """Go back to the YAML base harness."""
    with Session(engine) as s:
        for v in s.exec(select(HarnessVersion).where(HarnessVersion.agent == agent, HarnessVersion.status == "active")).all():
            v.status = "superseded"
            s.add(v)
        s.commit()


# --- lessons -------------------------------------------------------------------

_WORD = re.compile(r"[a-z0-9]{3,}")
_STOP = {"the", "and", "for", "with", "that", "this", "from", "are", "was", "you", "your", "all", "use", "into", "when", "each"}


def _words(t: str) -> set[str]:
    return {w for w in _WORD.findall(t.lower()) if w not in _STOP}


def add_lesson(agent: str, text: str, tags: list[str], evidence: str, workflow_id: str) -> dict | None:
    with Session(engine) as s:
        existing = s.exec(select(Lesson).where(Lesson.agent == agent, Lesson.active == True)).all()  # noqa: E712
        new = _words(text)
        for l in existing:  # skip near-duplicates
            old = _words(l.text)
            if new and len(new & old) / max(1, len(new | old)) > 0.6:
                return None
        l = Lesson(agent=agent, text=text.strip(), tags=json.dumps(tags), evidence=evidence[:500], workflow_id=workflow_id)
        s.add(l)
        s.commit()
        return lesson_dict(l)


def relevant_lessons(agent: str, task: str, limit: int = 5) -> list[dict]:
    """Lessons for this agent (and for all agents) ranked by word overlap with the task."""
    q = _words(task)
    with Session(engine) as s:
        rows = s.exec(select(Lesson).where(Lesson.active == True, Lesson.agent.in_([agent, "all"]))).all()  # noqa: E712
        scored = []
        for l in rows:
            words = _words(l.text) | {t.lower() for t in json.loads(l.tags)}
            score = len(q & words) + (0.5 if l.agent == agent else 0)
            if score > 0.5:
                scored.append((score, l))
        scored.sort(key=lambda x: (-x[0], -x[1].created_at.timestamp()))
        picked = [l for _, l in scored[:limit]]
        for l in picked:
            l.uses += 1
            s.add(l)
        s.commit()
        return [lesson_dict(l) for l in picked]


def lessons() -> list[dict]:
    with Session(engine) as s:
        rows = s.exec(select(Lesson).where(Lesson.active == True).order_by(Lesson.created_at.desc())).all()  # noqa: E712
        return [lesson_dict(l) for l in rows]


def retire_lesson(lesson_id: str) -> None:
    with Session(engine) as s:
        l = s.get(Lesson, lesson_id)
        if l:
            l.active = False
            s.add(l)
            s.commit()


def lesson_dict(l: Lesson) -> dict:
    return {"id": l.id, "agent": l.agent, "text": l.text, "tags": json.loads(l.tags), "evidence": l.evidence,
            "workflow_id": l.workflow_id, "uses": l.uses, "created_at": l.created_at}
