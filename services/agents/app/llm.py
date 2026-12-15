"""Model access through DSPy, with demo mode when no model is configured.

DSPy reaches each provider from a "provider/model" string (Anthropic, Gemini, Vertex AI,
OpenAI, Azure, Bedrock, Mistral, Groq, Ollama, any OpenAI-compatible endpoint), so the
agents run unchanged on any of them.
"""
from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from typing import Any, Callable

import dspy

from . import config

log = logging.getLogger("ah.llm")


def mode() -> str:
    return "llm" if config.llm_configured() else "demo"


def describe() -> dict:
    if mode() == "demo":
        return {"mode": "demo", "label": "Demo mode (no AI model)", "strong": "", "fast": ""}
    return {"mode": "llm", "label": config.LLM_MODEL_STRONG, "strong": config.LLM_MODEL_STRONG,
            "fast": config.LLM_MODEL_FAST or config.LLM_MODEL_STRONG}


@lru_cache(maxsize=8)
def _lm(model: str, max_tokens: int) -> dspy.LM:
    kw = {k: v for k, v in {"api_key": config.LLM_API_KEY, "api_base": config.LLM_API_BASE}.items() if v}
    return dspy.LM(model, max_tokens=max_tokens, cache=False, num_retries=2, **kw)


def lm(strong: bool = True, max_tokens: int = 16000) -> dspy.LM:
    model = config.LLM_MODEL_STRONG if strong or not config.LLM_MODEL_FAST else config.LLM_MODEL_FAST
    return _lm(model, max_tokens)


def predict(signature: str, instructions: str, fallback: Callable[[], Any], strong: bool = True, cot: bool = False, **inputs) -> Any:
    """Run one DSPy prediction. Returns the Prediction, or fallback() in demo mode or on error."""
    if mode() == "demo":
        return fallback()
    try:
        sig = dspy.Signature(signature, instructions)
        prog = dspy.ChainOfThought(sig) if cot else dspy.Predict(sig)
        with dspy.context(lm=lm(strong)):
            return prog(**{k: v if isinstance(v, str) else json.dumps(v, default=str) for k, v in inputs.items()})
    except Exception as e:  # never break the workflow because a model call failed
        log.warning("model call failed, using fallback: %s", str(e)[:300])
        return fallback()


def parse_json(text: Any, default: Any) -> Any:
    """Parse JSON a model wrote, tolerating code fences and surrounding prose."""
    if isinstance(text, (dict, list)):
        return text
    if not isinstance(text, str):
        return default
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except Exception:
        m = re.search(r"(\{.*\}|\[.*\])", t, re.S)
        if m:
            try:
                return json.loads(m.group(1))
            except Exception:
                pass
    return default
