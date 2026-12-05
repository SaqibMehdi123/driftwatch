"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo } from "react";
import { useApi } from "@/lib/api";
import { relTime } from "@/lib/format";
import type { ReportListRow, SkillRow } from "@/lib/types";
import {
  BadgeStateChip,
  Card,
  Empty,
  ErrorNote,
  SkeletonRows,
  Td,
  Th,
} from "@/components/ui";

export default function ReportsPage() {
  const router = useRouter();
  const reports = useApi<{ reports: ReportListRow[]; total: number }>(
    "/api/v1/reports?limit=200",
    { refreshMs: 15000 },
  );
  const skills = useApi<{ skills: SkillRow[] }>("/api/v1/skills?limit=200");

  const nameOf = useMemo(() => {
    const map = new Map<string, string>();
    for (const s of skills.data?.skills ?? []) map.set(s.id, s.name);
    return (id: string) => map.get(id) ?? id.slice(0, 10);
  }, [skills.data]);

  return (
    <div className="space-y-5">
      {reports.error && <ErrorNote message={reports.error} />}
      <Card
        title={`Drift reports (${reports.data?.total ?? 0})`}
        right={
          <span className="text-[11px] text-dim">
            every report is HMAC-attested and carries an embeddable badge
          </span>
        }
        pad={false}
      >
        {reports.loading && !reports.data ? (
          <SkeletonRows rows={5} cols={5} />
        ) : (reports.data?.reports ?? []).length === 0 ? (
          <Empty
            title="No reports yet"
            hint="Reports are generated after non-baseline runs"
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <Th>Skill</Th>
                  <Th>Kind</Th>
                  <Th>Badge</Th>
                  <Th>Signature</Th>
                  <Th className="text-right">Created</Th>
                </tr>
              </thead>
              <tbody>
                {(reports.data?.reports ?? []).map((r) => (
                  <tr
                    key={r.id}
                    className="cursor-pointer transition-colors hover:bg-panel2"
                    onClick={() => router.push(`/reports/${r.id}`)}
                  >
                    <Td className="font-medium">
                      <Link
                        href={`/reports/${r.id}`}
                        onClick={(e) => e.stopPropagation()}
                        className="font-medium text-ink hover:text-accent"
                      >
                        {nameOf(r.skill_id)}
                      </Link>
                    </Td>
                    <Td>
                      <span className="text-xs text-muted">{r.kind}</span>
                    </Td>
                    <Td>
                      <BadgeStateChip state={r.badge_state} />
                    </Td>
                    <Td>
                      <span className="font-mono text-[11px] text-dim">
                        {r.signature.slice(0, 16)}…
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
    </div>
  );
}
