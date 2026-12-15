export const AGENT_LABEL: Record<string, string> = {
  orchestrator: "Orchestrator", researcher: "Researcher", analyst: "Analyst", engineer: "Engineer", writer: "Writer", reviewer: "Reviewer",
};

/** CSS colour for an agent; unknown agents get the orchestrator's neutral. */
export function agentColor(agent: string): string {
  return AGENT_LABEL[agent] ? `var(--a-${agent})` : "var(--a-orchestrator)";
}

export function agentLabel(agent: string): string {
  return AGENT_LABEL[agent] || agent.charAt(0).toUpperCase() + agent.slice(1);
}

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

export function secs(d: number | null | undefined) {
  if (d == null) return "";
  return d < 60 ? `${d.toFixed(d < 10 ? 1 : 0)}s` : `${Math.floor(d / 60)}m ${Math.round(d % 60)}s`;
}
