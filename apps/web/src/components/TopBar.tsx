"use client";
import Link from "next/link";
import { Plus, SlidersHorizontal } from "lucide-react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { Llm } from "@/lib/types";
import { cx } from "@/lib/agents";

export function Brand() {
  return (
    <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight text-ink">
      <span aria-hidden className="flex h-5 items-end gap-[2px]">
        {["researcher", "analyst", "engineer", "writer", "reviewer"].map((a, i) => (
          <span key={a} className="w-[3px] rounded-full" style={{ height: `${10 + ((i * 7) % 11)}px`, background: `var(--a-${a})` }} />
        ))}
      </span>
      Arjun_Humana
    </Link>
  );
}

export function TopBar({ title, llm, children }: { title?: string; llm?: Llm | null; children?: React.ReactNode }) {
  const router = useRouter();
  async function newWorkflow() {
    const r = await api<{ id: string }>("/workflows", { body: {} });
    router.push(`/w/${r.id}`);
  }
  return (
    <header className="flex h-12 shrink-0 items-center gap-3 border-b border-line bg-surface px-3 sm:px-4">
      <Brand />
      {title && <span className="hidden min-w-0 truncate text-muted sm:block">/ {title}</span>}
      <div className="ml-auto flex items-center gap-1.5">
        {children}
        {llm && (
          <span title={llm.mode === "demo" ? "No model is configured. Set one in .env" : `Strong: ${llm.strong} · Fast: ${llm.fast}`}
            className={cx("hidden rounded-md px-2 py-1 text-[12px] md:inline", llm.mode === "demo" ? "bg-sunken text-warn" : "text-muted")}>
            {llm.mode === "demo" ? "Demo mode" : llm.label}
          </span>
        )}
        <Link href="/harness" className="flex items-center gap-1.5 rounded-md px-2 py-1.5 text-[13px] text-muted hover:bg-sunken hover:text-ink">
          <SlidersHorizontal size={14} /> <span className="hidden sm:inline">Harness Studio</span>
        </Link>
        <button onClick={newWorkflow} className="flex items-center gap-1.5 rounded-md bg-primary px-2.5 py-1.5 text-[13px] font-medium text-primary-ink hover:opacity-90">
          <Plus size={14} /> <span className="hidden sm:inline">New workflow</span>
        </button>
      </div>
    </header>
  );
}
