"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useApi } from "@/lib/api";
import { relTime, runDuration } from "@/lib/format";
import type { RunRow, SkillRow } from "@/lib/types";
import {
  Badge,
  Card,
  Empty,
  ErrorNote,
  KindPill,
  SkeletonRows,
  StatusPill,
  Td,
  Th,
} from "@/components/ui";

const STATUSES = ["", "queued", "running", "succeeded", "failed"];
const KINDS = ["", "baseline", "manual", "update", "canary", "pr_check"];

export default function RunsPage() {
  const router = useRouter();
  const [status, setStatus] = useState("");
  const [kind, setKind] = useState("");
  const [auto, setAuto] = useState(true);

  const query = useMemo(() => {
    const params = new URLSearchParams({ limit: "200" });
    if (status) params.set("status", status);
    if (kind) params.set("kind", kind);
    return `/api/v1/runs?${params.toString()}`;
  }, [status, kind]);

  const runs = useApi<{ runs: RunRow[]; total: number }>(query, {
    refreshMs: auto ? 5000 : undefined,
  });
  const skills = useApi<{ skills: SkillRow[] }>(
    "/api/v1/skills?limit=200",
  );

  const nameOf = useMemo(() => {
    const map = new Map<string, string>();
    for (const s of skills.data?.skills ?? []) map.set(s.id, s.name);
    return (id: string) => map.get(id) ?? id.slice(0, 8);
  }, [skills.data]);

  const live = (runs.data?.runs ?? []).some(
    (r) => r.status === "queued" || r.status === "running",
  );

  return (
    <div className="space-y-5">
      {runs.error && <ErrorNote message={runs.error} />}

      <Card
        title={`Runs (${runs.data?.total ?? 0})`}
        right={
          <label className="flex cursor-pointer items-center gap-2 text-xs text-dim">
            <input
              type="checkbox"
              checked={auto}
              onChange={(e) => setAuto(e.target.checked)}
              className="h-3.5 w-3.5 accent-accent"
            />
            auto-refresh 5s
          </label>
        }
        pad={false}
      >
        <div className="flex flex-wrap items-center gap-2 border-b border-edge bg-panel2/40 px-4 py-3">
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            className="h-8 rounded-lg border border-edge2 bg-panel px-2.5 text-xs outline-none focus:border-accent"
          >
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {s === "" ? "all statuses" : s}
              </option>
            ))}
          </select>
          <select
            value={kind}
            onChange={(e) => setKind(e.target.value)}
            className="h-8 rounded-lg border border-edge2 bg-panel px-2.5 text-xs outline-none focus:border-accent"
          >
            {KINDS.map((k) => (
              <option key={k} value={k}>
                {k === "" ? "all kinds" : k}
              </option>
            ))}
          </select>
          {live && (
            <Badge tone="accent">
              <span className="dw-pulse inline-block h-1.5 w-1.5 rounded-full bg-accent" />
              queue active
            </Badge>
          )}
          <span className="ml-auto hidden text-[11px] text-dim sm:inline">
            click a row for per-case results
          </span>
        </div>

        {runs.loading && !runs.data ? (
          <SkeletonRows rows={6} cols={6} />
        ) : (runs.data?.runs ?? []).length === 0 ? (
          <Empty title="No runs match" hint="Try clearing the filters" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <Th>Skill</Th>
                  <Th>Kind</Th>
                  <Th>Model</Th>
                  <Th>Status</Th>
                  <Th>Trigger</Th>
                  <Th>Duration</Th>
                  <Th className="text-right">Created</Th>
                </tr>
              </thead>
              <tbody>
                {(runs.data?.runs ?? []).map((r) => (
                  <tr
                    key={r.id}
                    className="cursor-pointer transition-colors hover:bg-panel2"
                    onClick={() => router.push(`/runs/${r.id}`)}
                  >
                    <Td className="font-medium">{nameOf(r.skill_id)}</Td>
                    <Td>
                      <KindPill kind={r.kind} />
                    </Td>
                    <Td>
                      <span className="font-mono text-xs text-muted">
                        {r.model_id || "—"}
                      </span>
                    </Td>
                    <Td>
                      <StatusPill status={r.status} />
                    </Td>
                    <Td>
                      <span className="text-xs text-dim">{r.trigger}</span>
                    </Td>
                    <Td>
                      <span className="text-xs text-dim">
                        {runDuration(r.started_at, r.finished_at)}
                      </span>
                    </Td>
                    <Td className="text-right">
                      <span className="text-xs text-dim">
                        {relTime(r.created_at)}
                      </span>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <p className="text-xs text-dim">
        Runs execute in the sandboxed eval fabric (Docker/gVisor in
        production); the mock model backend makes this demo deterministic.{" "}
        <Link href="/watch" className="text-accent hover:underline">
          Trigger a release re-run →
        </Link>
      </p>
    </div>
  );
}
