export type StepStatus = "queued" | "running" | "done" | "failed" | "skipped";

export type TraceEntry = { t: number; kind: "thought" | "action" | "observation" | "final" | "info"; text: string; tool?: string | null };

export type Candidate = {
  label: string; rationale: string; changes: string[]; overlay: Record<string, unknown>;
  score: number | null; rationale_score?: string;
};

export type Refinement = {
  k: number; phase: "proposing" | "probing" | "composed"; candidates: Candidate[]; baseline: number | null;
  baseline_rationale?: string; chosen: string[]; gain: number; simulated: boolean;
};

export type Step = {
  id: string; title: string; agent: string; instructions: string; depends_on: string[]; status: StepStatus;
  started_at: number | null; finished_at: number | null; duration: number | null; summary: string; artifacts: string[];
  trace: TraceEntry[]; refinement: Refinement | null; lessons: string[]; harness_version: number | null; error: string;
};

export type Lesson = { id: string; agent: string; text: string; tags: string[]; evidence: string; workflow_id: string; uses: number; created_at: string };

export type Reflection = { lessons: Lesson[]; proposals: { id: string; agent: string; note: string; gain: number }[]; error?: string };

export type Plan = {
  id: string; request: string; goal: string; status: "running" | "done" | "done_with_errors" | "failed" | "interrupted";
  started_at: number; finished_at: number | null; mode: "llm" | "demo"; refine_k: number; steps: Step[];
  reflection: Reflection | null; review_verdict?: string | null;
};

export type Action = { id: string; label: string; href?: string };

export type ChatMessage = { id: string; role: "user" | "assistant"; text: string; actions?: Action[]; artifacts?: string[]; streaming?: boolean; error?: boolean };

export type ArtifactMeta = { id: string; key: string; kind: "document" | "table" | "chart" | "code" | "review"; title: string; version: number; agent: string; step_id: string };

export type Llm = { mode: "llm" | "demo"; label: string; strong: string; fast: string };

export type Harness = {
  agent: string; title: string; role: string; system_prompt: string; guardrails: string[]; memory: string[];
  tool_guidance: Record<string, string>; subagents: string[]; skills: { name: string; when: string; steps: string[] }[];
  scripts: string[]; plugins: string[]; max_iters: number; strong_model: boolean; version: number;
};

export type HarnessVersion = { id: string; version: number; status: "active" | "proposed" | "rejected" | "superseded"; source: string; note: string; gain: number; workflow_id: string; created_at: string; spec: Harness };
