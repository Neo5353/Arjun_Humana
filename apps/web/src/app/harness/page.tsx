"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Check, RotateCcw, Trash2, X } from "lucide-react";
import { api } from "@/lib/api";
import { TopBar } from "@/components/TopBar";
import { agentColor, agentLabel, cx } from "@/lib/agents";
import type { Harness, HarnessVersion, Lesson, Llm } from "@/lib/types";

type AgentRow = { agent: string; harness: Harness; base: Harness; versions: HarnessVersion[]; proposed: number };
type Overview = { agents: AgentRow[]; lessons: Lesson[]; refine_k: number; adopt_min_gain: number; llm: Llm };

const COMPONENT_HELP: Record<string, string> = {
  system_prompt: "Who the agent is and how it works.",
  guardrails: "Rules it must never break. One per line.",
  memory: "Standing facts it always knows. One per line.",
  tool_guidance: "When and how to use each tool. One per line, as tool: guidance.",
  subagents: "Agents it can hand work to. One per line.",
  skills: "Procedures for recurring work. One per line, as name | when to use | step; step; step.",
  scripts: "Deterministic helpers it can run (word_count, table_stats). One per line.",
  plugins: "Tool packs it can use (artifacts, research, compute, memory, review). One per line.",
};

const lines = (s: string) => s.split("\n").map((l) => l.trim()).filter(Boolean);

function toForm(h: Harness) {
  return {
    system_prompt: h.system_prompt,
    guardrails: h.guardrails.join("\n"),
    memory: h.memory.join("\n"),
    tool_guidance: Object.entries(h.tool_guidance).map(([k, v]) => `${k}: ${v}`).join("\n"),
    subagents: h.subagents.join("\n"),
    skills: h.skills.map((s) => `${s.name} | ${s.when} | ${s.steps.join("; ")}`).join("\n"),
    scripts: h.scripts.join("\n"),
    plugins: h.plugins.join("\n"),
    max_iters: String(h.max_iters),
  };
}

function fromForm(h: Harness, f: ReturnType<typeof toForm>): Harness {
  return {
    ...h,
    system_prompt: f.system_prompt,
    guardrails: lines(f.guardrails),
    memory: lines(f.memory),
    tool_guidance: Object.fromEntries(lines(f.tool_guidance).map((l) => { const i = l.indexOf(":"); return i > 0 ? [l.slice(0, i).trim(), l.slice(i + 1).trim()] : [l, ""]; })),
    subagents: lines(f.subagents),
    skills: lines(f.skills).map((l) => { const [name, when = "", steps = ""] = l.split("|").map((x) => x.trim()); return { name, when, steps: steps.split(";").map((x) => x.trim()).filter(Boolean) }; }),
    scripts: lines(f.scripts),
    plugins: lines(f.plugins),
    max_iters: Math.max(1, Math.min(30, parseInt(f.max_iters) || h.max_iters)),
  };
}

/** What a version adds compared with the active harness. */
function changes(cur: Harness, next: Harness): string[] {
  const out: string[] = [];
  if (next.system_prompt !== cur.system_prompt) out.push(`System prompt: ${next.system_prompt.startsWith(cur.system_prompt.trim()) ? "adds “" + next.system_prompt.slice(cur.system_prompt.trim().length).trim() + "”" : "rewritten"}`);
  for (const k of ["guardrails", "memory", "subagents", "scripts", "plugins"] as const) {
    for (const x of next[k]) if (!cur[k].includes(x)) out.push(`${k.replace("_", " ")}: + ${x}`);
    for (const x of cur[k]) if (!next[k].includes(x)) out.push(`${k.replace("_", " ")}: − ${x}`);
  }
  for (const [t, g] of Object.entries(next.tool_guidance)) if (cur.tool_guidance[t] !== g) out.push(`tool guidance (${t}): ${g}`);
  const names = new Set(cur.skills.map((s) => s.name));
  for (const s of next.skills) if (!names.has(s.name)) out.push(`skill: + ${s.name} (${s.when})`);
  return out;
}

