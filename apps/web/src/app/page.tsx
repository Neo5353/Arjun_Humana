"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowUp, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { TopBar } from "@/components/TopBar";
import type { Llm } from "@/lib/types";
import { cx } from "@/lib/agents";

type Row = { id: string; title: string; status: string; goal: string; steps: number; updated_at: string };

const EXAMPLES = [
  "Estimate the annual savings of automating accounts-payable invoice processing for a 2,000-person company",
  "Design a REST API and a Python client for syncing customer records between our CRM and billing system",
  "Write a one-page brief for the leadership team on whether to adopt a four-day work week pilot",
  "Compare three approaches to rolling out SSO across 40 internal apps and recommend one",
];

const STATUS: Record<string, string> = { new: "Not started", running: "Running", done: "Finished", done_with_errors: "Finished with errors", failed: "Failed", interrupted: "Interrupted" };

export default function Home() {
  const router = useRouter();
  const [rows, setRows] = useState<Row[] | null>(null);
  const [llm, setLlm] = useState<Llm | null>(null);
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const [starting, setStarting] = useState(false);

  async function refresh() {
    try {
      const [w, h] = await Promise.all([api<Row[]>("/workflows"), api<any>("/health")]);
      setRows(w); setLlm(h.llm); setErr("");
    } catch (e: any) {
      setErr("Can't reach the backend. Start it with ./scripts/dev.sh, then reload this page.");
      setRows([]);
    }
  }
  useEffect(() => { refresh(); }, []);

  async function start(t: string) {
    if (!t.trim() || starting) return;
    setStarting(true);
    try {
      const r = await api<{ id: string }>("/workflows", { body: {} });
      router.push(`/w/${r.id}?q=${encodeURIComponent(t.trim())}`);
    } catch (e: any) {
      setErr(e.message); setStarting(false);
    }
  }
  async function remove(id: string) {
    try { await api(`/workflows/${id}`, { method: "DELETE" }); refresh(); } catch (e: any) { setErr(e.message); }
  }

  return (
    <div className="flex min-h-full flex-col">
      <TopBar llm={llm} />
      <main className="mx-auto w-full max-w-[760px] px-4 pb-16 pt-12 sm:pt-20">
        <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[34px]">What should the team work on?</h1>
        <p className="mt-2 max-w-[62ch] text-[15px] text-muted">
          The orchestrator plans the work and hands each step to a specialist: researcher, analyst, engineer, writer and reviewer.
          Before each step, Harness² tries small improvements to that agent&apos;s instructions and keeps the ones that score better. After each run, it saves what the team learned.
        </p>
        <div className="mt-6 rounded-lg border border-line-strong bg-surface p-3 focus-within:border-[var(--focus)]">
          <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} autoFocus
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); start(text); } }}
            placeholder="Describe the work: the deliverable, who it's for, and anything the team should know"
            aria-label="Describe the work" className="w-full resize-none bg-transparent text-[15px] leading-6 outline-none placeholder:text-faint focus-visible:outline-none" />
          <div className="flex items-center justify-between">
            <span className={cx("text-[12px]", llm?.mode === "demo" ? "text-warn" : "text-faint")}>
              {llm ? (llm.mode === "demo" ? "Demo mode: placeholder results. Set a model in .env for real work." : `Model: ${llm.label}`) : ""}
            </span>
            <button onClick={() => start(text)} disabled={!text.trim() || starting} className="flex items-center gap-1.5 rounded-md bg-primary px-3 py-1.5 text-[13px] font-medium text-primary-ink disabled:bg-sunken disabled:text-faint">
              Start workflow <ArrowUp size={14} />
            </button>
          </div>
        </div>
        {err && <p className="mt-3 text-[13px] text-bad">{err}</p>}
        <div className="mt-4 grid gap-1.5">
          {EXAMPLES.map((e) => (
            <button key={e} onClick={() => setText(e)} className="rounded-md px-3 py-2 text-left text-[13.5px] text-muted hover:bg-surface hover:text-ink">{e}</button>
          ))}
        </div>
        {rows && rows.length > 0 && (
          <section className="mt-12">
            <h2 className="mb-2 text-[13px] font-semibold text-muted">Recent workflows</h2>
            <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
              {rows.map((r) => (
                <li key={r.id} className="group flex items-center gap-3 px-3 py-2.5">
                  <Link href={`/w/${r.id}`} className="min-w-0 flex-1">
                    <p className="truncate font-medium">{r.goal || r.title}</p>
                    <p className="text-[12px] text-muted">{STATUS[r.status] || r.status}{r.steps ? `, ${r.steps} steps` : ""}, {new Date(r.updated_at + (r.updated_at.endsWith("Z") ? "" : "Z")).toLocaleString()}</p>
                  </Link>
                  <button onClick={() => remove(r.id)} aria-label={`Delete ${r.goal || r.title}`} className="rounded p-1.5 text-faint opacity-0 hover:bg-sunken hover:text-bad focus:opacity-100 group-hover:opacity-100"><Trash2 size={14} /></button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </main>
    </div>
  );
}
