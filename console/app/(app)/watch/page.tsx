"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { getToken, useApi, useNow } from "@/lib/api";
import { fmtDate, relTime } from "@/lib/format";
import type { ReleaseRow, TriggerRow } from "@/lib/types";
import {
  Badge,
  Btn,
  Card,
  Empty,
  ErrorNote,
  Field,
  SkeletonRows,
  Td,
  Th,
  inputCls,
  toast,
} from "@/components/ui";

interface SimulateResult {
  polled: number;
  new_releases: number;
  triggers: number;
  jobs: number;
  orgs: number;
}

export default function WatchPage() {
  const releases = useApi<{ releases: ReleaseRow[] }>(
    "/api/v1/watch/releases?limit=50",
    { refreshMs: 15000 },
  );
  const triggers = useApi<{ triggers: TriggerRow[] }>(
    "/api/v1/watch/triggers",
    { refreshMs: 10000 },
  );

  const [provider, setProvider] = useState("anthropic");
  const [modelId, setModelId] = useState("");
  const [version, setVersion] = useState("");
  const [slaHours, setSlaHours] = useState("48");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SimulateResult | null>(null);
  const now = useNow(10000);

  const releaseById = useMemo(() => {
    const map = new Map<string, ReleaseRow>();
    for (const r of releases.data?.releases ?? []) map.set(r.id, r);
    return map;
  }, [releases.data]);

  const openWindows = useMemo(
    () =>
      (triggers.data?.triggers ?? []).filter(
        (t) => Date.parse(t.sla_due_at) > now,
      ),
    [triggers.data, now],
  );

  async function simulate() {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const token = getToken();
      const res = await fetch("/api/simulate-release", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          ...(token ? { authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          provider,
          model_id: modelId.trim(),
          version: version.trim() || new Date().toISOString().slice(0, 10),
          sla_hours: slaHours ? Number(slaHours) : undefined,
        }),
      });
      const data = (await res.json()) as SimulateResult & { error?: string };
      if (!res.ok) throw new Error(data.error ?? "simulate failed");
      setResult(data);
      toast(
        "good",
        `Release processed: ${data.new_releases} new release · ${data.triggers} SLA trigger · ${data.jobs} re-runs queued.`,
      );
      releases.refresh();
      triggers.refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "simulate failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      {error && <ErrorNote message={error} />}

      <div className="grid gap-5 xl:grid-cols-3">
        <Card
          title="Simulate a model release"
          className="xl:col-span-1"
          right={<Badge tone="accent">admin</Badge>}
        >
          <p className="mb-4 text-xs leading-relaxed text-dim">
            Injects a release through the real M4 pipeline: triggers SLA
            windows, fans out re-runs for every active skill, and the worker
            produces verdicts + signed reports within seconds. In this demo
            environment <code className="font-mono text-warn">claude-4-7</code>{" "}
            is the degraded model — releasing it produces major drift.
          </p>
          <div className="space-y-3">
            <Field label="Provider">
              <select
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
                className={inputCls}
              >
                <option value="anthropic">anthropic</option>
                <option value="openai">openai</option>
              </select>
            </Field>
            <Field label="Model id">
              <input
                value={modelId}
                onChange={(e) => setModelId(e.target.value)}
                placeholder="claude-4-7"
                className={`${inputCls} font-mono`}
              />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Version">
                <input
                  value={version}
                  onChange={(e) => setVersion(e.target.value)}
                  placeholder="2026-12-05"
                  className={`${inputCls} font-mono`}
                />
              </Field>
              <Field label="SLA hours">
                <input
                  value={slaHours}
                  onChange={(e) => setSlaHours(e.target.value)}
                  className={inputCls}
                />
              </Field>
            </div>
            <Btn
              variant="primary"
              disabled={busy || !modelId.trim()}
              onClick={() => void simulate()}
              className="w-full"
            >
              {busy ? "Injecting…" : "Inject release"}
            </Btn>
            {result && (
              <div className="flex flex-wrap items-start gap-x-1 rounded-lg border border-good/25 bg-goodbg px-3 py-2.5 text-xs leading-relaxed text-good">
                Release processed: {result.new_releases} new release ·{" "}
                {result.triggers} SLA trigger · {result.jobs} re-runs queued.
                <Link href="/runs" className="ml-1 font-medium underline">
                  Watch the runs →
                </Link>
              </div>
            )}
          </div>
        </Card>

        <Card
          title={`Model releases (${releases.data?.releases.length ?? 0})`}
          className="xl:col-span-2"
          right={
            <span className="text-[11px] text-dim">feed polled by M4</span>
          }
          pad={false}
        >
          {releases.loading && !releases.data ? (
            <SkeletonRows rows={5} cols={4} />
          ) : (releases.data?.releases ?? []).length === 0 ? (
            <Empty title="No releases observed yet" />
          ) : (
            <ul className="divide-y divide-edge/70">
              {(releases.data?.releases ?? []).map((r) => (
                <li
                  key={r.id}
                  className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-panel2"
                >
                  <Badge tone="dim">{r.provider}</Badge>
                  <span className="font-mono text-[13px]">{r.model_id}</span>
                  <span className="font-mono text-xs text-dim">{r.version}</span>
                  <span className="ml-auto text-xs text-dim">
                    {fmtDate(r.released_at)} · {relTime(r.released_at)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card
        title={`SLA triggers (${triggers.data?.triggers.length ?? 0})`}
        right={
          openWindows.length > 0 ? (
            <Badge tone="warn">
              {openWindows.length} open window
              {openWindows.length === 1 ? "" : "s"}
            </Badge>
          ) : undefined
        }
        pad={false}
      >
        {triggers.loading && !triggers.data ? (
          <SkeletonRows rows={3} cols={5} />
        ) : (triggers.data?.triggers ?? []).length === 0 ? (
          <Empty title="No SLA triggers yet" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <Th>Release</Th>
                  <Th>Status</Th>
                  <Th>SLA due</Th>
                  <Th>Window</Th>
                  <Th>Fired</Th>
                </tr>
              </thead>
              <tbody>
                {(triggers.data?.triggers ?? []).map((t) => {
                  const rel = releaseById.get(t.model_release_id);
                  const open = Date.parse(t.sla_due_at) > now;
                  return (
                    <tr key={t.id} className="transition-colors hover:bg-panel2">
                      <Td>
                        {rel ? (
                          <span className="font-mono text-xs">
                            {rel.provider}/{rel.model_id}
                            <span className="text-dim"> @{rel.version}</span>
                          </span>
                        ) : (
                          <span className="text-xs text-dim">unknown release</span>
                        )}
                      </Td>
                      <Td>
                        {t.status === "breached" ? (
                          <Badge tone="bad">breached</Badge>
                        ) : t.status === "fired" ? (
                          <Badge tone={open ? "warn" : "accent"}>fired</Badge>
                        ) : (
                          <Badge tone="dim">{t.status}</Badge>
                        )}
                      </Td>
                      <Td>
                        <span className="text-xs text-muted">
                          {fmtDate(t.sla_due_at)}
                        </span>
                      </Td>
                      <Td>
                        <span
                          className={`text-xs font-semibold ${open ? "text-warn" : "text-dim"}`}
                        >
                          {open ? relTime(t.sla_due_at) : "closed"}
                        </span>
                      </Td>
                      <Td>
                        <span className="text-xs text-dim">
                          {t.fired_at ? relTime(t.fired_at) : "—"}
                        </span>
                      </Td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