export default function HarnessStudio() {
  const [data, setData] = useState<Overview | null>(null);
  const [sel, setSel] = useState("orchestrator");
  const [form, setForm] = useState<ReturnType<typeof toForm> | null>(null);
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const d = await api<Overview>("/harness");
      setData(d);
      return d;
    } catch (e: any) {
      setMsg({ text: "Can't reach the backend. Start it with ./scripts/dev.sh, then reload.", bad: true });
      return null;
    }
  }, []);
  useEffect(() => {
    load().then((d) => {
      const first = d?.agents.find((a) => a.proposed > 0);
      if (first) setSel(first.agent);
    });
  }, [load]);

  const row = data?.agents.find((a) => a.agent === sel);
  useEffect(() => { if (row) setForm(toForm(row.harness)); }, [row?.agent, row?.harness.version]); // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = useMemo(() => !!(row && form && JSON.stringify(fromForm(row.harness, form)) !== JSON.stringify(row.harness)), [row, form]);

  async function act(fn: () => Promise<unknown>, done: string) {
    setBusy(true); setMsg(null);
    try { await fn(); await load(); setMsg({ text: done }); } catch (e: any) { setMsg({ text: e.message, bad: true }); } finally { setBusy(false); }
  }

  const proposed = row?.versions.filter((v) => v.status === "proposed") ?? [];
  const history = row?.versions.filter((v) => v.status !== "proposed") ?? [];
  const lessons = data?.lessons ?? [];

  return (
    <div className="flex h-dvh flex-col">
      <TopBar title="Harness Studio" llm={data?.llm} />
      <div className="grid min-h-0 flex-1 md:grid-cols-[220px_1fr]">
        <nav aria-label="Agents" className="thin-scroll flex gap-1 overflow-x-auto border-b border-line bg-surface p-2 md:block md:overflow-y-auto md:border-b-0 md:border-r">
          {data?.agents.map((a) => (
            <button key={a.agent} onClick={() => { setSel(a.agent); setMsg(null); }} aria-current={sel === a.agent}
              className={cx("flex w-full shrink-0 items-center gap-2 rounded-md px-2.5 py-2 text-left text-[13.5px] md:mb-0.5", sel === a.agent ? "bg-sunken font-medium" : "text-muted hover:bg-sunken/60")}>
              <span className="h-3.5 w-[3px] rounded-full" style={{ background: agentColor(a.agent) }} />
              <span className="flex-1 whitespace-nowrap">{agentLabel(a.agent)}</span>
              <span className="text-[11.5px] text-faint">v{a.harness.version}</span>
              {a.proposed > 0 && <span className="rounded bg-[var(--warn)] px-1.5 text-[11px] font-semibold text-white" title="Proposed improvements">{a.proposed}</span>}
            </button>
          ))}
          <p className="mt-4 hidden px-2.5 text-[12px] leading-relaxed text-faint md:block">
            Each agent&apos;s harness is everything around the model: its instructions, rules, memory, skills and tools. Harness² refines it per task (K={data?.refine_k ?? "?"}) and proposes lasting changes that raised the probe score by at least {data?.adopt_min_gain ?? "?"}.
          </p>
        </nav>
        <main className="thin-scroll min-h-0 overflow-y-auto">
          {row && form && (
            <div className="mx-auto max-w-[880px] px-4 py-6 sm:px-8">
              <div className="flex flex-wrap items-baseline gap-x-3">
                <h1 className="text-[22px] font-semibold tracking-tight" style={{ color: agentColor(row.agent) }}>{agentLabel(row.agent)}</h1>
                <span className="text-[13px] text-muted">harness v{row.harness.version}{row.harness.version === 0 ? " (base file)" : ""}</span>
              </div>
              <p className="mt-1 text-[13.5px] text-muted">{row.harness.role}</p>
              {msg && <p className={cx("mt-3 text-[13px]", msg.bad ? "text-bad" : "text-ok")} role="status">{msg.text}</p>}

              {proposed.length > 0 && (
                <section className="mt-6">
                  <h2 className="text-[15px] font-semibold">Proposed improvements</h2>
                  <ul className="mt-2 grid gap-3">
                    {proposed.map((v) => (
                      <li key={v.id} className="rounded-md border border-line-strong bg-surface p-3">
                        <p className="text-[13px]">{v.note}</p>
                        <ul className="mt-2 grid gap-1 text-[12.5px] text-muted">{changes(row.harness, v.spec).map((c) => <li key={c}>{c}</li>)}</ul>
                        <div className="mt-3 flex gap-2">
                          <button disabled={busy} onClick={() => act(() => api(`/harness/versions/${v.id}/adopt`, { body: {} }), `Adopted v${v.version}. The ${agentLabel(row.agent)} uses it from the next step.`)}
                            className="flex items-center gap-1 rounded-md bg-primary px-2.5 py-1.5 text-[12.5px] font-medium text-primary-ink disabled:opacity-50"><Check size={13} /> Adopt v{v.version}</button>
                          <button disabled={busy} onClick={() => act(() => api(`/harness/versions/${v.id}/reject`, { body: {} }), `Rejected v${v.version}.`)}
                            className="flex items-center gap-1 rounded-md border border-line-strong px-2.5 py-1.5 text-[12.5px] disabled:opacity-50"><X size={13} /> Reject</button>
                        </div>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              <section className="mt-8">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="mr-auto text-[15px] font-semibold">Harness components</h2>
                  {row.harness.version > 0 && (
                    <button disabled={busy} onClick={() => act(() => api(`/harness/${row.agent}/reset`, { body: {} }), "Back to the base harness file.")}
                      className="flex items-center gap-1 rounded-md px-2 py-1 text-[12.5px] text-muted hover:bg-sunken disabled:opacity-50"><RotateCcw size={13} /> Reset to base</button>
                  )}
                  <button disabled={!dirty || busy} onClick={() => act(() => api(`/harness/${row.agent}`, { method: "PUT", body: { spec: fromForm(row.harness, form) } }), "Saved as a new harness version.")}
                    className="rounded-md bg-primary px-3 py-1.5 text-[12.5px] font-medium text-primary-ink disabled:bg-sunken disabled:text-faint">Save as new version</button>
                </div>
                <div className="mt-3 grid gap-4">
                  {(Object.keys(COMPONENT_HELP) as (keyof typeof COMPONENT_HELP)[]).map((k) => (
                    <label key={k} className="grid gap-1">
                      <span className="text-[13px] font-medium capitalize">{k.replace("_", " ")}</span>
                      <span className="text-[12px] text-muted">{COMPONENT_HELP[k]}</span>
                      <textarea value={(form as any)[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })}
                        rows={k === "system_prompt" ? 5 : Math.max(2, Math.min(8, (form as any)[k].split("\n").length + 1))}
                        className="rounded-md border border-line bg-surface px-2.5 py-2 font-mono text-[12.5px] leading-relaxed outline-none focus:border-[var(--focus)]" />
                    </label>
                  ))}
                  <label className="grid max-w-[200px] gap-1">
                    <span className="text-[13px] font-medium">Max tool turns</span>
                    <input type="number" min={1} max={30} value={form.max_iters} onChange={(e) => setForm({ ...form, max_iters: e.target.value })}
                      className="rounded-md border border-line bg-surface px-2.5 py-1.5 text-[13px] outline-none focus:border-[var(--focus)]" />
                  </label>
                </div>
              </section>

              {history.length > 0 && (
                <section className="mt-8">
                  <h2 className="text-[15px] font-semibold">Version history</h2>
                  <ul className="mt-2 divide-y divide-line rounded-md border border-line bg-surface text-[12.5px]">
                    {history.map((v) => (
                      <li key={v.id} className="flex gap-3 px-3 py-2">
                        <span className="w-8 shrink-0 font-medium">v{v.version}</span>
                        <span className="w-20 shrink-0 capitalize text-muted">{v.status}</span>
                        <span className="min-w-0 flex-1 text-muted">{v.note}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              <section className="mt-8 pb-10">
                <h2 className="text-[15px] font-semibold">Lessons</h2>
                <p className="mt-1 text-[12.5px] text-muted">Saved after each run and given to agents on related tasks. Retire any that are wrong or out of date.</p>
                {lessons.length === 0 ? <p className="mt-2 text-[13px] text-faint">No lessons yet. They appear after the first workflow finishes.</p> : (
                  <ul className="mt-2 divide-y divide-line rounded-md border border-line bg-surface">
                    {lessons.map((l) => (
                      <li key={l.id} className="group flex items-start gap-3 px-3 py-2.5">
                        <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full" style={{ background: agentColor(l.agent) }} />
                        <div className="min-w-0 flex-1">
                          <p className="text-[13px]">{l.text}</p>
                          <p className="text-[12px] text-faint">{l.agent === "all" ? "All agents" : agentLabel(l.agent)}, used {l.uses} time{l.uses === 1 ? "" : "s"}</p>
                        </div>
                        <button disabled={busy} onClick={() => act(() => api(`/lessons/${l.id}`, { method: "DELETE" }), "Lesson retired.")} aria-label="Retire lesson"
                          className="rounded p-1.5 text-faint opacity-0 hover:bg-sunken hover:text-bad focus:opacity-100 group-hover:opacity-100"><Trash2 size={14} /></button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
