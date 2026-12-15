"""Tools the specialist agents call from their ReAct loop, grouped in plugins.

Each tool is a plain function with type hints and a docstring; DSPy builds the tool schema
from them. Every call is traced to the plan pane. In a probe (a sandboxed trial run during
harness refinement) artifacts are kept in memory and never saved.
"""
from __future__ import annotations

import ast
import functools
import ipaddress
import json
import math
import operator
import re
import socket
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlparse

import httpx
from sqlmodel import Session, select

from .. import config
from ..db import Artifact, engine, meta, now
from ..harness import store


@dataclass
class ToolContext:
    workflow_id: str
    step_id: str
    agent: str
    emit: Callable[[str, Any], None] | None = None  # emit(name, value) -> CUSTOM event
    sandbox: bool = False
    sandbox_artifacts: dict[str, dict] = field(default_factory=dict)
    created: list[str] = field(default_factory=list)
    trace: list[dict] = field(default_factory=list)

    def log(self, kind: str, text: str, tool: str | None = None) -> None:
        entry = {"t": time.time(), "kind": kind, "text": text[:4000], "tool": tool}
        self.trace.append(entry)
        if self.emit and not self.sandbox:
            self.emit("trace", {"step_id": self.step_id, "entry": entry})


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:48] or "untitled"


# --- artifact storage ------------------------------------------------------------

def save_artifact(ctx: ToolContext, kind: str, title: str, data: dict, key: str | None = None) -> str:
    key = key or f"{kind}:{_slug(title)}"
    if ctx.sandbox:
        ctx.sandbox_artifacts[key] = {"key": key, "kind": kind, "title": title, "data": data}
        ctx.created.append(key)
        return key
    with Session(engine) as s:
        a = s.exec(select(Artifact).where(Artifact.workflow_id == ctx.workflow_id, Artifact.key == key)).first()
        if a:
            a.version += 1
            a.title, a.data, a.updated_at, a.agent, a.step_id = title, json.dumps(data, default=str), now(), ctx.agent, ctx.step_id
        else:
            a = Artifact(workflow_id=ctx.workflow_id, key=key, kind=kind, title=title, data=json.dumps(data, default=str),
                         agent=ctx.agent, step_id=ctx.step_id)
        s.add(a)
        s.commit()
        s.refresh(a)
        m = meta(a)
    if key not in ctx.created:
        ctx.created.append(key)
    if ctx.emit:
        ctx.emit("artifact", {**m, "data": data, "open": True})
    return key


def get_artifact(ctx: ToolContext, key: str) -> dict | None:
    if ctx.sandbox and key in ctx.sandbox_artifacts:
        return ctx.sandbox_artifacts[key]
    with Session(engine) as s:
        a = s.exec(select(Artifact).where(Artifact.workflow_id == ctx.workflow_id, Artifact.key == key)).first()
        return {"key": a.key, "kind": a.kind, "title": a.title, "data": json.loads(a.data), "agent": a.agent} if a else None


def all_artifacts(ctx: ToolContext) -> list[dict]:
    with Session(engine) as s:
        rows = s.exec(select(Artifact).where(Artifact.workflow_id == ctx.workflow_id).order_by(Artifact.created_at)).all()
        out = [{"key": a.key, "kind": a.kind, "title": a.title, "agent": a.agent} for a in rows]
    if ctx.sandbox:
        out += [{"key": k, "kind": v["kind"], "title": v["title"], "agent": ctx.agent} for k, v in ctx.sandbox_artifacts.items()]
    return out


def render(art: dict) -> str:
    """Plain-text view of an artifact for an agent to read."""
    d, kind = art["data"], art["kind"]
    if kind == "document":
        return d.get("markdown", "")
    if kind == "table":
        lines = [" | ".join(map(str, d.get("columns", [])))] + [" | ".join(map(str, r)) for r in d.get("rows", [])]
        return "\n".join(lines)
    if kind == "chart":
        return json.dumps({k: d.get(k) for k in ("chart_type", "x", "series", "unit")})
    if kind == "code":
        return f"```{d.get('language', '')}\n{d.get('code', '')}\n```"
    if kind == "review":
        return json.dumps(d)
    return json.dumps(d)[:6000]


# --- safe arithmetic ---------------------------------------------------------------

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"round": round, "min": min, "max": max, "sum": sum, "abs": abs, "sqrt": math.sqrt, "log": math.log,
          "log10": math.log10, "exp": math.exp, "ceil": math.ceil, "floor": math.floor}


