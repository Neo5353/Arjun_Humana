"""Settings, read from the repository's .env file and the environment."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[3]          # repository root
SERVICE = Path(__file__).resolve().parents[1]       # services/agents
load_dotenv(ROOT / ".env")

DATA_DIR = Path(os.getenv("AH_DATA_DIR") or ROOT / "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)
HARNESS_DIR = SERVICE / "harnesses"                  # the base harness of every agent, as YAML

# Models are "provider/model" strings, e.g. anthropic/claude-opus-5-5, gemini/gemini-2.5-pro,
# openai/gpt-5, ollama/llama3.1. The strong model plans, writes and judges; the fast model
# runs routine steps. Without a model the app runs in demo mode.
LLM_MODEL_STRONG = os.getenv("AH_LLM_MODEL_STRONG", "anthropic/claude-opus-5-5")
LLM_MODEL_FAST = os.getenv("AH_LLM_MODEL_FAST", "anthropic/claude-haiku-5-5")
LLM_API_KEY = os.getenv("AH_LLM_API_KEY", "")
LLM_API_BASE = os.getenv("AH_LLM_API_BASE", "")
FORCE_DEMO = os.getenv("AH_DEMO", "").lower() in ("1", "true", "yes")

# Harness² task-level recursion budget: candidate harness refinements proposed and probed
# per step before the step runs. 0 turns refinement off.
REFINE_K = int(os.getenv("AH_REFINE_K", "1"))
# Minimum probe-score gain (0-10 scale) before a refinement is offered for adoption.
ADOPT_MIN_GAIN = float(os.getenv("AH_ADOPT_MIN_GAIN", "1.0"))
# Seconds between scripted events in demo mode, so the panes can be followed.
DEMO_PACE = float(os.getenv("AH_DEMO_PACE", "0.35"))
# fetch_url may only reach public hosts unless this is set (for intranet deployments).
ALLOW_PRIVATE_URLS = os.getenv("AH_ALLOW_PRIVATE_URLS", "").lower() in ("1", "true", "yes")

_PROVIDER_KEY_ENV = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY",
                     "google": "GEMINI_API_KEY", "mistral": "MISTRAL_API_KEY", "groq": "GROQ_API_KEY",
                     "openrouter": "OPENROUTER_API_KEY", "deepseek": "DEEPSEEK_API_KEY"}
_NO_KEY = {"ollama", "ollama_chat", "vertex_ai", "bedrock", "azure"}  # local, or cloud credentials from the environment


def provider(model: str) -> str:
    return model.split("/", 1)[0] if "/" in model else ""


def llm_configured() -> bool:
    if FORCE_DEMO or not LLM_MODEL_STRONG:
        return False
    p = provider(LLM_MODEL_STRONG)
    return bool(LLM_API_KEY or p in _NO_KEY or os.getenv(_PROVIDER_KEY_ENV.get(p, "") or "_none_"))
