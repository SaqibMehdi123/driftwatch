"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { apiText, useApi } from "@/lib/api";
import { fmtDate, relTime } from "@/lib/format";
import type { DimensionName, ReportDetail } from "@/lib/types";
import {
  Badge,
  Btn,
  Card,
  Empty,
  ErrorNote,
  Spinner,
  VerdictBadge,
} from "@/components/ui";

const DIMENSIONS: DimensionName[] = [
  "correctness",
  "effectiveness",
  "security",
  "discoverability",
  "efficiency",
];

export default function ReportDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params?.id ?? "";
  const report = useApi<ReportDetail>(id ? `/api/v1/reports/${id}` : null);
  const [badgeSvg, setBadgeSvg] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    let alive = true;
    apiText(`/api/v1/reports/${id}/badge.svg`)
      .then((svg) => {
        if (alive) setBadgeSvg(svg);
      })
      .catch(() => {
        if (alive) setBadgeSvg(null);
      });
    return () => {
      alive = false;
    };
  }, [id]);

  const embed = useMemo(() => {
    if (typeof window === "undefined" || !id) return "";
    return `![DriftWatch](${window.location.origin}/api/v1/reports/${id}/badge.svg)`;
  }, [id]);

  async function copy(text: string, key: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(key);
      setTimeout(() => setCopied(null), 1500);
    } catch {
      setCopied(null);
    }
  }

  if (report.error) return <ErrorNote message={report.error} />;
  if (!report.data)
    return (
      <Card>
        <Spinner label="Loading report" />
      </Card>
    );

  const r = report.data;
  const p = r.payload;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <Link href="/reports" className="text-xs text-dim hover:text-accent">
          ← Reports
        </Link>
        <h2 className="text-base font-semibold">
          Drift report — {p.skill.name}
        </h2>
        <VerdictBadge verdict={p.verdict} />
        {p.significant && <Badge tone="bad">significant</Badge>}
        {p.strikes > 0 && p.verdict !== "none" && (
          <Badge tone="warn">strikes {p.strikes}</Badge>
        )}
      </div>

      <div className="grid gap-5 xl:grid-cols-3">
        <Card title="Attestation" className="xl:col-span-1">
          {badgeSvg ? (
            <div className="flex flex-col items-center gap-3">
              <div
                className="rounded-lg border border-edge bg-panel2 p-4 [&>svg]:block"
                dangerouslySetInnerHTML={{ __html: badgeSvg }}
              />
              <p className="text-[11px] leading-relaxed text-dim">
                Signature verified server-side before serving (HMAC-SHA256).
                Embed it anywhere:
              </p>
              <div className="flex w-full items-center gap-2">
                <code className="w-full truncate rounded-lg border border-edge2 bg-page px-2.5 py-1.5 font-mono text-[10px] text-muted">
                  {embed}
                </code>
                <Btn size="sm" onClick={() => void copy(embed, "embed")}>
                  {copied === "embed" ? "copied" : "copy"}
                </Btn>
              </div>
            </div>
          ) : (
            <Empty title="Badge unavailable" />
          )}
        </Card>

        <Card
          title="Dimension deltas (baseline → current)"
          className="xl:col-span-2"
          right={
            <span className="font-mono text-[11px] text-dim">
              baseline model: {p.baseline.model_id || "—"}
            </span>
          }
        >
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <th className="border-b border-edge px-3 py-2 text-left text-[11px] font-semibold tracking-wide text-dim uppercase">
                    Dimension
                  </th>
                  <th className="border-b border-edge px-3 py-2 text-right text-[11px] font-semibold tracking-wide text-dim uppercase">
                    Baseline
                  </th>
                  <th className="border-b border-edge px-3 py-2 text-right text-[11px] font-semibold tracking-wide text-dim uppercase">
                    Current
                  </th>
                  <th className="border-b border-edge px-3 py-2 text-right text-[11px] font-semibold tracking-wide text-dim uppercase">
                    Delta
                  </th>
                </tr>
              </thead>
              <tbody>
                {DIMENSIONS.map((d) => {
                  const dd = p.dimensions?.[d];
                  const delta = dd?.delta ?? null;
                  const tone =
                    delta === null || delta === 0
                      ? "text-dim"
                      : delta <= -10
                        ? "text-bad font-semibold"
                        : delta < 0
                          ? "text-warn"
                          : "text-good";
                  return (
                    <tr key={d} className="hover:bg-panel2">
                      <td className="border-b border-edge/60 px-3 py-2.5">{d}</td>
                      <td className="border-b border-edge/60 px-3 py-2.5 text-right font-mono text-xs text-muted">
                        {dd?.baseline ?? "—"}
                      </td>
                      <td className="border-b border-edge/60 px-3 py-2.5 text-right font-mono text-xs text-ink">
                        {dd?.current ?? "—"}
                      </td>
                      <td
                        className={`border-b border-edge/60 px-3 py-2.5 text-right font-mono text-xs ${tone}`}
                      >
                        {delta === null
                          ? "—"
                          : delta > 0
                            ? `+${Math.round(delta * 10) / 10}`
                            : Math.round(delta * 10) / 10}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {p.worst?.dimension && (
            <p className="mt-3 text-xs text-muted">
              Worst dimension:{" "}
              <span className="text-bad">
                {p.worst.dimension} (−{p.worst.drop_points} points)
              </span>
            </p>
          )}
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="Run & model">
          <dl className="space-y-2.5 text-sm">
            <Row label="Model">
              <span className="font-mono text-xs">{p.run.model_id || "—"}</span>
            </Row>
            <Row label="Run">
              <Link
                href={`/runs/${r.run_id}`}
                className="font-mono text-xs text-accent hover:underline"
              >
                {r.run_id}
              </Link>
            </Row>
            <Row label="Kind">
              <span className="text-xs text-muted">{p.run.kind}</span>
            </Row>
            <Row label="Trigger">
              <span className="text-xs text-muted">{p.run.trigger}</span>
            </Row>
            <Row label="Generated">
              <span className="text-xs text-muted">
                {fmtDate(r.created_at)} · {relTime(r.created_at)}
              </span>
            </Row>
            <Row label="Signature">
              <button
                onClick={() => void copy(r.signature, "sig")}
                className="max-w-full truncate font-mono text-[10px] text-dim hover:text-accent"
                title="click to copy"
              >
                {copied === "sig" ? "copied!" : r.signature}
              </button>
            </Row>
          </dl>
        </Card>

        <Card
          title={`Failing cases (${p.failing_cases?.length ?? 0})`}
          right={
            p.flake_suspected_count > 0 ? (
              <Badge tone="warn">
                {p.flake_suspected_count} suspected flakes
              </Badge>
            ) : undefined
          }
        >
          {(p.failing_cases ?? []).length === 0 ? (
            <Empty title="All cases passed on this run" />
          ) : (
            <ul className="max-h-64 space-y-2 overflow-y-auto">
              {(p.failing_cases ?? []).map((c) => (
                <li
                  key={c.case_id}
                  className="rounded-lg border border-edge bg-panel2 px-3 py-2"
                >
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[11px] text-bad">
                      {c.case_id}
                    </span>
                    {c.flake_suspected && (
                      <Badge tone="warn">flake suspected</Badge>
                    )}
                  </div>
                  {c.output_excerpt && (
                    <p className="mt-1 truncate text-[11px] text-dim">
                      {c.output_excerpt}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>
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
      <dd className="max-w-[70%] truncate">{children}</dd>
    </div>
  );
}
