"use client";
import { useEffect, useState } from "react";
import { BarChart3, ClipboardCheck, Code2, FileText, Plus, Table2, X } from "lucide-react";
import { useWS } from "@/lib/workspace";
import { agentColor, agentLabel, cx } from "@/lib/agents";
import type { ArtifactMeta } from "@/lib/types";
import { ChartView, CodeView, DocumentView, ReviewView, TableView } from "./artifacts/Views";

const ICON = { document: FileText, table: Table2, chart: BarChart3, code: Code2, review: ClipboardCheck } as const;

function Body({ meta }: { meta: ArtifactMeta }) {
  const ws = useWS();
  const [data, setData] = useState<any>(ws.cache[meta.key]?.data);
  const [err, setErr] = useState("");
  useEffect(() => {
    let live = true;
    ws.loadArtifact(meta.key).then((d) => live && setData(d)).catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, [meta.key, meta.version]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const c = ws.cache[meta.key]; if (c) setData(c.data); }, [ws.cache, meta.key]);

  if (err) return <p className="text-bad">{err}</p>;
  if (data === undefined) return <p className="text-muted">Loading…</p>;
  switch (meta.kind) {
    case "document": return <DocumentView data={data} />;
    case "table": return <TableView data={data} />;
    case "chart": return <ChartView data={data} />;
    case "code": return <CodeView title={meta.title} data={data} />;
    case "review": return <ReviewView data={data} />;
    default: return <pre className="text-[12px]">{JSON.stringify(data, null, 2)}</pre>;
  }
}

export function ArtifactPane() {
  const ws = useWS();
  const [menu, setMenu] = useState(false);
  const active = ws.active ? ws.artifacts[ws.active] : null;
  const all = Object.values(ws.artifacts);
  const step = active && ws.plan?.steps.find((s) => s.id === active.step_id);
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-10 shrink-0 items-end border-b border-line bg-surface pl-1">
        <div className="thin-scroll flex min-w-0 flex-1 items-end gap-0.5 overflow-x-auto" role="tablist" aria-label="Open artifacts">
          {ws.tabs.filter((k) => ws.artifacts[k]).map((k) => {
            const a = ws.artifacts[k];
            const I = ICON[a.kind] || FileText;
            const on = ws.active === k;
            return (
              <div key={k} role="tab" aria-selected={on}
                className={cx("group relative flex h-9 max-w-[220px] shrink-0 items-center gap-1.5 rounded-t-md pl-2.5 pr-1 text-[12.5px]", on ? "bg-bg font-medium text-ink" : "text-muted hover:bg-sunken")}>
                {on && <span aria-hidden className="absolute inset-x-1 top-0 h-[2px] rounded-full" style={{ background: agentColor(a.agent) }} />}
                <button onClick={() => ws.open(k)} className="flex min-w-0 items-center gap-1.5">
                  <I size={13} style={{ color: agentColor(a.agent) }} />
                  <span className="truncate">{a.title}</span>
                </button>
                <button onClick={() => ws.close(k)} aria-label={`Close ${a.title}`} className="rounded p-0.5 text-faint opacity-0 hover:bg-sunken hover:text-ink focus:opacity-100 group-hover:opacity-100"><X size={12} /></button>
              </div>
            );
          })}
        </div>
        {all.length > 0 && (
          <div className="relative mb-1 mr-1">
            <button onClick={() => setMenu(!menu)} aria-expanded={menu} aria-label="Open another artifact" className="rounded-md p-1.5 text-muted hover:bg-sunken hover:text-ink"><Plus size={15} /></button>
            {menu && (
              <div className="absolute right-0 top-9 z-30 max-h-80 w-72 overflow-y-auto rounded-md border border-line bg-surface p-1 shadow-lg">
                {all.map((a) => {
                  const I = ICON[a.kind] || FileText;
                  return (
                    <button key={a.key} onClick={() => { ws.open(a.key); setMenu(false); }} className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-[13px] hover:bg-sunken">
                      <I size={14} style={{ color: agentColor(a.agent) }} /><span className="truncate">{a.title}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>
      <div className="thin-scroll min-h-0 flex-1 overflow-y-auto">
        {active ? (
          <article className="mx-auto max-w-[860px] px-5 py-5 sm:px-8">
            <p className="mb-4 flex flex-wrap items-center gap-x-2 text-[12px] text-muted">
              <span className="font-medium" style={{ color: agentColor(active.agent) }}>{agentLabel(active.agent)}</span>
              {step && <button onClick={() => ws.setFocusStep(step.id)} className="hover:text-ink hover:underline">for “{step.title}”</button>}
              {active.version > 1 && <span>version {active.version}</span>}
            </p>
            <Body key={active.key} meta={active} />
          </article>
        ) : (
          <div className="p-6 text-[13px] text-muted">
            <p className="font-medium text-ink">No artifacts yet</p>
            <p className="mt-1">Documents, tables, charts, code and reviews open here as the agents make them.</p>
          </div>
        )}
      </div>
    </div>
  );
}
