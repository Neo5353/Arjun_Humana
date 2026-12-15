"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Check, ChevronRight, CircleDashed, CircleSlash, Loader2, X } from "lucide-react";
import { useWS } from "@/lib/workspace";
import { agentColor, agentLabel, cx, secs } from "@/lib/agents";
import type { Plan, Refinement, Step, TraceEntry } from "@/lib/types";

const STATUS_TEXT: Record<Plan["status"], string> = {
  running: "Running", done: "Finished", done_with_errors: "Finished with errors", failed: "Failed", interrupted: "Interrupted by a restart",
};

function StatusIcon({ s }: { s: Step["status"] }) {
  if (s === "done") return <Check size={14} className="text-ok" strokeWidth={2.6} aria-label="Done" />;
  if (s === "running") return <Loader2 size={14} className="animate-spin text-ink motion-reduce:animate-none" aria-label="Running" />;
  if (s === "failed") return <X size={14} className="text-bad" strokeWidth={2.6} aria-label="Failed" />;
  if (s === "skipped") return <CircleSlash size={13} className="text-faint" aria-label="Skipped" />;
  return <CircleDashed size={13} className="text-faint" aria-label="Queued" />;
}

function useNow(active: boolean) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => setNow(Date.now() / 1000), 500);
    return () => clearInterval(t);
  }, [active]);
  return now;
}

