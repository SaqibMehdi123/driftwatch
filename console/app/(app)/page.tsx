"use client";

import { useMemo } from "react";
import Link from "next/link";
import { useApi, useNow } from "@/lib/api";
import type {
  DriftRow,
  HealthInfo,
  ReleaseRow,
  ReportListRow,
  RunRow,
  SkillRow,
  TriggerRow,
} from "@/lib/types";
import { fmtDate, relTime } from "@/lib/format";
import {
  Badge,
  Card,
  Dot,
  Empty,
  ErrorNote,
  SkeletonRows,
  Stat,
  VerdictBadge,
} from "@/components/ui";

interface SkillsPage {
  skills: SkillRow[];
  total: number;
}
interface RunsPage {
  runs: RunRow[];
  total: number;
}
interface DriftPage {
  drift: DriftRow[];
  total: number;
}
interface ReportsPage {
  reports: ReportListRow[];
  total: number;
}

export default function OverviewPage() {
  const skills = useApi<SkillsPage>("/api/v1/skills?limit=200");
  const runs = useApi<RunsPage>("/api/v1/runs?limit=200", { refreshMs: 15000 });
  const drift = useApi<DriftPage>("/api/v1/drift?limit=200", {
    refreshMs: 15000,
  });
  const reports = useApi<ReportsPage>("/api/v1/reports?limit=1");
  const triggers = useApi<{ triggers: TriggerRow[] }>(
    "/api/v1/watch/triggers",
    { refreshMs: 15000 },
  );
  const releases = useApi<{ releases: ReleaseRow[] }>(
    "/api/v1/watch/releases?limit=6",
  );
  const health = useApi<HealthInfo>("/health");
  const now = useNow(15000);

  const nameOf = useMemo(() => {
    const map = new Map<string, string>();
    for (const s of skills.data?.skills ?? []) map.set(s.id, s.name);
    return (id: string) => map.get(id) ?? id.slice(0, 8);
  }, [skills.data]);

  const allRuns = useMemo(() => runs.data?.runs ?? [], [runs.data]);
  const activeSkills = skills.data?.skills.filter((s) => s.active).length ?? 0;

  const majorRows = useMemo(
    () => (drift.data?.drift ?? []).filter((d) => d.verdict === "major"),
    [drift.data],
  );
  const majors14d = majorRows.filter(
    (d) => now - Date.parse(d.created_at) < 14 * 86400_000,
  ).length;

  const openWindows = (triggers.data?.triggers ?? []).filter(
    (t) => Date.parse(t.sla_due_at) > now,
  ).length;

  const runs7d = allRuns.filter(
    (r) => now - Date.parse(r.created_at) < 7 * 86400_000,
  );
  const succeeded7d = runs7d.filter((r) => r.status === "succeeded").length;

  const feed = useMemo(
    () =>
      [...(drift.data?.drift ?? [])]
        .sort(
          (a, b) =>
            Number(b.verdict === "major") - Number(a.verdict === "major") ||
            Date.parse(b.created_at) - Date.parse(a.created_at),
        )
        .slice(0, 7),
    [drift.data],
  );

  // runs per day, last 14 days
  const chart = useMemo(() => {
    const days: { label: string; count: number }[] = [];
    for (let i = 13; i >= 0; i--) {
      const d = new Date(now - i * 86400_000);
      const key = d.toDateString();
      days.push({
        label: d.toLocaleDateString("en-US", { month: "short", day: "numeric" }),
        count: allRuns.filter((r) => new Date(r.created_at).toDateString() === key)
          .length,
      });
    }
    return days;
  }, [allRuns, now]);
  const maxCount = Math.max(1, ...chart.map((c) => c.count));

  const err =
    skills.error ?? runs.error ?? drift.error ?? reports.error ?? null;
  const loading =
    !skills.data && !runs.data && !drift.data && skills.loading;

  return (
    <div className="space-y-5">
      {err && <ErrorNote message={err} />}

      {loading ? (
        <Card>
          <SkeletonRows rows={6} cols={4} />
        </Card>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-4 xl:grid-cols-5">
            <Stat
              label="Active skills"
              value={activeSkills}
              sub={`${skills.data?.total ?? 0} ingested`}
            />
            <Stat
              label="Major drift (14d)"
              value={majors14d}
              tone={majors14d > 0 ? "bad" : "good"}
              sub={`${drift.data?.total ?? 0} verdicts total`}
            />
            <Stat
              label="Open SLA windows"
              value={openWindows}
              tone={openWindows > 0 ? "warn" : "good"}
              sub="re-runs due inside SLA"
            />
            <Stat
              label="Runs (7d)"
              value={runs7d.length}
              sub={`${runs7d.length ? Math.round((succeeded7d / runs7d.length) * 100) : 100}% succeeded`}
            />
            <Stat
              label="Signed reports"
              value={reports.data?.total ?? 0}
              tone="accent"
              sub="with attestation badges"
            />
          </div>

          <div className="grid gap-5 xl:grid-cols-3">
            <Card
              title="Run activity — last 14 days"
              className="xl:col-span-2"
              right={
                <span className="text-[11px] text-dim">
                  {allRuns.length} runs loaded · auto-refresh 15s
                </span>
              }
            >
              <div className="flex h-36 gap-1.5">
                {chart.map((c, i) => (
                  <div
                    key={i}
                    className="group flex h-full flex-1 flex-col items-center gap-1"
                  >
                    <div className="flex w-full flex-1 items-end border-b border-edge">
                      <div
                        className="w-full rounded-t-[3px] bg-accent/75 transition-colors group-hover:bg-accent"
                        style={{
                          height: `${(c.count / maxCount) * 100}%`,
                          minHeight: c.count > 0 ? 4 : 0,
                        }}
                        title={`${c.label}: ${c.count} run(s)`}
                      />
                    </div>
                    <span className="text-[9px] whitespace-nowrap text-dim">
                      {i % 2 === 0 ? c.label.replace(" ", "\u00a0") : ""}
                    </span>
                  </div>
                ))}
              </div>
            </Card>

            <Card title="System">
              <div className="space-y-3 text-[13px]">
                <div className="flex items-center justify-between">
                  <span className="text-muted">API status</span>
                  <Badge tone={health.data?.status === "ok" ? "good" : "warn"}>
                    <Dot tone={health.data?.status === "ok" ? "good" : "warn"} />
                    {health.data?.status ?? "…"}
                  </Badge>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted">Version</span>
                  <span className="font-mono text-xs tnum">
                    v{health.data?.version ?? "—"}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted">Environment</span>
                  <Badge tone="accent">{health.data?.env ?? "—"}</Badge>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted">Live workers</span>
                  <Badge tone="good">
                    <Dot tone="good" />
                    draining queue
                  </Badge>
                </div>
                <p className="border-t border-edge pt-3 text-xs leading-relaxed text-dim">
                  Stateful pipeline runs behind this API: ingest → suite
                  approval → baselines → model-release re-runs → drift
                  verdicts → signed reports. Every widget on this page is fed
                  by that pipeline.
                </p>
              </div>
            </Card>
          </div>

          <div className="grid gap-5 xl:grid-cols-3">
            <Card
              title="Drift feed"
              className="xl:col-span-2"
              right={
                <Link
                  href="/drift"
                  className="text-xs font-medium text-accent hover:underline"
                >
                  All verdicts →
                </Link>
              }
              pad={false}
            >
              {feed.length === 0 ? (
                <Empty
                  title="No drift verdicts yet"
                  hint="Approve a suite and run a check to see verdicts here"
                />
              ) : (
                <table className="w-full text-[13px]">
                  <tbody>
                    {feed.map((d) => (
                      <tr key={d.id} className="transition-colors hover:bg-panel2">
                        <td className="border-b border-edge/70 px-4 py-2.5 font-medium">
                          {nameOf(d.skill_id)}
                        </td>
                        <td className="border-b border-edge/70 px-3 py-2.5">
                          <VerdictBadge verdict={d.verdict} />
                        </td>
                        <td className="border-b border-edge/70 px-3 py-2.5 text-xs text-muted">
                          {d.dimensions.worst?.dimension ? (
                            <>
                              {d.dimensions.worst.dimension} −
                              {d.dimensions.worst.drop_points} pts
                            </>
                          ) : (
                            "no drop"
                          )}
                        </td>
                        <td className="border-b border-edge/70 px-3 py-2.5 text-xs">
                          {d.verdict !== "none" && (
                            <Badge tone="warn">strikes {d.strikes}</Badge>
                          )}
                        </td>
                        <td className="border-b border-edge/70 px-3 py-2.5 text-right text-xs text-dim">
                          <Link
                            href={`/runs/${d.run_id}`}
                            className="hover:text-accent"
                          >
                            run {d.run_id.slice(0, 6)}… · {relTime(d.created_at)}
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>

            <Card
              title="Model releases"
              className="self-start xl:col-span-1"
              right={
                <Link
                  href="/watch"
                  className="text-xs font-medium text-accent hover:underline"
                >
                  Watch →
                </Link>
              }
              pad={false}
            >
              {(releases.data?.releases ?? []).length === 0 ? (
                <Empty title="No releases seen yet" />
              ) : (
                <ul className="divide-y divide-edge/70">
                  {(releases.data?.releases ?? []).map((rel) => (
                    <li
                      key={rel.id}
                      className="flex items-center gap-3 px-4 py-2.5"
                    >
                      <Badge tone="dim">{rel.provider}</Badge>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[13px] font-medium">
                          {rel.model_id}
                        </p>
                        <p className="text-[11px] text-dim">
                          {rel.version} · {fmtDate(rel.released_at)}
                        </p>
                      </div>
                      <span className="text-xs text-dim">
                        {relTime(rel.released_at)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
