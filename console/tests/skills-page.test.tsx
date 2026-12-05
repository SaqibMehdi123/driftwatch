// Integration test: the Skills page workflow against a stubbed /api/v1.
// Covers: list + matrix rendering, detail modal, case review and the
// draft -> approve -> refresh loop, using the real API client.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import SkillsPage from "@/app/(app)/skills/page";

const SKILL = {
  id: "skill-1",
  name: "monthly-close",
  path: "skills/monthly-close/SKILL.md",
  source_ref: "acme/agent-skills@main",
  active: true,
  created_at: "2026-11-10T10:00:00Z",
  updated_at: "2026-11-10T10:00:00Z",
  has_evals: false,
  manifest_summary: "Runs the accounting monthly close.",
  source_type: "github",
};

const SUITE = {
  id: "suite-1",
  skill_id: "skill-1",
  version: 2,
  status: "draft",
  created_at: "2026-12-04T09:00:00Z",
  approved_at: null,
  case_count: 1,
  cases: [
    {
      id: "case-1",
      prompt: "What does this skill do?",
      expected: { must_contain: ["monthly-close"], mode: "any" },
      weight: 1.0,
    },
  ],
};

const MATRIX = {
  skills: [
    {
      skill_id: "skill-1",
      skill_name: "monthly-close",
      has_baseline: false,
      baseline_dimensions: {},
      models: [
        {
          model_id: "claude-4-6",
          verdict: "none",
          badge: "pass",
          run_id: "run-1",
          checked_at: 1796400000,
          drop_points: null,
        },
      ],
    },
  ],
};

function jsonRes(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function stubApi(routes: Record<string, unknown>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    for (const [suffix, body] of Object.entries(routes)) {
      if (url === suffix || url.startsWith(suffix + "?")) {
        if (typeof body === "function") {
          const out = (body as () => unknown)();
          if (out instanceof Response) return out;
          return jsonRes(out);
        }
        return jsonRes(body);
      }
    }
    return jsonRes({ error: `no stub for ${url}` }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => {
  window.localStorage.clear();
  window.localStorage.setItem("dw_token", "dwt_test");
});

describe("Skills page", () => {
  it("renders the table with matrix-derived health", async () => {
    stubApi({
      "/api/v1/skills": { skills: [SKILL], total: 1 },
      "/api/v1/matrix": MATRIX,
    });

    render(<SkillsPage />);

    expect(await screen.findByText("monthly-close")).toBeInTheDocument();
    expect(screen.getByText("Skills (1)")).toBeInTheDocument();
    // no baseline yet -> warns
    expect(screen.getByText("no baseline")).toBeInTheDocument();
    // model chip from the matrix
    expect(screen.getByTitle("claude-4-6: none")).toBeInTheDocument();
  });

  it("walks the full approval loop: open -> review -> approve", async () => {
    let approved = false;
    const fetchMock = stubApi({
      "/api/v1/skills": () =>
        approved
          ? { skills: [SKILL], total: 1 }
          : { skills: [SKILL], total: 1 },
      "/api/v1/skills/skill-1": SKILL,
      "/api/v1/skills/skill-1/suites": () =>
        approved
          ? { suites: [{ ...SUITE, status: "approved" }] }
          : { suites: [SUITE] },
      "/api/v1/suites/suite-1": SUITE,
      "/api/v1/matrix": MATRIX,
      "/api/v1/suites/suite-1/approve": {
        suite_id: "suite-1",
        status: "approved",
        approved_at: "2026-12-05T09:00:00Z",
        baseline_run: { id: "run-9", status: "queued" },
        next: "baseline run queued",
      },
    });

    const user = userEvent.setup();
    render(<SkillsPage />);

    // open the detail modal
    await user.click(await screen.findByText("monthly-close"));
    expect(await screen.findByText(/Runs the accounting monthly close/)).toBeInTheDocument();
    expect(await screen.findByText("Draft new suite")).toBeInTheDocument();

    // the pending draft is listed with a Review button
    await user.click(screen.getByRole("button", { name: "Review" }));

    // case body + expectation rendered readably
    expect(screen.getByText("What does this skill do?")).toBeInTheDocument();
    expect(
      screen.getByText(/must contain \(any\): monthly-close/),
    ).toBeInTheDocument();

    // approve -> POST with approved_by, then the suite list refreshes
    await user.click(
      screen.getByRole("button", { name: /Approve & queue baseline/ }),
    );
    approved = true; // stub flips like the real backend would

    await waitFor(() => {
      const approveCalls = fetchMock.mock.calls.filter(([url]) =>
        String(url).endsWith("/suites/suite-1/approve"),
      );
      expect(approveCalls).toHaveLength(1);
      const body = (approveCalls[0] as unknown as [string, RequestInit])[1]
        .body;
      expect(body).toBe(JSON.stringify({ approved_by: "console" }));
    });

    // success notice mentions the queued baseline run
    await waitFor(() =>
      expect(
        screen.getByText(/suite v2 approved — baseline run queued/),
      ).toBeInTheDocument(),
    );
  });

  it("shows an error note when the API fails", async () => {
    stubApi({
      "/api/v1/skills": () => jsonRes({ error: "backend down" }, 503),
      "/api/v1/matrix": MATRIX,
    });

    render(<SkillsPage />);
    await waitFor(() =>
      expect(screen.getByText(/backend down/)).toBeInTheDocument(),
    );
  });
});
