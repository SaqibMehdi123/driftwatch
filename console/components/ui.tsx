// DriftWatch design system.
//
// Language: "quiet chrome" — white panels on a near-white canvas, 1px
// borders instead of shadows, one accent color, and status colors that
// appear only where something actually has a state. Hierarchy comes from
// type weight and spacing (Stripe/Linear school), not decoration.

"use client";

import {
  useEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type ReactNode,
} from "react";
import type { BadgeState, Verdict } from "@/lib/types";
import {
  IconAlert,
  IconCheck,
  IconCheckCircle,
  IconCopy,
  IconX,
  IconXCircle,
} from "@/components/icons";

/* ------------------------------------------------------------------ card */

export function Card({
  title,
  right,
  children,
  className = "",
  pad = true,
}: {
  title?: ReactNode;
  right?: ReactNode;
  children: ReactNode;
  className?: string;
  pad?: boolean;
}) {
  return (
    <section
      className={`rounded-xl border border-edge bg-panel ${className}`}
    >
      {title !== undefined && (
        <header className="flex items-center justify-between gap-3 border-b border-edge px-4 py-3">
          <h2 className="text-[13px] font-semibold text-ink">{title}</h2>
          {right}
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

/** Page heading row: title, one-line description, right-side actions. */
export function PageHeader({
  title,
  sub,
  right,
}: {
  title: ReactNode;
  sub?: ReactNode;
  right?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-lg font-semibold tracking-[-0.01em] text-ink">
          {title}
        </h1>
        {sub && <p className="mt-0.5 text-[13px] text-muted">{sub}</p>}
      </div>
      {right && <div className="flex items-center gap-2">{right}</div>}
    </div>
  );
}

/* -------------------------------------------------------------- feedback */

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-8 text-dim">
      <span className="dw-spin inline-block h-4 w-4 rounded-full border-2 border-edge2 border-t-accent" />
      <span className="text-[13px]">{label}…</span>
    </div>
  );
}

export function ErrorNote({ message }: { message: string }) {
  return (
    <div className="flex items-start gap-2.5 rounded-lg border border-bad/25 bg-badbg px-3.5 py-3 text-[13px] text-bad">
      <IconAlert size={16} className="mt-px shrink-0" />
      <span className="leading-snug">{message}</span>
    </div>
  );
}

export function Empty({
  title,
  hint,
  action,
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center gap-1.5 px-6 py-12 text-center">
      <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-edge bg-panel2 text-dim">
        <IconX size={16} className="opacity-60" />
      </div>
      <p className="text-[13px] font-medium text-ink">{title}</p>
      {hint && <p className="max-w-sm text-xs leading-relaxed text-dim">{hint}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

/** Loading placeholder row(s) for tables and panels. */
export function Skeleton({ className = "" }: { className?: string }) {
  return (
    <div className={`dw-shimmer rounded-md ${className || "h-4 w-full"}`} />
  );
}

export function SkeletonRows({ rows = 5, cols = 4 }: { rows?: number; cols?: number }) {
  return (
    <div className="space-y-2.5 p-4">
      {Array.from({ length: rows }).map((_, r) => (
        <div key={r} className="flex gap-4">
          {Array.from({ length: cols }).map((_, c) => (
            <Skeleton
              key={c}
              className={`h-3.5 ${c === 0 ? "w-1/4" : c === cols - 1 ? "flex-1" : "w-1/6"}`}
            />
          ))}
        </div>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ toast */

export type ToastTone = "good" | "bad" | "warn" | "accent";

export interface ToastItem {
  id: number;
  tone: ToastTone;
  message: string;
}

type ToastListener = (t: ToastItem) => void;
let toastSeq = 1;
const listeners = new Set<ToastListener>();

/** Fire a toast from anywhere (no context needed). */
export function toast(tone: ToastTone, message: string): void {
  const item = { id: toastSeq++, tone, message };
  listeners.forEach((fn) => fn(item));
}

export function Toaster() {
  const [items, setItems] = useState<ToastItem[]>([]);
  useEffect(() => {
    const on: ToastListener = (t) => {
      setItems((prev) => [...prev, t]);
      setTimeout(() => {
        setItems((prev) => prev.filter((x) => x.id !== t.id));
      }, 4200);
    };
    listeners.add(on);
    return () => {
      listeners.delete(on);
    };
  }, []);
  const icons: Record<ToastTone, ReactNode> = {
    good: <IconCheckCircle size={16} className="text-good" />,
    bad: <IconXCircle size={16} className="text-bad" />,
    warn: <IconAlert size={16} className="text-warn" />,
    accent: <IconCheck size={16} className="text-accent" />,
  };
  return (
    <div
      className="pointer-events-none fixed right-4 bottom-4 z-[70] flex w-full max-w-sm flex-col gap-2"
      role="status"
      aria-live="polite"
    >
      {items.map((t) => (
        <div
          key={t.id}
          className="dw-toast-in pointer-events-auto flex items-start gap-2.5 rounded-lg border border-edge bg-panel px-3.5 py-3 shadow-pop"
        >
          <span className="mt-px shrink-0">{icons[t.tone]}</span>
          <p className="flex-1 text-[13px] leading-snug text-ink">{t.message}</p>
          <button
            onClick={() => setItems((prev) => prev.filter((x) => x.id !== t.id))}
            className="shrink-0 rounded p-0.5 text-dim transition-colors hover:bg-panel2 hover:text-ink"
            aria-label="Dismiss"
          >
            <IconX size={13} />
          </button>
        </div>
      ))}
    </div>
  );
}

/* ---------------------------------------------------------------- button */

type BtnVariant = "primary" | "secondary" | "ghost" | "danger";

export function Btn({
  children,
  variant = "secondary",
  size = "md",
  className = "",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: BtnVariant;
  size?: "sm" | "md";
}) {
  const base =
    "inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";
  const sizes = size === "sm" ? "h-7 px-2.5 text-xs" : "h-9 px-3.5 text-[13px]";
  const variants: Record<BtnVariant, string> = {
    primary: "bg-accent text-white hover:bg-accent2",
    secondary:
      "border border-edge2 bg-panel text-ink hover:bg-panel2 hover:border-edge2",
    ghost: "text-muted hover:bg-panel2 hover:text-ink",
    danger: "border border-bad/30 bg-panel text-bad hover:bg-badbg",
  };
  return (
    <button className={`${base} ${sizes} ${variants[variant]} ${className}`} {...rest}>
      {children}
    </button>
  );
}

/** Copy-to-clipboard chip with a two-state icon. */
export function CopyBtn({
  value,
  label = "Copy",
  size = "sm",
}: {
  value: string;
  label?: string;
  size?: "sm" | "md";
}) {
  const [done, setDone] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);
  return (
    <Btn
      variant="secondary"
      size={size}
      onClick={() => {
        void navigator.clipboard?.writeText(value);
        setDone(true);
        if (timer.current) clearTimeout(timer.current);
        timer.current = setTimeout(() => setDone(false), 1600);
      }}
      title={`${label}: ${value}`}
    >
      {done ? <IconCheck size={13} className="text-good" /> : <IconCopy size={13} />}
      {done ? "Copied" : label}
    </Btn>
  );
}

/* ----------------------------------------------------------------- badge */

type Tone = "good" | "bad" | "warn" | "accent" | "dim";

const toneClasses: Record<Tone, string> = {
  good: "bg-goodbg text-good",
  bad: "bg-badbg text-bad",
  warn: "bg-warnbg text-warn",
  accent: "bg-accentbg text-accent",
  dim: "bg-panel2 text-muted",
};

export function Badge({
  tone = "dim",
  children,
  className = "",
}: {
  tone?: Tone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium ${toneClasses[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function Dot({ tone = "dim" }: { tone?: Tone }) {
  const colors: Record<Tone, string> = {
    good: "bg-good",
    bad: "bg-bad",
    warn: "bg-warn",
    accent: "bg-accent",
    dim: "bg-dim",
  };
  return (
    <span className={`inline-block h-1.5 w-1.5 rounded-full ${colors[tone]}`} />
  );
}

export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  if (verdict === "major")
    return <Badge tone="bad">major drift</Badge>;
  if (verdict === "minor") return <Badge tone="warn">minor drift</Badge>;
  return <Badge tone="good">no drift</Badge>;
}

export function BadgeStateChip({ state }: { state: BadgeState }) {
  if (state === "pass") return <Badge tone="good">pass</Badge>;
  if (state === "fail") return <Badge tone="bad">fail</Badge>;
  if (state === "warn") return <Badge tone="warn">warn</Badge>;
  return <Badge tone="dim">unknown</Badge>;
}

export function StatusPill({ status }: { status: string }) {
  if (status === "succeeded") return <Badge tone="good">succeeded</Badge>;
  if (status === "failed") return <Badge tone="bad">failed</Badge>;
  if (status === "running")
    return (
      <Badge tone="accent">
        <span className="dw-pulse inline-block h-1.5 w-1.5 rounded-full bg-accent" />
        running
      </Badge>
    );
  return <Badge tone="dim">queued</Badge>;
}

export function KindPill({ kind }: { kind: string }) {
  const tones: Record<string, Tone> = {
    baseline: "accent",
    update: "warn",
    manual: "dim",
    canary: "dim",
    pr_check: "dim",
  };
  return <Badge tone={tones[kind] ?? "dim"}>{kind}</Badge>;
}

/* ------------------------------------------------------------------ stat */

export function Stat({
  label,
  value,
  sub,
  tone,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  tone?: Tone;
}) {
  const valueColor: Record<Tone, string> = {
    good: "text-good",
    bad: "text-bad",
    warn: "text-warn",
    accent: "text-accent",
    dim: "text-muted",
  };
  return (
    <div className="rounded-xl border border-edge bg-panel px-4 py-3.5">
      <p className="text-[11px] font-semibold tracking-[0.07em] text-dim uppercase">
        {label}
      </p>
      <p className={`mt-1.5 text-[26px] leading-8 font-semibold tnum ${tone ? valueColor[tone] : "text-ink"}`}>
        {value}
      </p>
      {sub && <p className="mt-0.5 text-xs text-dim">{sub}</p>}
    </div>
  );
}

/* ----------------------------------------------------------------- table */

export function Th({
  children,
  className = "",
}: {
  children?: ReactNode;
  className?: string;
}) {
  return (
    <th
      className={`border-b border-edge px-3 py-2 text-left text-[11px] font-semibold tracking-[0.06em] text-dim uppercase ${className}`}
    >
      {children}
    </th>
  );
}

export function Td({
  children,
  className = "",
  onClick,
}: {
  children?: ReactNode;
  className?: string;
  onClick?: (e: React.MouseEvent<HTMLTableCellElement>) => void;
}) {
  return (
    <td
      className={`border-b border-edge/70 px-3 py-2.5 align-middle ${className}`}
      onClick={onClick}
    >
      {children}
    </td>
  );
}

/* ----------------------------------------------------------------- modal */

export function Modal({
  title,
  onClose,
  children,
  footer,
  wide = false,
}: {
  title: ReactNode;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-ink/25 p-4 backdrop-blur-[2px]"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        className={`dw-in mt-[8vh] w-full ${wide ? "max-w-3xl" : "max-w-lg"} rounded-xl border border-edge bg-panel shadow-raised`}
        onClick={(e) => e.stopPropagation()}
      >
        <header className="flex items-center justify-between border-b border-edge px-5 py-3.5">
          <h3 className="text-sm font-semibold text-ink">{title}</h3>
          <button
            onClick={onClose}
            className="rounded-md p-1 text-dim transition-colors hover:bg-panel2 hover:text-ink"
            aria-label="Close"
          >
            <IconX size={15} />
          </button>
        </header>
        <div className="p-5">{children}</div>
        {footer && (
          <footer className="flex items-center justify-end gap-2 border-t border-edge px-5 py-3.5">
            {footer}
          </footer>
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------- dimension */

/** Baseline-vs-current bars for one dimension. */
export function DimensionBar({
  label,
  baseline,
  current,
}: {
  label: string;
  baseline: number | null;
  current: number | null;
}) {
  const delta =
    baseline !== null && current !== null ? current - baseline : null;
  const deltaTone =
    delta === null
      ? "text-dim"
      : delta <= -10
        ? "text-bad"
        : delta < 0
          ? "text-warn"
          : delta > 0
            ? "text-good"
            : "text-dim";
  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between text-xs">
        <span className="text-muted">{label}</span>
        <span className={`tnum font-mono text-[11px] ${deltaTone}`}>
          {baseline ?? "—"} → {current ?? "—"}
          {delta !== null && delta !== 0 && (
            <span className="ml-1.5">
              ({delta > 0 ? "+" : ""}
              {Math.round(delta * 10) / 10})
            </span>
          )}
        </span>
      </div>
      <div className="flex flex-col gap-1">
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-panel2">
          <div
            className="h-full rounded-full bg-edge2"
            style={{ width: `${clamp(baseline)}%` }}
          />
        </div>
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-panel2">
          <div
            className={`h-full rounded-full ${deltaToneToBar(delta)}`}
            style={{ width: `${clamp(current)}%` }}
          />
        </div>
      </div>
    </div>
  );
}

function clamp(n: number | null): number {
  if (n === null) return 0;
  return Math.max(0, Math.min(100, n));
}

function deltaToneToBar(delta: number | null): string {
  if (delta === null) return "bg-edge2";
  if (delta <= -10) return "bg-bad";
  if (delta < 0) return "bg-warn";
  if (delta > 0) return "bg-good";
  return "bg-accent";
}

/* ---------------------------------------------------------------- inputs */

export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: ReactNode;
  error?: string | null;
  children: ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-[13px] font-medium text-ink">
        {label}
      </span>
      {children}
      {hint && !error && (
        <span className="mt-1.5 block text-xs leading-relaxed text-dim">
          {hint}
        </span>
      )}
      {error && (
        <span className="mt-1.5 block text-xs text-bad">{error}</span>
      )}
    </label>
  );
}

export const inputCls =
  "w-full rounded-lg border border-edge2 bg-panel px-3 py-2 text-[13px] text-ink " +
  "transition-colors outline-none placeholder:text-dim " +
  "focus:border-accent focus:ring-2 focus:ring-accent/15";
