"use client";

import { useCallback, useMemo, useState } from "react";
import { api, useApi } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import type {
  ApproveResult,
  MatrixResponse,
  MatrixSkill,
  SkillRow,
  SuiteCase,
  SuiteRow,
} from "@/lib/types";
import {
  Badge,
  BadgeStateChip,
  Btn,
  Card,
  Empty,
  ErrorNote,
  Modal,
  SkeletonRows,
  Td,
  Th,
} from "@/components/ui";
import { IconCheckCircle, IconPlus, IconRefresh } from "@/components/icons";

interface SkillsPage {
  skills: SkillRow[];
  total: number;
}
interface SuitesPage {
  suites: SuiteRow[];
}
interface SkillDetail extends SkillRow {
  manifest_summary?: string;
  source_type?: string;
}

/** Render a case's expectation object as a readable line. */
function fmtExpected(e: SuiteCase["expected"]): string {
  if (!e) return "";
  if (typeof e === "string") return e;
  const parts: string[] = [];
  const contain = e.must_contain as string[] | undefined;
  const notContain = e.must_not_contain as string[] | undefined;
  const mode = typeof e.mode === "string" ? e.mode : "any";
  if (contain) parts.push(`must contain (${mode}): ${contain.join(" · ")}`);
  if (notContain) parts.push(`must not contain: ${notContain.join(" · ")}`);
  if (parts.length === 0) return JSON.stringify(e);
  return parts.join("; ");
}

