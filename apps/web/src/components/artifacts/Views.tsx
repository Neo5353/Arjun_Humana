"use client";
import { useEffect, useRef, useState } from "react";
import { Check, Copy, X } from "lucide-react";
import { Markdown } from "../Markdown";
import { cx } from "@/lib/agents";

export function DocumentView({ data }: { data: { markdown: string } }) {
  return <Markdown text={data.markdown || ""} className="prose-doc" />;
}

export function TableView({ data }: { data: { columns: string[]; rows: any[][]; unit?: string } }) {
  const num = (v: any) => typeof v === "number" || (typeof v === "string" && /^[-+]?[\d,.]+%?$/.test(v.trim()));
  return (
    <div>
      {data.unit && <p className="mb-2 text-[12px] text-muted">Unit: {data.unit}</p>}
      <div className="thin-scroll overflow-x-auto rounded-md border border-line">
        <table className="w-full border-collapse text-[13px]">
          <thead className="bg-sunken">
            <tr>{data.columns.map((c) => <th key={c} className="border-b border-line px-3 py-2 text-left font-semibold">{c}</th>)}</tr>
          </thead>
          <tbody>
            {data.rows.map((r, i) => (
              <tr key={i} className="border-b border-line last:border-0">
                {data.columns.map((_, j) => (
                  <td key={j} className={cx("px-3 py-1.5", num(r[j]) && "text-right tabular-nums")}>{String(r[j] ?? "")}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const SERIES_VARS = ["--a-writer", "--a-analyst", "--a-researcher", "--a-engineer", "--a-reviewer", "--a-orchestrator"];

export function ChartView({ data }: { data: { chart_type: "bar" | "line" | "pie"; x: string[]; series: { name: string; data: (number | null)[] }[]; unit?: string } }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let chart: any;
    let ro: ResizeObserver | undefined;
    let mq: MediaQueryList | undefined;
    let draw: (() => void) | undefined;
    let alive = true;
    import("echarts").then((echarts) => {
      if (!alive || !el.current) return;
      chart = echarts.init(el.current, undefined, { renderer: "svg" });
      draw = () => {
        const css = getComputedStyle(document.documentElement);
        const v = (n: string) => css.getPropertyValue(n).trim();
        const colors = SERIES_VARS.map(v);
        const text = { color: v("--muted"), fontFamily: "inherit" };
        const pie = data.chart_type === "pie";
        chart.setOption({
          color: colors, textStyle: text, animation: false,
          tooltip: { trigger: pie ? "item" : "axis", backgroundColor: v("--surface"), borderColor: v("--line"), textStyle: { color: v("--ink") } },
          legend: data.series.length > 1 || pie ? { bottom: 0, textStyle: text } : undefined,
          grid: pie ? undefined : { left: 8, right: 16, top: 16, bottom: data.series.length > 1 ? 36 : 8, containLabel: true },
          xAxis: pie ? undefined : { type: "category", data: data.x, axisLine: { lineStyle: { color: v("--line-strong") } }, axisLabel: text },
          yAxis: pie ? undefined : { type: "value", name: data.unit || "", nameTextStyle: text, splitLine: { lineStyle: { color: v("--line") } }, axisLabel: text },
          series: pie
            ? [{ type: "pie", radius: ["40%", "70%"], data: data.x.map((name, i) => ({ name, value: data.series[0]?.data[i] ?? 0 })), label: { color: v("--ink") } }]
            : data.series.map((s) => ({ type: data.chart_type, name: s.name, data: s.data, barMaxWidth: 48, smooth: false, symbolSize: 6 })),
        }, true);
      };
      draw();
      ro = new ResizeObserver(() => chart?.resize());
      ro.observe(el.current);
      mq = window.matchMedia("(prefers-color-scheme: dark)");
      mq.addEventListener("change", draw);
    });
    return () => { alive = false; ro?.disconnect(); if (draw) mq?.removeEventListener("change", draw); chart?.dispose(); };
  }, [data]);
  return (
    <div>
      <div ref={el} className="h-[340px] w-full" role="img" aria-label={`${data.chart_type} chart`} />
      <details className="mt-3 text-[12.5px] text-muted">
        <summary className="cursor-pointer">Show the data</summary>
        <div className="mt-2"><TableView data={{ columns: ["", ...data.series.map((s) => s.name)], rows: data.x.map((x, i) => [x, ...data.series.map((s) => s.data[i] ?? "")]), unit: data.unit }} /></div>
      </details>
    </div>
  );
}

export function CodeView({ title, data }: { title: string; data: { language: string; code: string; how_to_run?: string } }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try { await navigator.clipboard.writeText(data.code); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* clipboard blocked */ }
  }
  return (
    <div className="grid gap-3">
      {data.how_to_run && <p className="text-[12.5px] text-muted">Run it: <code className="rounded bg-sunken px-1.5 py-0.5 font-mono text-[12px] text-ink">{data.how_to_run}</code></p>}
      <div className="overflow-hidden rounded-md border border-line">
        <div className="flex items-center justify-between border-b border-line bg-sunken px-3 py-1.5 text-[12px] text-muted">
          <span className="font-mono">{title} · {data.language}</span>
          <button onClick={copy} className="flex items-center gap-1 rounded px-1.5 py-0.5 hover:bg-surface hover:text-ink">
            {copied ? <Check size={12} /> : <Copy size={12} />} {copied ? "Copied" : "Copy"}
          </button>
        </div>
        <pre className="thin-scroll overflow-x-auto bg-surface p-3 font-mono text-[12.5px] leading-relaxed"><code>{data.code}</code></pre>
      </div>
    </div>
  );
}

const VERDICT: Record<string, { text: string; cls: string }> = {
  pass: { text: "Passed review", cls: "text-ok" },
  pass_with_notes: { text: "Passed with notes", cls: "text-warn" },
  fail: { text: "Did not pass review", cls: "text-bad" },
};

export function ReviewView({ data }: { data: { checks: { item: string; ok: boolean; note: string }[]; verdict: string } }) {
  const v = VERDICT[data.verdict] || VERDICT.pass_with_notes;
  const ok = data.checks.filter((c) => c.ok).length;
  return (
    <div>
      <p className={cx("text-[17px] font-semibold", v.cls)}>{v.text}</p>
      <p className="mt-0.5 text-[12.5px] text-muted">{ok} of {data.checks.length} checks pass</p>
      <ul className="mt-4 divide-y divide-line rounded-md border border-line bg-surface">
        {data.checks.map((c, i) => (
          <li key={i} className="flex gap-2.5 px-3 py-2.5">
            {c.ok ? <Check size={15} className="mt-0.5 shrink-0 text-ok" strokeWidth={2.6} aria-label="Pass" /> : <X size={15} className="mt-0.5 shrink-0 text-bad" strokeWidth={2.6} aria-label="Fail" />}
            <div className="min-w-0">
              <p className="text-[13px] font-medium">{c.item}</p>
              {c.note && <p className="text-[12.5px] text-muted">{c.note}</p>}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
