"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowUp } from "lucide-react";
import { useWS } from "@/lib/workspace";
import { agentColor, cx } from "@/lib/agents";
import type { ChatMessage } from "@/lib/types";
import { Markdown } from "./Markdown";

const FOLLOW_UPS = ["What did the reviewer flag?", "Make the summary shorter", "Add a risks section with owners"];

function Bubble({ m }: { m: ChatMessage }) {
  const ws = useWS();
  if (m.role === "user")
    return <div className="ml-8 self-end rounded-lg rounded-br-sm bg-primary px-3 py-2 text-[13.5px] text-primary-ink">{m.text}</div>;
  return (
    <div className="flex gap-2.5">
      <span aria-hidden className="mt-1 h-4 w-1 shrink-0 rounded-full" style={{ background: agentColor("orchestrator") }} />
      <div className="min-w-0 flex-1">
        <Markdown text={m.text || " "} className={cx("chat-md text-[13.5px] leading-relaxed", m.error && "text-bad")} />
        {m.streaming && <span className="ml-0.5 inline-block h-3 w-1.5 animate-pulse rounded-sm bg-faint align-middle" />}
        {!!m.artifacts?.length && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {m.artifacts.filter((k) => ws.artifacts[k]).map((k) => (
              <button key={k} onClick={() => ws.open(k)} className="flex items-center gap-1.5 rounded-md border border-line bg-surface px-2 py-1 text-[12px] text-muted hover:border-line-strong hover:text-ink">
                <span className="h-2 w-2 rounded-full" style={{ background: agentColor(ws.artifacts[k].agent) }} />
                {ws.artifacts[k].title}
              </button>
            ))}
          </div>
        )}
        {!!m.actions?.length && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {m.actions.map((a) => a.href && (
              <Link key={a.id} href={a.href} className="rounded-md border border-line-strong px-2.5 py-1 text-[12.5px] font-medium hover:bg-sunken">{a.label}</Link>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export function Chat() {
  const ws = useWS();
  const [text, setText] = useState("");
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" }); }, [ws.messages]);

  function submit() {
    const t = text.trim();
    if (!t || ws.busy) return;
    ws.send(t);
    setText("");
  }
  const done = ws.plan && ws.plan.status !== "running" && !ws.busy;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div ref={scroller} className="thin-scroll flex flex-1 flex-col gap-4 overflow-y-auto px-4 py-4">
        {ws.loaded && ws.messages.length === 0 && (
          <p className="text-[13px] text-muted">Describe a piece of work. The orchestrator plans it, hands each step to a specialist, and the results appear in the artifact pane.</p>
        )}
        {ws.messages.map((m) => <Bubble key={m.id} m={m} />)}
        {ws.busy && !ws.messages.some((m) => m.streaming) && <p className="text-[12.5px] text-faint">The agents are working. Follow along in the plan pane.</p>}
      </div>
      <div className="border-t border-line p-3">
        {done && !text && (
          <div className="thin-scroll mb-2 flex gap-1.5 overflow-x-auto">
            {FOLLOW_UPS.map((q) => (
              <button key={q} onClick={() => ws.send(q)} className="shrink-0 rounded-md bg-sunken px-2 py-1 text-[12px] text-muted hover:text-ink">{q}</button>
            ))}
          </div>
        )}
        <div className="flex items-end gap-2 rounded-lg border border-line-strong bg-surface px-3 py-2 focus-within:border-[var(--focus)]">
          <textarea
            rows={2}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } }}
            placeholder={ws.busy ? "The agents are working…" : "Ask for new work, a change, or a question about the results"}
            aria-label="Message the orchestrator"
            className="max-h-40 flex-1 resize-none bg-transparent text-[13.5px] leading-5 outline-none placeholder:text-faint focus-visible:outline-none"
          />
          <button onClick={submit} disabled={!text.trim() || ws.busy} aria-label="Send" className="grid h-8 w-8 place-items-center rounded-md bg-primary text-primary-ink disabled:bg-sunken disabled:text-faint">
            <ArrowUp size={16} strokeWidth={2.4} />
          </button>
        </div>
      </div>
    </div>
  );
}