def safe_eval(expr: str) -> float:
    def ev(n: ast.AST) -> Any:
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            left, right = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(right) > 100:
                raise ValueError("exponent too large")
            return _OPS[type(n.op)](left, right)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
            return _FUNCS[n.func.id](*[ev(a) for a in n.args])
        if isinstance(n, (ast.List, ast.Tuple)):
            return [ev(e) for e in n.elts]
        raise ValueError(f"not allowed: {ast.dump(n)[:60]}")
    return ev(ast.parse(expr.replace(",", "") if re.fullmatch(r"[\d,.\s]+", expr) else expr, mode="eval"))


# --- URL fetching -------------------------------------------------------------------

def _public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return False
    return True


def fetch_text(url: str, limit: int = 8000) -> str:
    for _ in range(4):
        p = urlparse(url)
        if p.scheme not in ("http", "https") or not p.hostname:
            return "Error: only http and https URLs can be fetched."
        if not config.ALLOW_PRIVATE_URLS and not _public_host(p.hostname):
            return f"Error: {p.hostname} is not a public host, so it was not fetched."
        r = httpx.get(url, timeout=15, follow_redirects=False, headers={"User-Agent": "Arjun_Humana-agent/0.1"})
        if r.is_redirect and r.headers.get("location"):
            url = str(r.url.join(r.headers["location"]))
            continue
        if r.status_code >= 400:
            return f"Error: HTTP {r.status_code} from {url}"
        text = r.text
        if "html" in r.headers.get("content-type", ""):
            text = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", text)
            text = re.sub(r"(?s)<[^>]+>", " ", text)
            text = re.sub(r"&nbsp;", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text[:limit] + (" …(truncated)" if len(text) > limit else "")
    return "Error: too many redirects."


# --- deterministic scripts (Harness² "scripts" component) ---------------------------

def _script_word_count(art: dict) -> str:
    text = render(art)
    words = len(re.findall(r"\w+", text))
    heads = len(re.findall(r"(?m)^#{1,6} ", text))
    return f"{words} words, {heads} headings, about {max(1, round(words / 230))} min read"


def _script_table_stats(art: dict) -> str:
    if art["kind"] != "table":
        return "Error: table_stats needs a table artifact."
    cols, rows = art["data"].get("columns", []), art["data"].get("rows", [])
    out = [f"{len(rows)} rows, {len(cols)} columns"]
    for i, c in enumerate(cols):
        nums = []
        for r in rows:
            try:
                nums.append(float(str(r[i]).replace(",", "").replace("%", "").replace("$", "").replace("€", "")))
            except (ValueError, IndexError):
                pass
        if nums and len(nums) == len(rows):
            out.append(f"{c}: min {min(nums):g}, max {max(nums):g}, sum {sum(nums):g}, mean {sum(nums) / len(nums):g}")
    return "; ".join(out)


SCRIPTS: dict[str, tuple[str, Callable[[dict], str]]] = {
    "word_count": ("Count words, headings and reading time of an artifact", _script_word_count),
    "table_stats": ("Row count and min/max/sum/mean of each numeric column of a table artifact", _script_table_stats),
}


# --- tool factory -------------------------------------------------------------------

def make_tools(ctx: ToolContext, plugins: list[str], scripts: list[str]) -> list[Callable]:
    """Build the tool functions for one agent run, each wrapped so its calls are traced."""

    def create_document(title: str, markdown: str) -> str:
        """Create (or replace, if the title exists) a Markdown document artifact. Returns its key."""
        return f"Saved document artifact {save_artifact(ctx, 'document', title, {'markdown': markdown})}"

    def create_table(title: str, columns: list[str], rows: list[list[Any]], unit: str = "") -> str:
        """Create a table artifact. rows is a list of rows, each a list of cell values in column order."""
        rows = [list(r) + [""] * (len(columns) - len(r)) if isinstance(r, list) else [r] for r in rows]
        return f"Saved table artifact {save_artifact(ctx, 'table', title, {'columns': columns, 'rows': rows, 'unit': unit})}"

    def create_chart(title: str, chart_type: str, x: list[str], series: list[dict], unit: str = "") -> str:
        """Create a chart artifact. chart_type is bar, line or pie. x holds the category labels; series is a list of
        {"name": str, "data": [numbers, one per x label]}."""
        chart_type = chart_type if chart_type in ("bar", "line", "pie") else "bar"
        clean = [{"name": str(s.get("name", f"Series {i + 1}")), "data": [float(v) if v is not None else None for v in s.get("data", [])]}
                 for i, s in enumerate(series) if isinstance(s, dict)]
        return f"Saved chart artifact {save_artifact(ctx, 'chart', title, {'chart_type': chart_type, 'x': [str(v) for v in x], 'series': clean, 'unit': unit})}"

    def create_code(title: str, language: str, code: str, how_to_run: str = "") -> str:
        """Create a code artifact (one file). title is the file name."""
        return f"Saved code artifact {save_artifact(ctx, 'code', title, {'language': language, 'code': code, 'how_to_run': how_to_run})}"

    def list_artifacts() -> str:
        """List every artifact in this workflow (key, kind, title, author)."""
        arts = all_artifacts(ctx)
        return "\n".join(f"{a['key']} ({a['kind']}, by {a['agent']}): {a['title']}" for a in arts) or "No artifacts yet."

    def read_artifact(key: str) -> str:
        """Read an artifact's content by its key."""
        a = get_artifact(ctx, key)
        return render(a)[:12000] if a else f"No artifact with key {key}. Use list_artifacts."

    def fetch_url(url: str) -> str:
        """Fetch a public web page and return its text (first 8000 characters)."""
        try:
            return fetch_text(url)
        except Exception as e:  # network errors are observations, not crashes
            return f"Error fetching {url}: {str(e)[:200]}"

    def calculate(expression: str) -> str:
        """Evaluate one arithmetic expression, e.g. "(1200 - 950) / 950 * 100". Supports + - * / ** % and
        round, min, max, sum, abs, sqrt, log, log10, exp, ceil, floor."""
        try:
            v = safe_eval(expression)
            return f"{expression} = {round(v, 6) if isinstance(v, float) else v}"
        except Exception as e:
            return f"Error: {e}"

    def recall(query: str) -> str:
        """Search lessons from earlier tasks and this workflow's notes."""
        from ..db import Workflow
        found = store.relevant_lessons(ctx.agent, query, limit=5)
        with Session(engine) as s:
            wf = s.get(Workflow, ctx.workflow_id)
            notes = (wf.get_state().get("notes") if wf else None) or []
        q = set(query.lower().split())
        notes = [n for n in notes if q & set(n["text"].lower().split())][-5:]
        lines = [f"Lesson: {l['text']}" for l in found] + [f"Note from {n['agent']}: {n['text']}" for n in notes]
        return "\n".join(lines) or "Nothing relevant found."

    def note(text: str) -> str:
        """Save a short note other agents in this workflow can recall (a decision, an assumption, a key fact)."""
        if ctx.sandbox:
            return "Noted (probe run, not saved)."
        from ..db import update_state
        update_state(ctx.workflow_id, lambda st: st.setdefault("notes", []).append(
            {"agent": ctx.agent, "text": text[:500], "step_id": ctx.step_id}))
        return "Noted."

    def create_review(title: str, checks: list[dict], verdict: str) -> str:
        """Record a review. checks is a list of {"item": str, "ok": bool, "note": str}; verdict is pass, pass_with_notes or fail."""
        clean = [{"item": str(c.get("item", "")), "ok": bool(c.get("ok")), "note": str(c.get("note", ""))} for c in checks if isinstance(c, dict)]
        verdict = verdict if verdict in ("pass", "pass_with_notes", "fail") else ("pass" if all(c["ok"] for c in clean) else "fail")
        return f"Saved review artifact {save_artifact(ctx, 'review', title, {'checks': clean, 'verdict': verdict})}"

    def run_script(name: str, artifact_key: str) -> str:
        """Run a deterministic script on an artifact. Available scripts are listed in this tool's description."""
        if name not in scripts or name not in SCRIPTS:
            return f"Error: script {name} is not enabled. Enabled: {', '.join(scripts) or 'none'}"
        a = get_artifact(ctx, artifact_key)
        return SCRIPTS[name][1](a) if a else f"No artifact with key {artifact_key}."

    if scripts:
        run_script.__doc__ = "Run a deterministic script on an artifact. Scripts: " + "; ".join(
            f"{n}: {SCRIPTS[n][0]}" for n in scripts if n in SCRIPTS)

    packs = {
        "artifacts": [create_document, create_table, create_chart, create_code, list_artifacts, read_artifact],
        "research": [fetch_url],
        "compute": [calculate],
        "memory": [recall, note],
        "review": [create_review],
    }
    chosen: list[Callable] = []
    for p in plugins:
        for f in packs.get(p, []):
            if f not in chosen:
                chosen.append(f)
    if scripts:
        chosen.append(run_script)
    return [_traced(ctx, f) for f in chosen]


def _traced(ctx: ToolContext, f: Callable) -> Callable:
    @functools.wraps(f)
    def wrapper(*args, **kwargs):
        shown = json.dumps(kwargs, default=str)
        ctx.log("action", f"{f.__name__}({shown[:600]}{'…' if len(shown) > 600 else ''})", tool=f.__name__)
        try:
            out = f(*args, **kwargs)
        except Exception as e:
            out = f"Error: {e}"
        ctx.log("observation", str(out)[:1500], tool=f.__name__)
        return out
    return wrapper
