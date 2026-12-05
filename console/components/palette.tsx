// Command palette (Cmd/Ctrl+K): keyboard-first navigation.
// One modal, grouped results, arrow keys + Enter; Esc closes.

"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { IconSearch } from "@/components/icons";
import { clearToken } from "@/lib/api";

export interface PaletteAction {
  id: string;
  label: string;
  group: string;
  hint?: string;
  run: () => void;
}

export function CommandPalette({
  open,
  onClose,
  actions,
}: {
  open: boolean;
  onClose: () => void;
  actions: PaletteAction[];
}) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return actions;
    return actions.filter(
      (a) =>
        a.label.toLowerCase().includes(q) ||
        a.group.toLowerCase().includes(q),
    );
  }, [actions, query]);

  // clamp selection to the (possibly filtered) list length in render
  const activeIdx = Math.min(active, Math.max(0, results.length - 1));

  // precompute group header visibility (pure, no mutation during render)
  const withGroups = useMemo(() => {
    return results.map((a, idx) => ({
      a,
      idx,
      showGroup: idx === 0 || results[idx - 1].group !== a.group,
    }));
  }, [results]);

  useEffect(() => {
    if (!open) return;
    // queued (not synchronous): reset transient state when the palette opens
    const t = setTimeout(() => {
      setQuery("");
      setActive(0);
      inputRef.current?.focus();
    }, 10);
    return () => clearTimeout(t);
  }, [open]);

  useEffect(() => {
    const el = listRef.current?.querySelector<HTMLElement>(
      `[data-idx="${activeIdx}"]`,
    );
    el?.scrollIntoView({ block: "nearest" });
  }, [activeIdx]);

  if (!open) return null;

  const go = (idx: number) => {
    const action = results[idx];
    if (!action) return;
    onClose();
    action.run();
  };

  return (
    <div
      className="fixed inset-0 z-[60] flex items-start justify-center bg-ink/25 p-4 backdrop-blur-[2px]"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        className="dw-in mt-[12vh] w-full max-w-md overflow-hidden rounded-xl border border-edge bg-panel shadow-raised"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 border-b border-edge px-4">
          <IconSearch size={16} className="shrink-0 text-dim" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setActive((i) => Math.min(i + 1, results.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActive((i) => Math.max(i - 1, 0));
              } else if (e.key === "Enter") {
                e.preventDefault();
                go(active);
              } else if (e.key === "Escape") {
                onClose();
              }
            }}
            placeholder="Search pages and actions…"
            className="h-12 w-full bg-transparent text-sm text-ink outline-none placeholder:text-dim"
          />
          <kbd className="shrink-0 rounded border border-edge2 bg-panel2 px-1.5 py-0.5 font-mono text-[10px] text-dim">
            ESC
          </kbd>
        </div>
        <div ref={listRef} className="max-h-80 overflow-y-auto p-1.5">
          {results.length === 0 && (
            <p className="px-3 py-6 text-center text-[13px] text-dim">
              No matches for “{query}”
            </p>
          )}
          {withGroups.map(({ a, idx, showGroup }) => (
              <div key={a.id}>
                {showGroup && (
                  <p className="px-2.5 pt-2 pb-1 text-[10px] font-semibold tracking-[0.08em] text-dim uppercase">
                    {a.group}
                  </p>
                )}
                <button
                  data-idx={idx}
                  onMouseMove={() => setActive(idx)}
                  onClick={() => go(idx)}
                  className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-[13px] transition-colors ${
                    idx === activeIdx
                      ? "bg-accentbg text-accent"
                      : "text-ink hover:bg-panel2"
                  }`}
                >
                  <span>{a.label}</span>
                  {a.hint && (
                    <span className="font-mono text-[10px] text-dim">
                      {a.hint}
                    </span>
                  )}
                </button>
              </div>
            ))}
        </div>
      </div>
    </div>
  );
}

/** Standard palette actions for the console (nav + account). */
export function consoleActions(
  router: ReturnType<typeof useRouter>,
): PaletteAction[] {
  const nav = (href: string, label: string) => ({
    id: `nav-${href}`,
    label: `Go to ${label}`,
    group: "Navigate",
    run: () => router.push(href),
  });
  return [
    nav("/", "Overview"),
    nav("/skills", "Skills"),
    nav("/runs", "Runs"),
    nav("/drift", "Drift"),
    nav("/reports", "Reports"),
    nav("/watch", "Watch"),
    nav("/settings", "Settings"),
    {
      id: "docs",
      label: "Open API docs",
      group: "Actions",
      run: () => window.open("/docs", "_blank", "noreferrer"),
    },
    {
      id: "logout",
      label: "Sign out",
      group: "Account",
      run: () => {
        void fetch("/api/v1/auth/logout", { method: "POST" }).catch(() => {});
        clearToken();
        router.replace("/login");
      },
    },
  ];
}
