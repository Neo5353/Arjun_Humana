"use client";
import { use, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { WorkspaceProvider, useWS } from "@/lib/workspace";
import { TopBar } from "@/components/TopBar";
import { Chat } from "@/components/Chat";
import { PlanPane } from "@/components/PlanPane";
import { ArtifactPane } from "@/components/ArtifactPane";
import { cx } from "@/lib/agents";

type Pane = "chat" | "plan" | "artifacts";

function Workspace() {
  const ws = useWS();
  const [pane, setPane] = useState<Pane>("chat");
  if (ws.loaded && ws.notFound)
    return (
      <div className="flex h-full flex-col"><TopBar />
        <div className="p-8"><p className="font-medium">This workflow doesn&apos;t exist</p><Link href="/" className="mt-2 inline-block text-[13px] underline">Start a new one</Link></div>
      </div>
    );
  const counts: Record<Pane, string> = {
    chat: "", plan: ws.plan ? `${ws.plan.steps.filter((s) => s.status === "done").length}/${ws.plan.steps.length}` : "",
    artifacts: Object.keys(ws.artifacts).length ? String(Object.keys(ws.artifacts).length) : "",
  };
  return (
    <div className="flex h-full flex-col">
      <TopBar title={ws.plan?.goal || ws.title} llm={ws.llm} />
      <nav className="flex border-b border-line bg-surface lg:hidden" aria-label="Panes">
        {(["chat", "plan", "artifacts"] as Pane[]).map((p) => (
          <button key={p} onClick={() => setPane(p)} aria-current={pane === p}
            className={cx("flex-1 py-2 text-[13px] capitalize", pane === p ? "border-b-2 border-primary font-medium" : "text-muted")}>
            {p} {counts[p] && <span className="text-faint">{counts[p]}</span>}
          </button>
        ))}
      </nav>
      <div className="grid min-h-0 flex-1 lg:grid-cols-[minmax(300px,360px)_minmax(340px,400px)_1fr]">
        <section aria-label="Chat" className={cx("min-h-0 border-line bg-surface lg:block lg:border-r", pane === "chat" ? "block" : "hidden")}><Chat /></section>
        <section aria-label="Plan" className={cx("min-h-0 border-line bg-surface lg:block lg:border-r", pane === "plan" ? "block" : "hidden")}><PlanPane /></section>
        <section aria-label="Artifacts" className={cx("min-h-0 bg-bg lg:block", pane === "artifacts" ? "block" : "hidden")}><ArtifactPane /></section>
      </div>
    </div>
  );
}

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const q = useSearchParams().get("q") || undefined;
  return (
    <div className="h-dvh">
      <WorkspaceProvider wid={id} initialText={q}><Workspace /></WorkspaceProvider>
    </div>
  );
}