function RefinementView({ r, agent }: { r: Refinement; agent: string }) {
  const max = 10;
  const rows = [{ label: "Base harness", score: r.baseline, chosen: false, changes: [] as string[] },
    ...r.candidates.map((c) => ({ label: c.label, score: c.score, chosen: r.chosen.includes(c.label), changes: c.changes }))];
  return (
    <div className="rounded-md border border-line bg-bg/60 p-2.5">
      <p className="mb-2 text-[12px] text-muted">
        {r.phase === "proposing" && "Proposing harness refinements for this step…"}
        {r.phase === "probing" && `Probing ${r.candidates.length} refinement${r.candidates.length === 1 ? "" : "s"} against the base harness…`}
        {r.phase === "composed" && (r.chosen.length
          ? `Composed ${r.chosen.length} refinement${r.chosen.length === 1 ? "" : "s"} into the harness (+${r.gain.toFixed(1)} on the probe).`
          : "No refinement beat the base harness; running with it unchanged.")}
        {r.simulated && " Scores are simulated in demo mode."}
      </p>
      <ul className="grid gap-1.5">
        {rows.map((row) => (
          <li key={row.label}>
            <div className="flex items-center gap-2 text-[12px]">
              <span className={cx("w-32 shrink-0 truncate", row.chosen ? "font-semibold text-ink" : "text-muted")} title={row.label}>{row.label}</span>
              <span className="relative h-1.5 flex-1 rounded-full bg-sunken">
                {row.score != null && <span className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${(row.score / max) * 100}%`, background: row.chosen ? agentColor(agent) : "var(--line-strong)" }} />}
              </span>
              <span className="w-7 text-right tabular-nums text-muted">{row.score != null ? row.score.toFixed(1) : "…"}</span>
            </div>
            {row.chosen && row.changes.length > 0 && (
              <ul className="ml-[8.5rem] mt-1 grid gap-0.5 text-[11.5px] text-muted">{row.changes.map((c) => <li key={c}>+ {c}</li>)}</ul>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

const KIND_LABEL: Record<TraceEntry["kind"], string> = { thought: "Thought", action: "Tool", observation: "Result", final: "Summary", info: "Note" };

function Trace({ trace }: { trace: TraceEntry[] }) {
  if (!trace.length) return <p className="text-[12px] text-faint">No activity yet.</p>;
  return (
    <ol className="grid gap-1.5">
      {trace.map((t, i) => (
        <li key={`${t.t}-${i}`} className="grid grid-cols-[3.6rem_1fr] gap-2 text-[12px]">
          <span className={cx("text-right", t.kind === "thought" ? "text-ink" : "text-faint")}>{KIND_LABEL[t.kind]}</span>
          <span className={cx("min-w-0 whitespace-pre-wrap break-words",
            t.kind === "action" || t.kind === "observation" ? "font-mono text-[11.5px] text-muted" : t.kind === "thought" ? "italic text-ink" : "text-ink")}>
            {t.text.length > 600 ? t.text.slice(0, 600) + "…" : t.text}
          </span>
        </li>
      ))}
    </ol>
  );
}

function StepRow({ step, index, now }: { step: Step; index: number; now: number }) {
  const ws = useWS();
  const open = ws.focusStep === step.id;
  const color = agentColor(step.agent);
  const elapsed = step.status === "running" && step.started_at ? now - step.started_at : step.duration;
  return (
    <li className="relative">
      <span aria-hidden className={cx("absolute bottom-0 left-0 top-0 w-[3px] rounded-full", step.status === "running" && "lane-running")}
        style={{ background: step.status === "queued" || step.status === "skipped" ? "var(--line)" : color }} />
      <button onClick={() => ws.setFocusStep(open ? null : step.id)} aria-expanded={open}
        className="flex w-full items-start gap-2.5 py-2.5 pl-4 pr-2 text-left hover:bg-sunken/60">
        <span className="mt-0.5"><StatusIcon s={step.status} /></span>
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline gap-2">
            <span className="text-faint tabular-nums">{index + 1}</span>
            <span className={cx("truncate font-medium", step.status === "skipped" && "text-faint line-through")}>{step.title}</span>
          </span>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[12px] text-muted">
            <span style={{ color }} className="font-medium">{agentLabel(step.agent)}</span>
            {step.harness_version != null && step.harness_version > 0 && <span>harness v{step.harness_version}</span>}
            {step.lessons.length > 0 && <span>{step.lessons.length} lesson{step.lessons.length > 1 ? "s" : ""}</span>}
            {step.depends_on.length > 0 && <span>after {step.depends_on.map((d) => d.replace("s", "#")).join(", ")}</span>}
          </span>
        </span>
        <span className="shrink-0 pt-0.5 text-[12px] tabular-nums text-faint">{secs(elapsed)}</span>
        <ChevronRight size={14} className={cx("mt-0.5 shrink-0 text-faint transition-transform", open && "rotate-90")} />
      </button>
      {open && (
        <div className="grid gap-3 pb-3 pl-10 pr-3">
          <p className="text-[12.5px] text-muted">{step.instructions}</p>
          {step.error && <p className="text-[12.5px] text-bad">{step.error}</p>}
          {step.refinement && <RefinementView r={step.refinement} agent={step.agent} />}
          {step.lessons.length > 0 && (
            <div>
              <p className="mb-1 text-[12px] font-medium">Lessons applied</p>
              <ul className="grid gap-1 text-[12px] text-muted">{step.lessons.map((l) => <li key={l}>{l}</li>)}</ul>
            </div>
          )}
          <div>
            <p className="mb-1.5 text-[12px] font-medium">Activity</p>
            <Trace trace={step.trace} />
          </div>
          {step.artifacts.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {step.artifacts.filter((k) => ws.artifacts[k]).map((k) => (
                <button key={k} onClick={() => ws.open(k)} className="rounded-md border border-line px-2 py-0.5 text-[12px] hover:border-line-strong">{ws.artifacts[k].title}</button>
              ))}
            </div>
          )}
        </div>
      )}
    </li>
  );
}

export function PlanPane() {
  const ws = useWS();
  const plan = ws.plan;
  const now = useNow(plan?.status === "running");
  // Follow the running step unless the user has picked one.
  const running = plan?.steps.find((s) => s.status === "running")?.id;
  useEffect(() => { if (running && ws.busy) ws.setFocusStep(running); }, [running]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!plan)
    return (
      <div className="p-5 text-[13px] text-muted">
        <p className="font-medium text-ink">No plan yet</p>
        <p className="mt-1">When you send a request, the orchestrator&apos;s plan appears here: each step, the agent doing it, how its harness was refined, and every tool call it makes.</p>
      </div>
    );
  const done = plan.steps.filter((s) => s.status === "done").length;
  const elapsed = (plan.finished_at ?? now) - plan.started_at;
  const refl = plan.reflection;
  return (
    <div className="thin-scroll h-full overflow-y-auto">
      <div className="border-b border-line px-4 py-3">
        <h2 className="text-[15px] font-semibold leading-snug">{plan.goal}</h2>
        <p className="mt-1 text-[12px] text-muted">
          {STATUS_TEXT[plan.status]}, {done} of {plan.steps.length} steps, {secs(elapsed)}
          {plan.refine_k > 0 ? `, Harness² refinement K=${plan.refine_k}` : ""}
        </p>
        <div className="mt-2 flex h-1 gap-0.5" aria-hidden>
          {plan.steps.map((s) => (
            <span key={s.id} className="flex-1 rounded-full" style={{ background: s.status === "done" ? agentColor(s.agent) : s.status === "failed" ? "var(--bad)" : "var(--line)" }} />
          ))}
        </div>
      </div>
      <ol className="grid gap-px py-1 pl-3">
        {plan.steps.map((s, i) => <StepRow key={s.id} step={s} index={i} now={now} />)}
      </ol>
      {refl && (
        <section className="mx-3 mb-4 mt-2 rounded-md border border-line bg-surface p-3">
          <h3 className="text-[13px] font-semibold">What the team learned</h3>
          {refl.lessons.length === 0 && refl.proposals.length === 0 && <p className="mt-1 text-[12.5px] text-muted">Nothing new to keep from this run.</p>}
          {refl.lessons.length > 0 && (
            <ul className="mt-2 grid gap-1.5 text-[12.5px]">
              {refl.lessons.map((l) => (
                <li key={l.id} className="flex gap-2"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: agentColor(l.agent) }} /><span>{l.text}</span></li>
              ))}
            </ul>
          )}
          {refl.proposals.length > 0 && (
            <p className="mt-3 text-[12.5px] text-muted">
              {refl.proposals.length} harness improvement{refl.proposals.length > 1 ? "s are" : " is"} waiting for review.{" "}
              <Link href="/harness" className="font-medium text-ink underline underline-offset-2">Review in Harness Studio</Link>
            </p>
          )}
        </section>
      )}
    </div>
  );
}
