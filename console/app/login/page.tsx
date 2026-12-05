"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, getToken, setToken } from "@/lib/api";
import type { AuthResult, OrgInfo } from "@/lib/types";
import { Btn, Field, inputCls } from "@/components/ui";
import {
  IconBoxes,
  IconRadar,
  IconReport,
  IconShield,
  LogoMark,
} from "@/components/icons";

type Mode = "login" | "register";

/** Demo seam: /api/demo-token exposes seeded demo credentials (dev only). */
async function probeDemo(): Promise<{ email: string; password: string } | null> {
  try {
    const res = await fetch("/api/demo-token");
    const d = (await res.json()) as {
      available?: boolean;
      email?: string;
      password?: string;
    };
    if (d.available && d.email && d.password) {
      return { email: d.email, password: d.password };
    }
    return null;
  } catch {
    return null;
  }
}

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [orgName, setOrgName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState<{ email: string; password: string } | null>(
    null,
  );
  const [checking, setChecking] = useState(true);
  const [showToken, setShowToken] = useState(false);
  const [token, setTokenInput] = useState("");

  useEffect(() => {
    const boot = async () => {
      const existing = getToken();
      if (existing) {
        try {
          await api<OrgInfo>("/api/v1/orgs/me");
          router.replace("/");
          return;
        } catch {
          /* stale token -> show the form */
        }
      }
      setDemo(await probeDemo());
      setChecking(false);
    };
    void boot();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function submit(
    endpoint: "/api/v1/auth/login" | "/api/v1/auth/register",
    body: Record<string, unknown>,
  ) {
    setBusy(true);
    setError(null);
    try {
      const res = await api<AuthResult>(endpoint, { json: body });
      setToken(res.api_token);
      router.replace("/");
    } catch (e) {
      setError(e instanceof Error ? e.message : "something went wrong");
      setBusy(false);
    }
  }

  function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (mode === "login") {
      void submit("/api/v1/auth/login", { email, password });
    } else {
      void submit("/api/v1/auth/register", { email, password, name, org_name: orgName });
    }
  }

  async function loginDemo() {
    if (!demo) return;
    setEmail(demo.email);
    setPassword(demo.password);
    await submit("/api/v1/auth/login", demo);
  }

  if (checking) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-page">
        <div className="flex items-center gap-2.5 text-dim">
          <span className="dw-spin inline-block h-4 w-4 rounded-full border-2 border-edge2 border-t-accent" />
          <span className="text-sm">Checking session…</span>
        </div>
      </main>
    );
  }

  return (
    <main className="flex min-h-screen bg-page">
      {/* -------------------------------------------------- brand panel */}
      <section className="relative hidden w-[46%] flex-col justify-between overflow-hidden bg-accent2 p-10 text-white lg:flex">
        <div
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              "radial-gradient(48rem 30rem at 78% 108%, rgba(99,102,241,.55), transparent 60%), radial-gradient(36rem 22rem at 12% -8%, rgba(129,140,248,.35), transparent 55%)",
          }}
        />
        <div className="relative flex items-center gap-2.5">
          <LogoMark size={30} />
          <div>
            <p className="text-[15px] leading-tight font-semibold">DriftWatch</p>
            <p className="text-[11px] leading-tight text-indigo-200">
              CI for agent skills
            </p>
          </div>
        </div>

        <div className="relative max-w-md">
          <h2 className="text-[28px] leading-[1.2] font-semibold tracking-[-0.02em]">
            Your skills passed yesterday.
            <br />
            Know the moment they don&apos;t.
          </h2>
          <p className="mt-3 text-[13.5px] leading-relaxed text-indigo-100/90">
            DriftWatch captures a certified baseline for every agent skill,
            watches model release feeds, re-runs the baseline when providers
            ship updates, and turns the difference into signed drift reports —
            inside an SLA you set.
          </p>
          <ul className="mt-6 space-y-3 text-[13px]">
            {[
              { icon: IconRadar, text: "Monitors every model release that can break a skill" },
              { icon: IconShield, text: "Human-approved baselines you can actually trust" },
              { icon: IconReport, text: "Signed reports and badges your customers can verify" },
            ].map((row, i) => (
              <li key={i} className="flex items-center gap-2.5 text-indigo-50">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-white/10">
                  <row.icon size={13} />
                </span>
                {row.text}
              </li>
            ))}
          </ul>
        </div>

        <div className="relative flex items-center gap-2 text-[11.5px] text-indigo-200/80">
          <IconBoxes size={13} />
          baselines · re-runs · drift verdicts · SLA alerts
        </div>
      </section>

      {/* -------------------------------------------------- auth panel */}
      <section className="flex min-w-0 flex-1 flex-col items-center justify-center px-4 py-10">
        <div className="w-full max-w-[400px]">
          <div className="mb-6 flex items-center gap-2.5 lg:hidden">
            <LogoMark size={28} />
            <p className="text-[15px] font-semibold text-ink">DriftWatch</p>
          </div>

          <h1 className="text-[22px] font-semibold tracking-[-0.015em] text-ink">
            {mode === "login" ? "Sign in to the console" : "Create your account"}
          </h1>
          <p className="mt-1 text-[13px] text-muted">
            {mode === "login"
              ? "Welcome back. Enter your email and password."
              : "Free tier, no credit card — your workspace is created with you."}
          </p>

          <form className="mt-5 space-y-4" onSubmit={onSubmit}>
            {mode === "register" && (
              <>
                <Field label="Your name">
                  <input
                    className={inputCls}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Dana Whitfield"
                    autoComplete="name"
                  />
                </Field>
                <Field
                  label="Workspace name"
                  hint="Optional — we name it after you when left empty."
                >
                  <input
                    className={inputCls}
                    value={orgName}
                    onChange={(e) => setOrgName(e.target.value)}
                    placeholder="Acme Agents"
                    autoComplete="organization"
                  />
                </Field>
              </>
            )}

            <Field label="Email">
              <input
                className={inputCls}
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                autoComplete="email"
                required
              />
            </Field>

            <Field
              label="Password"
              hint={
                mode === "register" ? "At least 8 characters." : undefined
              }
            >
              <input
                className={inputCls}
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                autoComplete={
                  mode === "login" ? "current-password" : "new-password"
                }
                required
                minLength={8}
              />
            </Field>

            {error && (
              <p className="rounded-lg border border-bad/25 bg-badbg px-3 py-2.5 text-[13px] text-bad">
                {error}
              </p>
            )}

            <Btn variant="primary" className="h-9.5 w-full" disabled={busy}>
              {busy
                ? "Working…"
                : mode === "login"
                  ? "Sign in"
                  : "Create account"}
            </Btn>
          </form>

          <p className="mt-4 text-center text-[13px] text-muted">
            {mode === "login" ? (
              <>
                New to DriftWatch?{" "}
                <button
                  type="button"
                  className="font-medium text-accent hover:underline"
                  onClick={() => {
                    setMode("register");
                    setError(null);
                  }}
                >
                  Create an account
                </button>
              </>
            ) : (
              <>
                Already have an account?{" "}
                <button
                  type="button"
                  className="font-medium text-accent hover:underline"
                  onClick={() => {
                    setMode("login");
                    setError(null);
                  }}
                >
                  Sign in
                </button>
              </>
            )}
          </p>

          {demo && (
            <div className="mt-4 rounded-xl border border-dashed border-edge2 bg-panel2/60 p-3.5">
              <p className="text-[12px] leading-relaxed text-muted">
                This is a seeded demo instance. Explore it with the demo
                account —{" "}
                <code className="rounded bg-panel px-1 py-px font-mono text-[11px] text-ink">
                  {demo.email}
                </code>
              </p>
              <Btn
                size="sm"
                variant="secondary"
                className="mt-2"
                onClick={() => void loginDemo()}
                disabled={busy}
              >
                Use the demo account
              </Btn>
            </div>
          )}

          {/* advanced: raw API token */}
          <div className="mt-6 border-t border-edge pt-4">
            <button
              onClick={() => setShowToken((v) => !v)}
              className="text-[12px] text-dim transition-colors hover:text-muted"
            >
              {showToken ? "− Hide API token sign-in" : "+ Use an API token instead"}
            </button>
            {showToken && (
              <form
                className="mt-3 flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!token.trim() || busy) return;
                  setBusy(true);
                  setToken(token.trim());
                  void api<OrgInfo>("/api/v1/orgs/me")
                    .then(() => router.replace("/"))
                    .catch((err: unknown) => {
                      setError(
                        err instanceof Error ? err.message : "invalid token",
                      );
                      setBusy(false);
                    });
                }}
              >
                <input
                  className={`${inputCls} font-mono text-xs`}
                  type="password"
                  value={token}
                  onChange={(e) => setTokenInput(e.target.value)}
                  placeholder="dwt_…"
                />
                <Btn disabled={busy}>Go</Btn>
              </form>
            )}
          </div>
        </div>
      </section>
    </main>
  );
}
