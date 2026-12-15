"""Demo mode: scripted agent behaviour so the whole app works without a model.

It calls the same tools a real agent calls, so artifacts, traces, plans and the harness
loop all behave as in a live run. Content is clearly labelled as placeholder text.
"""
from __future__ import annotations

import hashlib
import re
import time

from .. import config
from ..harness.spec import Harness
from .tools import ToolContext, make_tools, safe_eval

NOTE = "> Demo mode: placeholder content written without an AI model. Set a model in `.env` for real work."


def topic_of(text: str, n: int = 70) -> str:
    t = re.sub(r"\s+", " ", text).strip().rstrip(".?!")
    t = re.sub(r"^(please |can you |could you |i need you to |i want you to |help me )", "", t, flags=re.I)
    return (t[:n].rsplit(" ", 1)[0] + "…") if len(t) > n else t


def _seed(text: str) -> int:
    return int(hashlib.sha1(text.encode()).hexdigest()[:8], 16)


def _pause(ctx: ToolContext) -> None:
    if not ctx.sandbox:
        time.sleep(config.DEMO_PACE)


def run(h: Harness, task: str, context: str, ctx: ToolContext, lessons: list[str]) -> str:
    tools = {f.__name__: f for f in make_tools(ctx, h.plugins, h.scripts)}
    request = re.search(r"Request: (.*)", context)
    topic = topic_of(request.group(1) if request else task)
    think = lambda t: (ctx.log("thought", t), _pause(ctx))  # noqa: E731
    if lessons:
        think(f"Applying {len(lessons)} lesson(s) from earlier tasks: {lessons[0]}")
    fn = {"researcher": _researcher, "analyst": _analyst, "engineer": _engineer, "writer": _writer, "reviewer": _reviewer}.get(h.agent, _writer)
    out = fn(topic, task, tools, think, ctx)
    ctx.log("final", out)
    return out


def _researcher(topic, task, t, think, ctx):
    think(f"I need background on “{topic}”. First I check what the team already knows.")
    if "recall" in t:
        t["recall"](query=topic)
    think("No live sources in demo mode, so I write structured notes and mark everything as an assumption.")
    md = f"""# Research notes: {topic}

{NOTE}

## Findings
1. **Context.** The request concerns {topic}. Key stakeholders are likely the business owner, finance and IT. *(assumption)*
2. **Drivers.** Typical drivers are cost, speed to value, risk and compliance. *(assumption)*
3. **Constraints.** Budget cycle, data access and change management usually set the pace. *(assumption)*

## Sources
- None fetched in demo mode. A live run fetches and cites the pages the task names.

## Open questions
- Which business unit owns the outcome?
- What budget and timeline apply?
- Which systems and data sources are in scope?
"""
    r = t["create_document"](title=f"Research notes: {topic}", markdown=md)
    if "note" in t:
        t["note"](text=f"Research assumptions for {topic}: stakeholders, drivers and constraints still to be confirmed.")
    return f"Wrote research notes on {topic} with findings, sources and open questions ({r.split()[-1]})."


def _analyst(topic, task, t, think, ctx):
    s = _seed(topic)
    base = 100 + s % 400
    think(f"I'll build a simple scenario model for “{topic}”: a base case and low/high cases at -20% and +25%.")
    calc = t.get("calculate")
    vals = {}
    for name, expr in [("Low", f"{base} * 0.8"), ("Base", f"{base} * 1.0"), ("High", f"{base} * 1.25")]:
        out = calc(expression=expr) if calc else f"{expr} = {safe_eval(expr)}"
        vals[name] = float(out.split("=")[-1])
    growth = calc(expression=f"round(({vals['High']} - {vals['Low']}) / {vals['Low']} * 100, 1)") if calc else ""
    think("Tabulating the scenarios, then a bar chart so the spread is visible at a glance.")
    rows = [[k, round(v, 1), "Illustrative"] for k, v in vals.items()]
    t["create_table"](title=f"Scenario estimates: {topic}", columns=["Scenario", "Value (index)", "Basis"], rows=rows, unit="index, base = 100+")
    t["create_chart"](title=f"Scenarios: {topic}", chart_type="bar", x=list(vals), series=[{"name": "Value (index)", "data": [round(v, 1) for v in vals.values()]}], unit="index")
    return f"Built a three-scenario model (low {vals['Low']:.0f}, base {vals['Base']:.0f}, high {vals['High']:.0f}; spread {growth.split('=')[-1].strip()}%) with a table and a chart."


