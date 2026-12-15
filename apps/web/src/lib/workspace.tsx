"use client";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, streamChat, type AgEvent } from "./api";
import type { ArtifactMeta, ChatMessage, Llm, Plan } from "./types";

type State = {
  loaded: boolean; notFound: boolean; title: string; plan: Plan | null; messages: ChatMessage[];
  artifacts: Record<string, ArtifactMeta>; cache: Record<string, { version: number; data: any }>;
  tabs: string[]; active: string | null; busy: boolean; llm: Llm | null; focusStep: string | null;
};

export type WS = State & {
  wid: string;
  send: (text: string) => Promise<void>;
  open: (key: string) => void;
  close: (key: string) => void;
  loadArtifact: (key: string) => Promise<any>;
  setFocusStep: (id: string | null) => void;
};

const Ctx = createContext<WS | null>(null);
export const useWS = () => {
  const c = useContext(Ctx);
  if (!c) throw new Error("useWS outside WorkspaceProvider");
  return c;
};

let n = 0;
const rid = () => `c${Date.now().toString(36)}${(n++).toString(36)}`;

export function WorkspaceProvider({ wid, initialText, children }: { wid: string; initialText?: string; children: ReactNode }) {
  const [s, setS] = useState<State>({
    loaded: false, notFound: false, title: "", plan: null, messages: [], artifacts: {}, cache: {}, tabs: [], active: null,
    busy: false, llm: null, focusStep: null,
  });
  const ref = useRef(s);
  ref.current = s;
  const sentInitial = useRef(false);

  const load = useCallback(async () => {
    try {
      const r = await api<any>(`/workflows/${wid}`);
      const arts: Record<string, ArtifactMeta> = {};
      for (const a of r.artifacts) arts[a.key] = a;
      const keys = Object.keys(arts);
      setS((p) => ({
        ...p, loaded: true, title: r.title, plan: r.plan, messages: r.messages, artifacts: arts, llm: r.llm, busy: p.busy || r.busy,
        tabs: p.tabs.length ? p.tabs : keys.slice(-3), active: p.active ?? keys[keys.length - 1] ?? null,
      }));
      return r;
    } catch (e: any) {
      setS((p) => ({ ...p, loaded: true, notFound: e?.status === 404 }));
      return null;
    }
  }, [wid]);

  const onEvent = useCallback((e: AgEvent) => {
    setS((p) => {
      switch (e.type) {
        case "TEXT_MESSAGE_START":
          return { ...p, messages: [...p.messages, { id: e.messageId, role: "assistant", text: "", streaming: true }] };
        case "TEXT_MESSAGE_CONTENT":
          return { ...p, messages: p.messages.map((m) => (m.id === e.messageId ? { ...m, text: m.text + e.delta } : m)) };
        case "TEXT_MESSAGE_END":
          return { ...p, messages: p.messages.map((m) => (m.id === e.messageId ? { ...m, streaming: false } : m)) };
        case "STATE_SNAPSHOT":
          return { ...p, plan: e.snapshot.plan };
        case "RUN_ERROR":
          return { ...p, messages: [...p.messages, { id: rid(), role: "assistant", text: e.message || "The run stopped with an error.", error: true }] };
        case "CUSTOM": {
          const v = e.value;
          if (e.name === "message_extra")
            return { ...p, messages: p.messages.map((m) => (m.id === v.messageId ? { ...m, artifacts: v.artifacts, actions: v.actions } : m)) };
          if (e.name === "artifact") {
            const meta: ArtifactMeta = { id: v.id, key: v.key, kind: v.kind, title: v.title, version: v.version, agent: v.agent, step_id: v.step_id };
            return {
              ...p, artifacts: { ...p.artifacts, [v.key]: meta }, cache: { ...p.cache, [v.key]: { version: v.version, data: v.data } },
              tabs: p.tabs.includes(v.key) ? p.tabs : [...p.tabs, v.key], active: v.open ? v.key : p.active,
            };
          }
          if (e.name === "trace" && p.plan) {
            const { step_id, entry } = v;
            return {
              ...p, plan: {
                ...p.plan, steps: p.plan.steps.map((st) =>
                  st.id === step_id && !st.trace.some((x) => x.t === entry.t && x.text === entry.text) ? { ...st, trace: [...st.trace, entry] } : st),
              },
            };
          }
          return p;
        }
        default:
          return p;
      }
    });
  }, []);

  const send = useCallback(async (text: string) => {
    if (ref.current.busy || !text.trim()) return;
    setS((p) => ({ ...p, busy: true, messages: [...p.messages, { id: rid(), role: "user", text }] }));
    try {
      await streamChat(wid, text, onEvent);
    } catch (e: any) {
      onEvent({ type: "RUN_ERROR", message: e?.message || "Lost the connection to the backend. Check that it's running, then reload." });
    } finally {
      setS((p) => ({ ...p, busy: false }));
      load();
    }
  }, [wid, onEvent, load]);

  useEffect(() => {
    load().then((r) => {
      if (r && initialText && !sentInitial.current && r.messages.length === 0) {
        sentInitial.current = true;
        window.history.replaceState(null, "", `/w/${wid}`);
        send(initialText);
      }
    });
  }, [load, initialText, wid, send]);

  // If another tab started a run, poll until it finishes.
  useEffect(() => {
    if (!s.busy || !s.loaded) return;
    const own = s.messages.some((m) => m.streaming);
    if (own) return;
    const t = setInterval(async () => {
      const r = await api<any>(`/workflows/${wid}`).catch(() => null);
      if (r && !r.busy) { setS((p) => ({ ...p, busy: false })); load(); }
      else if (r) setS((p) => ({ ...p, plan: r.plan }));
    }, 2500);
    return () => clearInterval(t);
  }, [s.busy, s.loaded, s.messages, wid, load]);

  const open = useCallback((key: string) => setS((p) => ({ ...p, tabs: p.tabs.includes(key) ? p.tabs : [...p.tabs, key], active: key })), []);
  const close = useCallback((key: string) => setS((p) => {
    const tabs = p.tabs.filter((t) => t !== key);
    return { ...p, tabs, active: p.active === key ? tabs[tabs.length - 1] ?? null : p.active };
  }), []);
  const setFocusStep = useCallback((id: string | null) => setS((p) => ({ ...p, focusStep: id })), []);

  const loadArtifact = useCallback(async (key: string) => {
    const meta = ref.current.artifacts[key];
    const c = ref.current.cache[key];
    if (c && (!meta || c.version >= meta.version)) return c.data;
    const r = await api<any>(`/workflows/${wid}/artifacts/${encodeURIComponent(key)}`);
    setS((p) => ({ ...p, cache: { ...p.cache, [key]: { version: r.version, data: r.data } } }));
    return r.data;
  }, [wid]);

  return <Ctx.Provider value={{ ...s, wid, send, open, close, loadArtifact, setFocusStep }}>{children}</Ctx.Provider>;
}