export default function SkillsPage() {
  const skills = useApi<SkillsPage>("/api/v1/skills?limit=200", {
    refreshMs: 30000,
  });
  const matrix = useApi<MatrixResponse>("/api/v1/matrix");

  const [busyId, setBusyId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);

  // detail modal state
  const [openId, setOpenId] = useState<string | null>(null);
  const [detail, setDetail] = useState<SkillDetail | null>(null);
  const [suites, setSuites] = useState<SuiteRow[]>([]);
  const [modalLoading, setModalLoading] = useState(false);
  const [reviewSuite, setReviewSuite] = useState<SuiteRow | null>(null);
  const [approving, setApproving] = useState(false);
  const [drafting, setDrafting] = useState(false);

  const matrixBySkill = useMemo(() => {
    const map = new Map<string, MatrixSkill>();
    for (const s of matrix.data?.skills ?? []) map.set(s.skill_id, s);
    return map;
  }, [matrix.data]);

  const rows = useMemo(() => skills.data?.skills ?? [], [skills.data]);
  const activeCount = rows.filter((s) => s.active).length;
  const baselined = rows.filter((s) => matrixBySkill.get(s.id)?.has_baseline).length;

  const openDetail = useCallback(async (id: string) => {
    setOpenId(id);
    setDetail(null);
    setSuites([]);
    setReviewSuite(null);
    setModalLoading(true);
    try {
      const [d, su] = await Promise.all([
        api<SkillDetail>(`/api/v1/skills/${id}`),
        api<SuitesPage>(`/api/v1/skills/${id}/suites`),
      ]);
      setDetail(d);
      setSuites(su.suites ?? []);
    } catch (e) {
      setPageError(e instanceof Error ? e.message : "failed to load skill");
    } finally {
      setModalLoading(false);
    }
  }, []);

  const closeModal = useCallback(() => {
    setOpenId(null);
    setReviewSuite(null);
  }, []);

  const openReview = useCallback(async (su: SuiteRow) => {
    setReviewSuite(su); // show shell immediately
    try {
      const full = await api<SuiteRow>(`/api/v1/suites/${su.id}`);
      setReviewSuite(full); // with cases
    } catch (e) {
      setPageError(e instanceof Error ? e.message : "failed to load cases");
    }
  }, []);

  async function toggleActive(skill: SkillRow) {
    setBusyId(skill.id);
    setNotice(null);
    setPageError(null);
    try {
      await api(`/api/v1/skills/${skill.id}`, {
        method: "PATCH",
        json: { active: !skill.active },
      });
      setNotice(`skill ${skill.active ? "deactivated" : "activated"}`);
      skills.refresh();
      matrix.refresh();
    } catch (e) {
      setPageError(e instanceof Error ? e.message : "update failed");
    } finally {
      setBusyId(null);
    }
  }

  async function draftSuite(skillId: string) {
    setDrafting(true);
    setNotice(null);
    setPageError(null);
    try {
      const suite = await api<SuiteRow>(`/api/v1/skills/${skillId}/suite`, {
        method: "POST",
      });
      setNotice(`draft suite v${suite.version} created — review and approve`);
      const full = await api<SuiteRow>(`/api/v1/suites/${suite.id}`);
      setReviewSuite(full);
      const su = await api<SuitesPage>(`/api/v1/skills/${skillId}/suites`);
      setSuites(su.suites ?? []);
    } catch (e) {
      setPageError(e instanceof Error ? e.message : "draft failed");
    } finally {
      setDrafting(false);
    }
  }

  async function approveSuite(suite: SuiteRow) {
    setApproving(true);
    try {
      const result = await api<ApproveResult>(
        `/api/v1/suites/${suite.id}/approve`,
        { json: { approved_by: "console" } },
      );
      setNotice(
        `suite v${suite.version} approved — baseline run queued (${result.baseline_run.id.slice(0, 8)}…)`,
      );
      setReviewSuite(null);
      const su = await api<SuitesPage>(`/api/v1/skills/${suite.skill_id}/suites`);
      setSuites(su.suites ?? []);
      skills.refresh();
      matrix.refresh();
    } catch (e) {
      setPageError(e instanceof Error ? e.message : "approve failed");
    } finally {
      setApproving(false);
    }
  }

  const openSkill = rows.find((s) => s.id === openId) ?? null;
  const pendingDrafts = useMemo(
    () => rows.filter((s) => !matrixBySkill.get(s.id)?.has_baseline).length,
    [rows, matrixBySkill],
  );

  return (
    <div className="space-y-5">
      {(pageError || skills.error) && (
        <ErrorNote message={pageError ?? skills.error ?? ""} />
      )}
      {notice && (
        <div className="flex items-start gap-2.5 rounded-lg border border-good/25 bg-goodbg px-3.5 py-3 text-[13px] text-good">
          <IconCheckCircle size={16} className="mt-px shrink-0" />
          <span className="leading-snug">{notice}</span>
        </div>
      )}

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <MiniStat label="Ingested" value={rows.length} />
        <MiniStat label="Active" value={activeCount} />
        <MiniStat label="With baselines" value={baselined} tone="text-good" />
        <MiniStat
          label="Awaiting approval"
          value={pendingDrafts}
          tone={pendingDrafts > 0 ? "text-warn" : undefined}
        />
      </div>

      <Card
        title={`Skills (${rows.length})`}
        right={
          <span className="text-[11px] text-dim">
            click a row for suites &amp; approval
          </span>
        }
        pad={false}
      >
        {skills.loading && rows.length === 0 ? (
          <SkeletonRows rows={5} cols={5} />
        ) : rows.length === 0 ? (
          <Empty
            title="No skills ingested yet"
            hint="POST /api/v1/skills/ingest with owner/repo@ref, or connect a repo from the CLI."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <Th>Skill</Th>
                  <Th>Source</Th>
                  <Th>Status</Th>
                  <Th>Baseline</Th>
                  <Th>Models</Th>
                  <Th className="text-right">Actions</Th>
                </tr>
              </thead>
              <tbody>
                {rows.map((s) => {
                  const m = matrixBySkill.get(s.id);
                  const worst = m?.models.find((x) => x.verdict === "major")
                    ? "major"
                    : m?.models.find((x) => x.verdict === "minor")
                      ? "minor"
                      : "none";
                  return (
                    <tr
                      key={s.id}
                      className={`cursor-pointer transition-colors hover:bg-panel2 ${openId === s.id ? "bg-panel2" : ""}`}
                      onClick={() => openDetail(s.id)}
                    >
                      <Td className="font-medium">
                        {s.name}
                        {s.has_evals && (
                          <Badge tone="accent" className="ml-2">
                            evals
                          </Badge>
                        )}
                      </Td>
                      <Td>
                        <span className="font-mono text-[11px] text-muted">
                          {s.source_ref}
                        </span>
                      </Td>
                      <Td>
                        {s.active ? (
                          <Badge tone="good">active</Badge>
                        ) : (
                          <Badge tone="dim">inactive</Badge>
                        )}
                      </Td>
                      <Td>
                        {m?.has_baseline ? (
                          worst === "major" ? (
                            <Badge tone="bad">major drift</Badge>
                          ) : worst === "minor" ? (
                            <Badge tone="warn">minor drift</Badge>
                          ) : (
                            <Badge tone="good">healthy</Badge>
                          )
                        ) : (
                          <Badge tone="warn">no baseline</Badge>
                        )}
                      </Td>
                      <Td>
                        <div className="flex flex-wrap gap-1">
                          {(m?.models ?? []).slice(0, 4).map((x) => (
                            <span
                              key={x.model_id}
                              title={`${x.model_id}: ${x.verdict}`}
                            >
                              <BadgeStateChip state={x.badge} />
                            </span>
                          ))}
                          {(m?.models.length ?? 0) > 4 && (
                            <Badge tone="dim">+{m!.models.length - 4}</Badge>
                          )}
                        </div>
                      </Td>
                      <Td
                        className="text-right"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <Btn
                          size="sm"
                          onClick={() => toggleActive(s)}
                          disabled={busyId === s.id}
                        >
                          {busyId === s.id ? (
                            <IconRefresh size={13} className="dw-spin" />
                          ) : s.active ? (
                            "Deactivate"
                          ) : (
                            "Activate"
                          )}
                        </Btn>
                      </Td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* ------------------------------------------------ detail modal */}
      {openId && !reviewSuite && (
        <Modal
          title={
            <>
              {openSkill?.name ?? "skill"}{" "}
              <span className="ml-2 font-mono text-[11px] font-normal text-dim">
                {openId.slice(0, 8)}…
              </span>
            </>
          }
          onClose={closeModal}
          wide
        >
          {modalLoading ? (
            <SkeletonRows rows={4} cols={3} />
          ) : (
            <div className="space-y-5">
              <p className="text-[13px] leading-relaxed text-muted">
                {detail?.manifest_summary || "No manifest summary."}
              </p>
              <div className="grid grid-cols-2 gap-2.5 text-xs text-dim">
                <p>
                  source: <span className="font-mono">{detail?.source_ref}</span>
                </p>
                <p>
                  path: <span className="font-mono">{detail?.path}</span>
                </p>
                <p>ingested: {detail ? fmtDate(detail.created_at) : "—"}</p>
                <p>status: {detail?.active ? "active" : "inactive"}</p>
              </div>

              <div className="flex flex-wrap items-center gap-2 border-t border-edge pt-4">
                <Btn
                  variant="primary"
                  size="sm"
                  onClick={() => draftSuite(openId)}
                  disabled={drafting}
                >
                  {drafting ? (
                    <IconRefresh size={13} className="dw-spin" />
                  ) : (
                    <IconPlus size={13} />
                  )}
                  {drafting ? "Drafting…" : "Draft new suite"}
                </Btn>
                <span className="text-xs text-dim">
                  generates ~8 test cases from the skill body for human review
                </span>
              </div>

              <div>
                <p className="mb-2 text-[11px] font-semibold tracking-[0.06em] text-dim uppercase">
                  Suites ({suites.length})
                </p>
                {suites.length === 0 ? (
                  <Empty
                    title="No suites yet"
                    hint="draft one above to start the approval flow"
                  />
                ) : (
                  <ul className="divide-y divide-edge rounded-lg border border-edge">
                    {suites.map((su) => (
                      <li
                        key={su.id}
                        className="flex flex-wrap items-center gap-3 px-3 py-2.5"
                      >
                        <Badge
                          tone={
                            su.status === "approved"
                              ? "good"
                              : su.status === "draft"
                                ? "warn"
                                : "dim"
                          }
                        >
                          {su.status}
                        </Badge>
                        <span className="text-sm">v{su.version}</span>
                        <span className="text-xs text-muted">
                          {su.case_count} cases
                        </span>
                        <span className="text-xs text-dim">
                          {su.approved_at
                            ? `approved ${fmtDate(su.approved_at)}`
                            : `created ${fmtDate(su.created_at)}`}
                        </span>
                        <span className="flex-1" />
                        <Btn size="sm" onClick={() => openReview(su)}>
                          Review
                        </Btn>
                        {su.status === "draft" && (
                          <Btn
                            variant="primary"
                            size="sm"
                            onClick={() => approveSuite(su)}
                            disabled={approving}
                          >
                            {approving ? "Approving…" : "Approve"}
                          </Btn>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </Modal>
      )}

      {/* ------------------------------------------------ case review */}
      {reviewSuite && (
        <Modal
          title={`Suite v${reviewSuite.version} — ${reviewSuite.case_count} cases`}
          onClose={() => setReviewSuite(null)}
          wide
          footer={
            reviewSuite.status === "draft" ? (
              <>
                <Btn size="sm" onClick={() => setReviewSuite(null)}>
                  Cancel
                </Btn>
                <Btn
                  variant="primary"
                  size="sm"
                  onClick={() => approveSuite(reviewSuite)}
                  disabled={approving}
                >
                  {approving ? "Approving…" : "Approve & queue baseline"}
                </Btn>
              </>
            ) : undefined
          }
        >
          <p className="mb-4 text-xs leading-relaxed text-dim">
            A human approves this baseline before it ever gates anything — the
            CI principle applied to agent skills.
          </p>
          <div className="max-h-[52vh] space-y-3 overflow-y-auto pr-1">
            {(reviewSuite.cases ?? []).length === 0 ? (
              <SkeletonRows rows={3} cols={2} />
            ) : (
              (reviewSuite.cases ?? []).map((c, i) => (
                <div
                  key={c.id ?? `case-${i + 1}`}
                  className="rounded-lg border border-edge bg-panel2/50 p-3"
                >
                  <p className="font-mono text-[11px] text-dim">
                    {c.id ?? `case-${i + 1}`}
                    {c.weight !== undefined && ` · weight ${c.weight}`}
                    {c.judged && " · judged"}
                  </p>
                  <p className="mt-1 text-[13px] text-ink">{c.prompt}</p>
                  {c.expected && (
                    <p className="mt-1 text-xs text-muted">
                      expect: {fmtExpected(c.expected)}
                    </p>
                  )}
                </div>
              ))
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}

function MiniStat({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone?: string;
}) {
  return (
    <div className="rounded-xl border border-edge bg-panel px-4 py-3">
      <p className="text-[11px] font-semibold tracking-[0.06em] text-dim uppercase">
        {label}
      </p>
      <p className={`mt-1 text-[22px] leading-7 font-semibold tnum ${tone ?? "text-ink"}`}>
        {value}
      </p>
    </div>
  );
}
