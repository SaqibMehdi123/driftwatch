"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useApi } from "@/lib/api";
import { relTime } from "@/lib/format";
import type {
  DimensionName,
  DriftRow,
  MatrixResponse,
} from "@/lib/types";
import {
  Badge,
  Card,
  DimensionBar,
  Empty,
  ErrorNote,
  SkeletonRows,
  Td,
  Th,
  VerdictBadge,
} from "@/components/ui";

const DIMENSIONS: DimensionName[] = [
  "correctness",
  "effectiveness",
  "security",
  "discoverability",
  "efficiency",
];

type Tab = "verdicts" | "matrix";

export default function DriftPage() {
  const [tab, setTab] = useState<Tab>("verdicts");
  const [filter, setFilter] = useState<"" | "major" | "minor" | "none">("");

  const drift = useApi<{ drift: DriftRow[]; total: number }>(
    "/api/v1/drift?limit=200",
    { refreshMs: 15000 },
  );
  const matrix = useApi<MatrixResponse>("/api/v1/matrix", {
    refreshMs: 15000,
  });

  const nameOf = useMemo(() => {
    const map = new Map<string, string>();
    for (const s of matrix.data?.skills ?? [])
      map.set(s.skill_id, s.skill_name);
    return (id: string) => map.get(id) ?? id.slice(0, 8);
  }, [matrix.data]);

  const rows = useMemo(
    () =>
      (drift.data?.drift ?? [])
        .filter((d) => !filter || d.verdict === filter)
        .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at)),
    [drift.data, filter],
  );

  const models = useMemo(() => {
    const seen: string[] = [];
    for (const s of matrix.data?.skills ?? [])
      for (const m of s.models)
        if (!seen.includes(m.model_id)) seen.push(m.model_id);
    return seen;
  }, [matrix.data]);

  const counts = useMemo(() => {
    const c = { major: 0, minor: 0, none: 0 };
    for (const d of drift.data?.drift ?? []) c[d.verdict] += 1;
    return c;
  }, [drift.data]);

  return (
    <div className="space-y-5">
      {drift.error && <ErrorNote message={drift.error} />}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex rounded-lg border border-edge bg-panel p-1">
          <button
            onClick={() => setTab("verdicts")}
            className={`rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
              tab === "verdicts"
                ? "bg-accentbg text-accent"
                : "text-muted hover:text-ink"
            }`}
          >
            Verdicts
          </button>
          <button
            onClick={() => setTab("matrix")}
            className={`rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
              tab === "matrix"
                ? "bg-accentbg text-accent"
                : "text-muted hover:text-ink"
            }`}
          >
            Compatibility matrix
          </button>
        </div>

        {tab === "verdicts" && (
          <div className="flex flex-wrap gap-2">
            {(
              [
                ["", "all"],
                ["major", `major (${counts.major})`],
                ["minor", `minor (${counts.minor})`],
                ["none", `no drift (${counts.none})`],
              ] as const
            ).map(([value, label]) => (
              <button
                key={value}
                onClick={() => setFilter(value)}
                className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors ${
                  filter === value
                    ? "bg-accentbg text-accent"
                    : "bg-panel2 text-muted hover:text-ink"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        )}
      </div>

      {tab === "verdicts" ? (
        <Card
          title={`Drift verdicts (${rows.length})`}
          right={
            <span className="text-[11px] text-dim">
              two-strike policy: minors alert on their second consecutive hit
            </span>
          }
          pad={false}
        >
          {drift.loading && !drift.data ? (
            <SkeletonRows rows={6} cols={5} />
          ) : rows.length === 0 ? (
            <Empty title="No verdicts match this filter" />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr>
                    <Th>Skill</Th>
                    <Th>Verdict</Th>
                    <Th>Significant</Th>
                    <Th>Strikes</Th>
                    <Th>Worst drop</Th>
                    <Th>Run</Th>
                    <Th className="text-right">When</Th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((d) => (
                    <DriftRowView
                      key={d.id}
                      d={d}
                      name={nameOf(d.skill_id)}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      ) : (
        <Card
          title="Fleet compatibility matrix"
          right={
            <span className="text-[11px] text-dim">
              latest verdict per skill × model · click a cell for its run
            </span>
          }
          pad={false}
        >
          {matrix.loading && !matrix.data ? (
            <SkeletonRows rows={6} cols={5} />
          ) : (matrix.data?.skills ?? []).length === 0 ? (
            <Empty title="No certified skills yet" />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr>
                    <Th className="sticky left-0 bg-panel">Skill</Th>
                    <Th>Baseline</Th>
                    {models.map((m) => (
                      <Th key={m} className="text-center">
                        {m}
                      </Th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {(matrix.data?.skills ?? []).map((s) => (
                    <tr key={s.skill_id} className="transition-colors hover:bg-panel2">
                      <Td className="sticky left-0 bg-panel font-medium">
                        {s.skill_name}
                      </Td>
                      <Td>
                        {s.has_baseline ? (
                          <Badge tone="accent">claude-4-6</Badge>
                        ) : (
                          <Badge tone="dim">none</Badge>
                        )}
                      </Td>
                      {models.map((m) => {
                        const cell = s.models.find((x) => x.model_id === m);
                        if (!cell)
                          return (
                            <Td key={m} className="text-center text-dim">
                              —
                            </Td>
                          );
                        const tone =
                          cell.badge === "pass"
                            ? "good"
                            : cell.badge === "fail"
                              ? "bad"
                              : "warn";
                        return (
                          <Td key={m} className="text-center">
                            <Link href={`/runs/${cell.run_id}`}>
                              <Badge tone={tone} className="whitespace-nowrap">
                                {cell.badge === "pass"
                                  ? "pass"
                                  : cell.badge === "fail"
                                    ? `fail −${cell.drop_points ?? "?"}`
                                    : "warn"}
                              </Badge>
                            </Link>
                          </Td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}

function DriftRowView({ d, name }: { d: DriftRow; name: string }) {
  const [open, setOpen] = useState(false);
  const worst = d.dimensions.worst;
  return (
    <>
      <tr
        className="cursor-pointer transition-colors hover:bg-panel2"
        onClick={() => setOpen(!open)}
      >
        <Td className="font-medium">{name}</Td>
        <Td>
          <VerdictBadge verdict={d.verdict} />
        </Td>
        <Td>
          {d.significant ? (
            <Badge tone="bad">yes</Badge>
          ) : (
            <Badge tone="dim">no</Badge>
          )}
        </Td>
        <Td>
          {d.verdict !== "none" ? (
            <span className="text-xs font-semibold text-warn">
              {"▲".repeat(Math.min(3, d.strikes))} {d.strikes}
            </span>
          ) : (
            <span className="text-xs text-dim">—</span>
          )}
        </Td>
        <Td>
          {worst?.dimension ? (
            <span className="text-xs text-muted">
              {worst.dimension}{" "}
              <span className="font-mono text-bad">
                −{worst.drop_points}
              </span>
            </span>
          ) : (
            <span className="text-xs text-dim">no drop</span>
          )}
        </Td>
        <Td>
          <Link
            href={`/runs/${d.run_id}`}
            onClick={(e) => e.stopPropagation()}
            className="font-mono text-[11px] text-accent hover:underline"
          >
            {d.run_id.slice(0, 8)}…
          </Link>
        </Td>
        <Td className="text-right">
          <span className="text-xs text-dim">{relTime(d.created_at)}</span>
        </Td>
      </tr>
      {open && (
        <tr>
          <td colSpan={7} className="border-b border-edge bg-panel2/50 px-6 py-4">
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {DIMENSIONS.map((dim) => {
                const dd = d.dimensions.deltas?.[dim];
                return (
                  <DimensionBar
                    key={dim}
                    label={dim}
                    baseline={dd?.baseline ?? null}
                    current={dd?.current ?? null}
                  />
                );
              })}
            </div>
            {d.dimensions.stats ? (
              <p className="mt-3 font-mono text-[10px] text-dim">
                {JSON.stringify(d.dimensions.stats)}
              </p>
            ) : null}
          </td>
        </tr>
      )}
    </>
  );
}
