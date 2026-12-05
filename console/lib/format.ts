export function relTime(iso: string | number | null | undefined): string {
  if (iso === null || iso === undefined) return "—";
  const ts = typeof iso === "number" ? iso * 1000 : Date.parse(iso);
  if (Number.isNaN(ts)) return "—";
  const diff = Date.now() - ts;
  const future = diff < 0;
  const abs = Math.abs(diff);
  const mins = Math.round(abs / 60000);
  let text: string;
  if (abs < 45000) text = "just now";
  else if (mins < 60) text = `${mins}m`;
  else if (mins < 60 * 24) text = `${Math.round(mins / 60)}h`;
  else if (mins < 60 * 24 * 30) text = `${Math.round(mins / (60 * 24))}d`;
  else text = `${Math.round(mins / (60 * 24 * 30))}mo`;
  if (text === "just now") return text;
  return future ? `in ${text}` : `${text} ago`;
}

export function fmtDate(iso: string | number | null | undefined): string {
  if (iso === null || iso === undefined) return "—";
  const d = typeof iso === "number" ? new Date(iso * 1000) : new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export function runDuration(
  started: string | null,
  finished: string | null,
): string {
  if (!started || !finished) return "—";
  const ms = Date.parse(finished) - Date.parse(started);
  if (Number.isNaN(ms) || ms < 0) return "—";
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

export function shortId(id: string): string {
  return id ? `${id.slice(0, 8)}…` : "—";
}

export function pct(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(0)}%`;
}

export function deltaText(delta: number | null): string {
  if (delta === null || delta === undefined) return "—";
  const rounded = Math.round(delta * 10) / 10;
  if (rounded > 0) return `+${rounded}`;
  return `${rounded}`;
}
