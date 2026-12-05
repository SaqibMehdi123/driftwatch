"use client";

import { useMemo } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useApi } from "@/lib/api";
import { fmtDate, relTime, runDuration } from "@/lib/format";
import type {
  DriftRow,
  RunCase,
  RunDetail,
  SkillRow,
} from "@/lib/types";
import {
  Badge,
  Btn,
  Card,
  Empty,
  ErrorNote,
  KindPill,
  Spinner,
  StatusPill,
  Th,
  VerdictBadge,
} from "@/components/ui";

interface RunCaseResponse {
  run_id: string;
  cases: RunCase[];
}

export default function RunDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params?.id ?? "";
  const live = { refreshMs: 5000 };

  const run = useApi<RunDetail>(id ? `/api/v1/runs/${id}` : null, live);
  const cases = useApi<RunCaseResponse>(id ? `/api/v1/runs/${id}/cases` : null);
  const skills = useApi<{ skills: SkillRow[] }>("/api/v1/skills?limit=200");
  const drift = useApi<{ drift: DriftRow[] }>(
    "/api/v1/drift?limit=200",
    live,
  );

  const nameOf = useMemo(() => {
    const map = new Map<string, string>();
    for (const s of skills.data?.skills ?? []) map.set(s.id, s.name);
    return (sid: string) => map.get(sid) ?? sid.slice(0, 8);
  }, [skills.data]);

  const verdict = useMemo(
    () => (drift.data?.drift ?? []).find((d) => d.run_id === id) ?? null,
    [drift.data, id],
  );

  const dims = run.data?.dimensions ?? null;
  const isLive = run.data?.status === "queued" || run.data?.status === "running";
  const passed = (cases.data?.cases ?? []).filter((c) => c.passed).length;
  const total = cases.data?.cases ?? [];

  if (run.error) return <ErrorNote message={run.error} />;
  if (!run.data)
    return (
      <Card>
        <Spinner label="Loading run" />
      </Card>
    );

  const r = run.data;

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div className="flex flex-wrap items-center gap-3">
          <Link href="/runs" className="text-xs text-dim hover:text-accent">
            ← Runs
          </Link>
          <h2 className="font-mono text-sm">{r.id}</h2>
          <StatusPill status={r.status} />
          {isLive && (
            <span className="text-[11px] text-dim">
              auto-refresh 5s — worker is processing
            </span>
          )}
        </div>
      </div>

      <div className="grid gap-5 xl:grid-cols-3">
        <Card title="Run" className="xl:col-span-1">
          <dl className="space-y-2.5 text-sm">
            <Row label="Skill">
              <span className="font-medium">{nameOf(r.skill_id)}</span>
            </Row>
            <Row label="Kind">
              <KindPill kind={r.kind} />
            </Row>
            <Row label="Model">
              <span className="font-mono text-xs">{r.model_id || "—"}</span>
            </Row>
            <Row label="Trigger">
              <span className="text-xs text-muted">{r.trigger}</span>
            </Row>
            <Row label="Created">
              <span className="text-xs text-muted">
                {fmtDate(r.created_at)} · {relTime(r.created_at)}
              </span>
            </Row>
            <Row label="Duration">
              <span className="text-xs text-muted">
                {runDuration(r.started_at, r.finished_at)}
              </span>
            </Row>
            {r.kind === "baseline" && (
              <Row label="Effect">
                <Badge tone="accent">certifies the baseline</Badge>
              </Row>
            )}
            {verdict && (
              <Row label="Verdict">
                <VerdictBadge verdict={verdict.verdict} />
              </Row>
            )}
          </dl>
        </Card>

        <Card
          title="Dimension scores (with skill)"
          className="xl:col-span-2"
          right={
            total.length > 0 ? (
              <span className="text-[11px] text-dim">
                {passed}/{total.length} cases passed
              </span>
            ) : undefined
          }
        >
          {r.error && (
            <div className="mb-4">
              <ErrorNote message={r.error} />
            </div>
          )}
          {dims && Object.keys(dims).length > 0 ? (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {Object.entries(dims).map(([d, v]) => (
                <div
                  key={d}
                  className="rounded-lg border border-edge bg-panel2 p-3"
                >
                  <p className="text-[11px] font-semibold tracking-wide text-dim uppercase">
                    {d}
                  </p>
                  <p className="mt-1 text-xl font-semibold">{v ?? "—"}</p>
                  <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-page">
                    <div
                      className="h-full rounded-full bg-accent"
                      style={{ width: `${Math.max(0, Math.min(100, Number(v) || 0))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <Empty
              title={isLive ? "Waiting for the worker…" : "No scores recorded"}
              hint={
                isLive
                  ? "this page refreshes automatically"
                  : "the run may have failed before scoring"
              }
            />
          )}
        </Card>
      </div>

      {verdict && (
        <Card
          title="Drift verdict for this run"
          right={
            <Link
              href="/drift"
              className="text-xs text-accent hover:underline"
            >
              All drift →
            </Link>
          }
        >
          <div className="flex flex-wrap items-center gap-3">
            <VerdictBadge verdict={verdict.verdict} />
            <Badge tone={verdict.significant ? "bad" : "dim"}>
              {verdict.significant ? "statistically significant" : "not significant"}
            </Badge>
            {verdict.verdict !== "none" && (
              <Badge tone="warn">strikes {verdict.strikes}</Badge>
            )}
            {verdict.dimensions.worst?.dimension && (
              <span className="text-xs text-muted">
                worst: {verdict.dimensions.worst.dimension} (−
                {verdict.dimensions.worst.drop_points} pts)
              </span>
            )}
          </div>
        </Card>
      )}

      <Card title={`Case results (${total.length})`} pad={false}>
        {cases.loading && !cases.data ? (
          <div className="px-4">
            <Spinner />
          </div>
        ) : total.length === 0 ? (
          <Empty
            title={isLive ? "Cases land here when the run finishes" : "No case results"}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <Th>Case</Th>
                  <Th>With skill</Th>
                  <Th>Without skill</Th>
                  <Th>Duration</Th>
                  <Th>Output excerpt</Th>
                </tr>
              </thead>
              <tbody>
                {total.map((c) => (
                  <tr key={c.case_id} className="hover:bg-panel2">
                    <td className="border-b border-edge/60 px-3 py-2 font-mono text-[11px]">
                      {c.case_id}
                    </td>
                    <td className="border-b border-edge/60 px-3 py-2">
                      {c.passed ? (
                        <Badge tone="good">pass</Badge>
                      ) : (
                        <Badge tone="bad">fail</Badge>
                      )}
                    </td>
                    <td className="border-b border-edge/60 px-3 py-2">
                      {c.passed_without_skill === null ? (
                        <span className="text-xs text-dim">—</span>
                      ) : c.passed_without_skill ? (
                        <Badge tone="warn">passes bare</Badge>
                      ) : (
                        <Badge tone="dim">needs skill</Badge>
                      )}
                    </td>
                    <td className="border-b border-edge/60 px-3 py-2 text-xs text-dim">
                      {c.duration_ms}ms
                    </td>
                    <td className="max-w-md border-b border-edge/60 px-3 py-2">
                      <p className="truncate text-xs text-muted">
                        {c.excerpt || "—"}
                      </p>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="flex gap-2">
        <Link href="/drift">
          <Btn size="sm">Open drift board</Btn>
        </Link>
        <Link href="/reports">
          <Btn size="sm">Open reports</Btn>
        </Link>
      </div>
    </div>
  );
}

function Row({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-center justify-between gap-3">
      <dt className="text-xs text-dim">{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}
