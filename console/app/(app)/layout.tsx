"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { clearToken, getToken, useApi } from "@/lib/api";
import type { HealthInfo, MeInfo } from "@/lib/types";
import { Spinner, Toaster, Badge } from "@/components/ui";
import {
  IconBoxes,
  IconChevronDown,
  IconExternal,
  IconGrid,
  IconLogout,
  IconMenu,
  IconPanel,
  IconPlay,
  IconPulse,
  IconRadar,
  IconReport,
  IconSearch,
  IconSettings,
  IconX,
  LogoMark,
} from "@/components/icons";
import { CommandPalette, consoleActions } from "@/components/palette";

const GROUPS: { label: string | null; items: { href: string; label: string; icon: typeof IconGrid }[] }[] = [
  {
    label: null,
    items: [{ href: "/", label: "Overview", icon: IconGrid }],
  },
  {
    label: "Monitor",
    items: [
      { href: "/drift", label: "Drift", icon: IconPulse },
      { href: "/watch", label: "Watch", icon: IconRadar },
    ],
  },
  {
    label: "Manage",
    items: [
      { href: "/skills", label: "Skills", icon: IconBoxes },
      { href: "/runs", label: "Runs", icon: IconPlay },
    ],
  },
  {
    label: "Output",
    items: [{ href: "/reports", label: "Reports", icon: IconReport }],
  },
];

const PAGES: Record<string, { title: string; sub: string }> = {
  "/": { title: "Overview", sub: "Fleet health at a glance" },
  "/skills": { title: "Skills", sub: "Ingested skills, suites and approval" },
  "/runs": { title: "Runs", sub: "Live queue and run history" },
  "/drift": { title: "Drift", sub: "Verdicts and compatibility matrix" },
  "/reports": { title: "Reports", sub: "Signed reports and badges" },
  "/watch": { title: "Watch", sub: "Model releases and SLA windows" },
  "/settings": { title: "Settings", sub: "Account, keys and integrations" },
};

const COLLAPSE_KEY = "dw_sidebar_collapsed";