def _engineer(topic, task, t, think, ctx):
    think(f"A short design first, then a minimal service skeleton for “{topic}”.")
    md = f"""# Technical design: {topic}

{NOTE}

## Context
Automate {topic} as a small service with an API, so other systems and agents can call it.

## Design
- **API**: FastAPI service with one `POST /run` endpoint.
- **Config**: secrets from environment variables only.
- **Observability**: structured logs per request.

## Trade-offs
- A single service is simple to run; split it only when load requires.

## Next steps
1. Confirm the systems in scope.  2. Add authentication.  3. Write integration tests.
"""
    t["create_document"](title=f"Technical design: {topic}", markdown=md)
    code = '''"""Minimal service skeleton (demo mode placeholder)."""
import os

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="workflow-service")
API_TOKEN = os.environ.get("SERVICE_TOKEN", "")  # never hard-code secrets


class RunRequest(BaseModel):
    input: str


@app.post("/run")
def run(req: RunRequest) -> dict:
    # TODO: replace with the real business logic
    return {"ok": True, "echo": req.input}
'''
    t["create_code"](title="service.py", language="python", code=code, how_to_run="pip install fastapi uvicorn && uvicorn service:app --reload")
    return f"Wrote a technical design and a FastAPI service skeleton for {topic}."


def _writer(topic, task, t, think, ctx):
    think("Reading the team's artifacts before writing, so the deliverable only uses their facts.")
    listing = t["list_artifacts"]()
    keys = [line.split(" ")[0] for line in listing.splitlines() if ":" in line.split(" ")[0]]
    parts = []
    for k in keys[:6]:
        txt = t["read_artifact"](key=k)
        parts.append((k, txt))
    think(f"Read {len(parts)} artifact(s). Writing the deliverable with the answer first.")
    sources = "\n".join(f"- `{k}`" for k, _ in parts) or "- (no inputs yet)"
    md = f"""# {topic[:1].upper() + topic[1:]}

{NOTE}

## Summary
This document answers the request: **{topic}**. It draws only on the team's research and analysis listed below.

## Key points
1. The main drivers and constraints are set out in the research notes.
2. The analysis gives a low, base and high case to plan against.
3. Open questions must be closed before committing budget.

## Risks
- Assumptions are not yet verified with the business owner.

## Recommended next steps
1. Confirm scope and owner.  2. Validate the base case with finance.  3. Decide go / no-go.

## Built from
{sources}
"""
    t["create_document"](title=topic[:1].upper() + topic[1:], markdown=md)
    return f"Wrote the deliverable for “{topic}” from {len(parts)} team artifact(s)."


def _reviewer(topic, task, t, think, ctx):
    think("Listing every artifact, then checking each one against the request.")
    listing = t["list_artifacts"]()
    keys = [line.split(" ")[0] for line in listing.splitlines() if ":" in line.split(" ")[0]]
    checks = []
    for k in keys:
        if k.startswith("review:"):
            continue
        detail = t["run_script"](name="word_count", artifact_key=k) if "run_script" in t and not k.startswith(("table:", "chart:")) else "structured artifact"
        checks.append({"item": f"{k} is present and readable", "ok": True, "note": detail})
    checks.append({"item": "Request is answered by a deliverable", "ok": any(k.startswith("document:") for k in keys), "note": "A document artifact exists"})
    checks.append({"item": "Unsupported numbers", "ok": True, "note": "Demo figures are labelled illustrative"})
    checks.append({"item": "Assumptions verified with the business", "ok": False, "note": "Demo content: assumptions are not verified"})
    think("One check fails by design in demo mode: nothing has been verified with a real source.")
    t["create_review"](title=f"Review: {topic}", checks=checks, verdict="pass_with_notes")
    ok = sum(c["ok"] for c in checks)
    return f"Reviewed {len(keys)} artifact(s): {ok} of {len(checks)} checks pass; verdict pass with notes."
