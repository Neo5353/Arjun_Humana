"""The orchestrator's planning and routing programs (DSPy), with demo fallbacks."""
from __future__ import annotations

import re

from .. import llm
from ..harness import store
from ..harness.spec import compose_instructions
from .demo import topic_of


def catalog() -> list[dict]:
    return [{"agent": h.agent, "title": h.title, "role": h.role, "tools": h.plugins} for h in store.specialists()]


def plan(request: str, previous: str = "") -> dict:
    """Return {"goal", "steps": [{id, title, agent, instructions, depends_on}]}."""
    orch = store.load("orchestrator")
    lessons = [l["text"] for l in store.relevant_lessons("orchestrator", request)]
    agents = catalog()
    names = {a["agent"] for a in agents}

    def demo() -> dict:
        t = request.lower()
        topic = topic_of(request)
        steps = [{"id": "s1", "title": f"Research {topic}", "agent": "researcher", "depends_on": [],
                  "instructions": f"Gather background, drivers, constraints and open questions for: {request}"}]
        mids = []
        if re.search(r"\b(cost|revenue|forecast|budget|market|roi|pric|compar|analy|metric|kpi|estimate|number|data|spend|saving)", t):
            steps.append({"id": "s2", "title": "Analyse the numbers", "agent": "analyst", "depends_on": ["s1"],
                          "instructions": f"Build a scenario model with a table and a chart for: {request}"})
            mids.append("s2")
        if re.search(r"\b(code|api|integrat|script|sql|build|app|automat|pipeline|system|architect|deploy|service)", t):
            sid = f"s{len(steps) + 1}"
            steps.append({"id": sid, "title": "Design and build", "agent": "engineer", "depends_on": ["s1"],
                          "instructions": f"Write a short technical design and the code it needs for: {request}"})
            mids.append(sid)
        wid = f"s{len(steps) + 1}"
        steps.append({"id": wid, "title": "Write the deliverable", "agent": "writer", "depends_on": mids or ["s1"],
                      "instructions": f"Write the final deliverable for: {request}. Use only the team's artifacts."})
        steps.append({"id": f"s{len(steps) + 1}", "title": "Review against the request", "agent": "reviewer", "depends_on": [wid],
                      "instructions": f"Check every artifact against the request and record a review: {request}"})
        return {"goal": topic[:1].upper() + topic[1:], "steps": steps}

    pred = llm.predict(
        "request, agents, previous_work -> goal: str, steps_json: str",
        compose_instructions(orch, lessons, []) + "\n\nReturn steps_json as a JSON list of steps: {id: 's1'.., title (short), "
        "agent (one of the agents), instructions (what exactly to produce, 1-3 sentences), depends_on (list of step ids)}. "
        "goal is the request restated in under 12 words.",
        demo, strong=True, cot=True, request=request, agents=agents, previous_work=previous or "none")
    if isinstance(pred, dict):
        return pred
    steps = llm.parse_json(getattr(pred, "steps_json", ""), [])
    return _validate({"goal": str(getattr(pred, "goal", "") or topic_of(request)), "steps": steps}, names) or demo()


def _validate(p: dict, names: set[str]) -> dict | None:
    steps = [s for s in p.get("steps") or [] if isinstance(s, dict) and s.get("agent") in names and s.get("instructions")]
    if not steps:
        return None
    ids = set()
    for i, s in enumerate(steps):
        s["id"] = str(s.get("id") or f"s{i + 1}")
        if s["id"] in ids:
            s["id"] = f"s{i + 1}"
        ids.add(s["id"])
        s["title"] = str(s.get("title") or s["instructions"][:50])
    seen: set[str] = set()
    for s in steps:  # only backward dependencies, so the plan is always a DAG
        s["depends_on"] = [d for d in s.get("depends_on") or [] if d in seen]
        seen.add(s["id"])
    if steps[-1]["agent"] != "reviewer" and "reviewer" in names:
        steps.append({"id": f"s{len(steps) + 1}", "title": "Review against the request", "agent": "reviewer",
                      "depends_on": [steps[-1]["id"]], "instructions": "Check every artifact against the request and record a review."})
    return {"goal": p["goal"], "steps": steps}


def route(message: str, has_plan: bool, artifacts: list[str]) -> str:
    """new_task | question | revise"""
    def demo() -> str:
        if not has_plan:
            return "new_task"
        t = message.lower().strip()
        if re.match(r"^(change|update|revise|edit|shorten|expand|rewrite|make (it|the)|add|remove|fix)\b", t):
            return "revise"
        return "question" if t.endswith("?") else "new_task"

    pred = llm.predict(
        "message, has_existing_plan: bool, artifacts -> intent: str",
        "Classify the user's chat message for an orchestrator of AI agents. intent is exactly one of: new_task (a new piece "
        "of work), revise (change existing artifacts), question (asks about the work done so far; no new work).",
        demo, strong=False, message=message, has_existing_plan=str(has_plan), artifacts=artifacts)
    intent = pred if isinstance(pred, str) else str(getattr(pred, "intent", "")).strip().lower()
    return intent if intent in ("new_task", "question", "revise") else demo()


def answer(question: str, context: str) -> str:
    def demo() -> str:
        return ("In demo mode I can't read the artifacts closely. Open them in the artifact pane, or set a model in `.env` "
                "and ask again. To change something, start your message with *change*, *update* or *add*.")
    pred = llm.predict(
        "question, workflow_context -> answer",
        "You are the orchestrator of a team of AI agents. Answer the user's question about the work briefly, using only the "
        "workflow context. Name artifacts by title. If the context doesn't answer it, say so and suggest a next step.",
        demo, strong=False, question=question, workflow_context=context)
    return pred if isinstance(pred, str) else str(getattr(pred, "answer", "") or demo())


def summarize(request: str, steps: list[dict], review: dict | None) -> str:
    def demo() -> str:
        verdict = {"pass": "passed review", "pass_with_notes": "passed review with notes", "fail": "did not pass review"}.get((review or {}).get("verdict", ""), "is done")
        done = [s for s in steps if s["status"] == "done"]
        return f"The workflow {verdict}. {len(done)} of {len(steps)} steps finished; the results are open in the artifact pane."
    pred = llm.predict(
        "request, steps, review -> summary",
        "Write a 2-4 sentence report to the user on what the agent team produced for their request: the main outcome first, "
        "then the review verdict and anything they must check. No new facts.",
        demo, strong=False, request=request, steps=[{k: s.get(k) for k in ("title", "agent", "status", "summary")} for s in steps], review=review or {})
    return pred if isinstance(pred, str) else str(getattr(pred, "summary", "") or demo())