export default function ConsoleLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [ready, setReady] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  const { data: health } = useApi<HealthInfo>("/health", { refreshMs: 30000 });
  const { data: me } = useApi<MeInfo>("/api/v1/auth/me");

  useEffect(() => {
    if (!getToken()) {
      router.replace("/login");
      return;
    }
    // queued (not synchronous): read the persisted sidebar state + flip ready
    const handle = setTimeout(() => {
      setCollapsed(window.localStorage.getItem(COLLAPSE_KEY) === "1");
      setReady(true);
    }, 0);
    return () => clearTimeout(handle);
  }, [router]);

  // Cmd/Ctrl+K opens the palette anywhere in the console
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // click-away closes the account menu
  useEffect(() => {
    if (!menuOpen) return;
    const onDown = (e: MouseEvent) => {
      if (!menuRef.current?.contains(e.target as Node)) setMenuOpen(false);
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [menuOpen]);

  if (!ready) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Spinner label="Loading console" />
      </div>
    );
  }

  const page =
    PAGES[pathname] ??
    (pathname.startsWith("/runs/")
      ? { title: "Run detail", sub: "Per-case results and scores" }
      : pathname.startsWith("/reports/")
        ? { title: "Report", sub: "Signed drift report" }
        : { title: "Console", sub: "" });

  const toggleCollapse = () => {
    setCollapsed((v) => {
      window.localStorage.setItem(COLLAPSE_KEY, v ? "0" : "1");
      return !v;
    });
  };

  function signOut() {
    void fetch("/api/v1/auth/logout", { method: "POST" }).catch(() => {});
    clearToken();
    router.replace("/login");
  }

  const userName = me?.user?.name || me?.org?.name || "Account";
  const userEmail = me?.user?.email ?? "API session";

  const sidebar = (
    <div className="flex h-full flex-col">
      {/* brand */}
      <div className="flex h-14 items-center gap-2.5 border-b border-edge px-4">
        <LogoMark size={26} />
        {!collapsed && (
          <div className="min-w-0">
            <p className="truncate text-[13.5px] leading-tight font-semibold tracking-[-0.01em] text-ink">
              DriftWatch
            </p>
            <p className="text-[10.5px] leading-tight text-dim">
              skill drift console
            </p>
          </div>
        )}
        <span className="flex-1" />
        <button
          onClick={() => setDrawer(false)}
          className="rounded-md p-1.5 text-dim transition-colors hover:bg-panel2 hover:text-ink md:hidden"
          aria-label="Close menu"
        >
          <IconX size={15} />
        </button>
      </div>

      {/* nav */}
      <nav className="flex-1 overflow-y-auto px-2.5 py-3">
        {GROUPS.map((group, gi) => (
          <div key={gi} className={gi > 0 ? "mt-4" : ""}>
            {group.label && !collapsed && (
              <p className="px-2.5 pb-1 text-[10px] font-semibold tracking-[0.08em] text-dim uppercase">
                {group.label}
              </p>
            )}
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const active =
                  item.href === "/"
                    ? pathname === "/"
                    : pathname.startsWith(item.href);
                const Icon = item.icon;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setDrawer(false)}
                    title={collapsed ? item.label : undefined}
                    className={`flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-[13px] font-medium transition-colors ${
                      active
                        ? "bg-accentbg text-accent"
                        : "text-muted hover:bg-panel2 hover:text-ink"
                    } ${collapsed ? "justify-center" : ""}`}
                  >
                    <Icon size={15.5} className="shrink-0" />
                    {!collapsed && item.label}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      {/* settings + account */}
      <div className="border-t border-edge p-2.5">
        <Link
          href="/settings"
          onClick={() => setDrawer(false)}
          title={collapsed ? "Settings" : undefined}
          className={`flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-[13px] font-medium text-muted transition-colors hover:bg-panel2 hover:text-ink ${
            pathname.startsWith("/settings") && "bg-accentbg text-accent"
          } ${collapsed ? "justify-center" : ""}`}
        >
          <IconSettings size={15.5} className="shrink-0" />
          {!collapsed && "Settings"}
        </Link>

        <div ref={menuRef} className="relative mt-2">
          {collapsed ? (
            <button
              onClick={signOut}
              title="Sign out"
              className="flex h-8 w-full items-center justify-center rounded-lg text-muted transition-colors hover:bg-panel2 hover:text-ink"
            >
              <IconLogout size={15.5} />
            </button>
          ) : (
            <>
              <button
                onClick={() => setMenuOpen((v) => !v)}
                className="flex w-full items-center gap-2.5 rounded-lg border border-transparent px-1.5 py-1.5 text-left transition-colors hover:border-edge hover:bg-panel2"
              >
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-accentbg text-[11px] font-semibold text-accent">
                  {userName.slice(0, 1).toUpperCase()}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[12.5px] leading-tight font-medium text-ink">
                    {userName}
                  </span>
                  <span className="block truncate text-[10.5px] leading-tight text-dim">
                    {userEmail}
                  </span>
                </span>
                <IconChevronDown size={14} className="shrink-0 text-dim" />
              </button>
              {menuOpen && (
                <div className="dw-in absolute bottom-full left-0 z-50 mb-1.5 w-full rounded-xl border border-edge bg-panel p-1.5 shadow-pop">
                  <div className="border-b border-edge px-2.5 pt-2 pb-2.5">
                    <p className="text-[10px] font-semibold tracking-[0.07em] text-dim uppercase">
                      Organization
                    </p>
                    <p className="mt-0.5 flex items-center gap-1.5 text-[13px] font-medium text-ink">
                      {me?.org?.name ?? "—"}
                      <Badge tone="accent">{me?.org?.plan ?? "…"}</Badge>
                    </p>
                  </div>
                  <button
                    onClick={signOut}
                    className="mt-1.5 flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-[13px] text-muted transition-colors hover:bg-badbg hover:text-bad"
                  >
                    <IconLogout size={14} />
                    Sign out
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen">
      {/* desktop sidebar */}
      <aside
        className={`sticky top-0 hidden h-screen shrink-0 border-r border-edge bg-panel transition-[width] duration-150 md:block ${
          collapsed ? "w-[62px]" : "w-60"
        }`}
      >
        {sidebar}
      </aside>

      {/* mobile drawer */}
      {drawer && (
        <div className="fixed inset-0 z-50 md:hidden">
          <div
            className="absolute inset-0 bg-ink/30 backdrop-blur-[2px]"
            onClick={() => setDrawer(false)}
          />
          <aside className="absolute top-0 left-0 h-full w-64 border-r border-edge bg-panel shadow-raised">
            {sidebar}
          </aside>
        </div>
      )}

      {/* main column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-40 flex h-14 items-center gap-3 border-b border-edge bg-page/85 px-4 backdrop-blur md:px-6">
          <button
            onClick={() => setDrawer(true)}
            className="rounded-md p-1.5 text-muted transition-colors hover:bg-panel2 hover:text-ink md:hidden"
            aria-label="Open menu"
          >
            <IconMenu size={17} />
          </button>
          <div className="min-w-0">
            <h1 className="truncate text-[14.5px] font-semibold tracking-[-0.01em] text-ink">
              {page.title}
            </h1>
            {page.sub && (
              <p className="hidden truncate text-[11.5px] text-dim sm:block">
                {page.sub}
              </p>
            )}
          </div>

          <span className="flex-1" />

          <button
            onClick={() => setPaletteOpen(true)}
            className="flex h-8 items-center gap-2 rounded-lg border border-edge2 bg-panel px-2.5 text-[12.5px] text-dim transition-colors hover:border-edge2 hover:bg-panel2"
          >
            <IconSearch size={14} />
            <span className="hidden sm:inline">Search</span>
            <kbd className="hidden rounded border border-edge bg-panel2 px-1 font-mono text-[10px] sm:inline">
              ⌘K
            </kbd>
          </button>

          <div className="hidden h-5 items-center gap-1.5 rounded-lg border border-edge bg-panel px-2 text-[11.5px] text-muted md:flex">
            <span
              className={`inline-block h-1.5 w-1.5 rounded-full ${
                health?.status === "ok" ? "bg-good" : "dw-pulse bg-warn"
              }`}
            />
            <span className="tnum">v{health?.version ?? "?"}</span>
          </div>

          <a
            href="/docs"
            target="_blank"
            rel="noreferrer"
            className="flex h-8 items-center gap-1.5 rounded-lg border border-edge2 bg-panel px-2.5 text-[12.5px] font-medium text-muted transition-colors hover:bg-panel2 hover:text-ink"
          >
            <IconExternal size={13} />
            <span className="hidden sm:inline">API docs</span>
          </a>

          <button
            onClick={toggleCollapse}
            className="hidden h-8 w-8 items-center justify-center rounded-lg text-dim transition-colors hover:bg-panel2 hover:text-ink lg:flex"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            <IconPanel size={15} className={collapsed ? "" : "-scale-x-100"} />
          </button>
        </header>

        <main className="min-w-0 flex-1 p-4 md:p-6">{children}</main>
      </div>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        actions={consoleActions(router)}
      />
      <Toaster />
    </div>
  );
}
