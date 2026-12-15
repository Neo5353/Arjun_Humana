# Arjun_Humana

An orchestrator and a team of specialist AI agents for enterprise workflows, in a web app with three panes:

- **Chat**: describe the work, ask questions about the results, or ask for changes.
- **Plan**: the orchestrator's plan, one step per specialist. Each step shows its status and timing, how the agent's harness was refined for it, the lessons it used, and every thought, tool call and result.
- **Artifacts**: what the agents produce: documents, tables, charts, code and the reviewer's verdict.

The agents are [DSPy](https://dspy.ai) ReAct programs. Their instructions, rules, memory, skills and tools come from a **harness** that improves itself over time, following Google Research's [Harness²](https://github.com/google-research/harness2) design.

## Quick start (Mac)

You need [uv](https://docs.astral.sh/uv/) and Node.js 20+ (`brew install uv node`).

```bash
./scripts/setup.sh   # once: installs dependencies and creates .env
./scripts/dev.sh     # backend on :8000, web app on :3000
```

Open http://localhost:3000 and describe a piece of work.

Without a model key the app runs in **demo mode**. The agents follow scripts and write clearly labelled placeholder content, so you can try every pane and the whole Harness² loop offline. For real work, add a key to `.env`:

```bash
AH_LLM_MODEL_STRONG=anthropic/claude-opus-5-5   # plans, writes, reviews, proposes refinements
AH_LLM_MODEL_FAST=anthropic/claude-haiku-5-5    # researcher, analyst, judge, routing
ANTHROPIC_API_KEY=sk-ant-...
```

Any provider DSPy supports works: `gemini/...`, `vertex_ai/...`, `openai/...`, `azure/...`, `bedrock/...`, `ollama/...`, and others. Set the matching key (`GEMINI_API_KEY`, `OPENAI_API_KEY`, ...) or `AH_LLM_API_KEY`.

## How a workflow runs

1. **Route.** The orchestrator decides whether your message is new work, a change to existing artifacts, or a question. Questions are answered directly, with no new plan.
2. **Plan.** It writes 3 to 6 steps, gives each to a specialist, and records which steps depend on which. Every plan ends with a review.
3. **Run.** Steps whose dependencies are done run in parallel. Each step:
   - loads the agent's active harness and the lessons that match the task,
   - refines the harness for this task (Harness² task-level recursion, below),
   - runs `dspy.ReAct` with the agent's tools until it submits a summary.
4. **Report.** The orchestrator summarises the result and the review verdict in chat.
5. **Reflect.** Lessons from the run are saved, and refinements that clearly helped are proposed as new harness versions (Harness² harnessing-level recursion).

### The team

| Agent | Does | Tools |
|---|---|---|
| Orchestrator | Plans, routes, reports | (none: plans with DSPy) |
| Researcher | Background, facts, sources | artifacts, fetch public URLs, recall/notes |
| Analyst | Numbers, tables, charts | artifacts, calculator, recall/notes |
| Engineer | Designs and code | artifacts, calculator, recall/notes |
| Writer | The final deliverable | artifacts, recall/notes |
| Reviewer | Checks everything against the request | artifacts, review, recall/notes |

Add an agent by dropping a YAML file into [`services/agents/harnesses/`](services/agents/harnesses/). The planner picks it up automatically.

## Harness²

[Harness²](https://arxiv.org/abs/2610.14224) improves an agent by editing its harness, never the model. Google's release is a Linux command-line research tool that drives the OpenCode and Codex coding agents and has no Python API. This project rebuilds the same design in Python on top of DSPy instead.

**A harness has eight editable parts:** system prompt, guardrails, memory, tool guidance, subagents, skills, scripts and plugins ([`harness/spec.py`](services/agents/app/harness/spec.py)).

**Task-level recursion**, before every step ([`harness/refine.py`](services/agents/app/harness/refine.py)):

- **Propose**: the strong model suggests `AH_REFINE_K` small, additive changes to the agent's harness for this task.
- **Probe**: the agent runs a short sandboxed trial with the base harness and with each candidate. The trial's artifacts are never saved. A judge scores each trial from 0 to 10.
- **Compose**: every candidate that beat the base harness is merged into the harness for this step. The plan pane shows the candidates, scores and what was kept.

**Harnessing-level recursion**, after every workflow:

- **Lessons**: the run's evidence (review failures, refinements that helped) becomes short lessons. Later steps retrieve the lessons that match their task.
- **Proposed versions**: a refinement that raised the probe score by at least `AH_ADOPT_MIN_GAIN` becomes a proposed harness version. Nothing changes until you adopt it.

**Harness Studio** (`/harness`) is where you review proposed versions, edit any agent's eight components (each save is a new version), reset to the base YAML file, and retire lessons.

**Cost:** with `AH_REFINE_K=1`, each step makes about three times as many model calls: one probe with the base harness, one with the candidate, plus the proposal and judge calls. Set `AH_REFINE_K=0` to turn refinement off. Lessons and Harness Studio keep working.

## Safety

- The researcher fetches only public `http(s)` hosts, checking every redirect, unless `AH_ALLOW_PRIVATE_URLS=1`.
- The calculator parses arithmetic itself and never calls `eval` on model output.
- The app has no sign-in. Run it on your own machine or behind your own authentication; don't expose port 8000 or 3000 to the internet.

## Repository

```
apps/web/                 Next.js 16 + Tailwind 4: chat, plan and artifact panes, Harness Studio
services/agents/          FastAPI backend
  app/agents/             orchestrator, planner, ReAct runner, tools, demo mode
  app/harness/            harness spec, versions and lessons store, Harness² refine/reflect
  harnesses/*.yaml        base harness for each agent
  tests/                  end-to-end tests (demo mode)
scripts/                  setup.sh, dev.sh
```

Data (SQLite) lives in `data/`, which is git-ignored.

Run the tests: `cd services/agents && uv run pytest -q`

## Credits

The chat, step-rail and artifact-pane patterns, and the AG-UI style event stream, come from the author's earlier PLG prototype. Harness² is by Google Research (Apache-2.0); this project reimplements its design and contains none of its code.
