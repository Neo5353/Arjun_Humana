"""An agent's harness: everything around the model that shapes how it works.

Following Harness² (Google Research, arXiv 2610.14224), a harness has eight editable
components. The model's weights never change; only the harness does.

  system_prompt   who the agent is and how it works
  guardrails      rules it must never break
  memory          standing facts it always knows (lessons are added at run time)
  tool_guidance   when and how to use each tool
  subagents       agents it may hand work to (the orchestrator's roster)
  skills          named procedures for recurring kinds of work
  scripts         deterministic helpers it may run (registered in agents.tools.SCRIPTS)
  plugins         tool packs it can use (artifacts, research, compute, memory, review)
"""
from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field
from typing import Any

COMPONENTS = ["system_prompt", "guardrails", "memory", "tool_guidance", "subagents", "skills", "scripts", "plugins"]


@dataclass
class Harness:
    agent: str
    title: str
    role: str  # one line, shown to the planner when it picks agents
    system_prompt: str = ""
    guardrails: list[str] = field(default_factory=list)
    memory: list[str] = field(default_factory=list)
    tool_guidance: dict[str, str] = field(default_factory=dict)
    subagents: list[str] = field(default_factory=list)
    skills: list[dict] = field(default_factory=list)  # {name, when, steps: [..]}
    scripts: list[str] = field(default_factory=list)
    plugins: list[str] = field(default_factory=list)
    max_iters: int = 8
    strong_model: bool = True
    version: int = 0

    @classmethod
    def from_dict(cls, d: dict) -> "Harness":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: copy.deepcopy(v) for k, v in d.items() if k in known})

    def to_dict(self) -> dict:
        return asdict(self)


def apply_overlay(h: Harness, overlay: dict | None) -> Harness:
    """Return a copy of h with a refinement overlay merged in. Overlays only add; they never remove."""
    if not overlay:
        return h
    out = Harness.from_dict(h.to_dict())
    if overlay.get("system_prompt_addendum"):
        out.system_prompt = (out.system_prompt.rstrip() + "\n\n" + overlay["system_prompt_addendum"].strip()).strip()
    for key in ("guardrails", "memory"):
        for item in overlay.get(key) or []:
            if isinstance(item, str) and item.strip() and item not in getattr(out, key):
                getattr(out, key).append(item.strip())
    for tool, text in (overlay.get("tool_guidance") or {}).items():
        if isinstance(text, str) and text.strip():
            out.tool_guidance[tool] = (out.tool_guidance.get(tool, "") + " " + text.strip()).strip()
    have = {s.get("name") for s in out.skills}
    for sk in overlay.get("skills") or []:
        if isinstance(sk, dict) and sk.get("name") and sk["name"] not in have:
            out.skills.append({"name": sk["name"], "when": sk.get("when", ""), "steps": list(sk.get("steps") or [])})
    return out


def describe_overlay(overlay: dict) -> list[str]:
    """Short human-readable list of what an overlay changes."""
    out = []
    if overlay.get("system_prompt_addendum"):
        out.append("System prompt: " + overlay["system_prompt_addendum"].strip())
    out += [f"Guardrail: {g}" for g in overlay.get("guardrails") or []]
    out += [f"Memory: {m}" for m in overlay.get("memory") or []]
    out += [f"Tool guidance ({t}): {g}" for t, g in (overlay.get("tool_guidance") or {}).items()]
    out += [f"Skill: {s.get('name')} ({s.get('when', '')})" for s in overlay.get("skills") or [] if isinstance(s, dict)]
    return out


def compose_instructions(h: Harness, lessons: list[str], tools: list[str]) -> str:
    """Turn a harness into the instructions of the agent's DSPy signature."""
    parts = [h.system_prompt.strip()]
    if h.guardrails:
        parts.append("Guardrails (never break these):\n" + "\n".join(f"- {g}" for g in h.guardrails))
    if h.memory:
        parts.append("What you know:\n" + "\n".join(f"- {m}" for m in h.memory))
    if lessons:
        parts.append("Lessons from earlier tasks (apply when relevant):\n" + "\n".join(f"- {l}" for l in lessons))
    guidance = {t: g for t, g in h.tool_guidance.items() if t in tools}
    if guidance:
        parts.append("Tool guidance:\n" + "\n".join(f"- {t}: {g}" for t, g in guidance.items()))
    if h.skills:
        parts.append("Skills:\n" + "\n".join(
            f"- {s['name']} (use when {s.get('when', 'relevant')}): " + "; ".join(s.get("steps") or []) for s in h.skills))
    parts.append("Put every deliverable in an artifact with the artifact tools; the user sees artifacts in a side pane. "
                 "Your final `result` is a short summary (2-4 sentences) of what you did and which artifacts you made.")
    return "\n\n".join(p for p in parts if p)


def overlay_is_empty(overlay: dict[str, Any] | None) -> bool:
    return not overlay or not any(overlay.get(k) for k in ("system_prompt_addendum", "guardrails", "memory", "tool_guidance", "skills"))
