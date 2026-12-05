// Component tests for the shared UI kit (components/ui.tsx).
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import {
  BadgeStateChip,
  DimensionBar,
  Empty,
  ErrorNote,
  KindPill,
  StatusPill,
  VerdictBadge,
} from "@/components/ui";

describe("VerdictBadge", () => {
  it("maps verdicts to labels", () => {
    render(<VerdictBadge verdict="major" />);
    expect(screen.getByText("major drift")).toBeInTheDocument();
  });
  it("shows minor drift for minor", () => {
    render(<VerdictBadge verdict="minor" />);
    expect(screen.getByText("minor drift")).toBeInTheDocument();
  });
  it("shows no drift for none", () => {
    render(<VerdictBadge verdict="none" />);
    expect(screen.getByText("no drift")).toBeInTheDocument();
  });
});

describe("StatusPill / KindPill / BadgeStateChip", () => {
  it("renders run statuses", () => {
    const { rerender } = render(<StatusPill status="succeeded" />);
    expect(screen.getByText("succeeded")).toBeInTheDocument();
    rerender(<StatusPill status="failed" />);
    expect(screen.getByText("failed")).toBeInTheDocument();
    rerender(<StatusPill status="running" />);
    expect(screen.getByText("running")).toBeInTheDocument();
    rerender(<StatusPill status="queued" />);
    expect(screen.getByText("queued")).toBeInTheDocument();
  });

  it("renders run kinds", () => {
    render(<KindPill kind="baseline" />);
    expect(screen.getByText("baseline")).toBeInTheDocument();
  });

  it("renders badge states", () => {
    const { rerender } = render(<BadgeStateChip state="pass" />);
    expect(screen.getByText("pass")).toBeInTheDocument();
    rerender(<BadgeStateChip state="fail" />);
    expect(screen.getByText("fail")).toBeInTheDocument();
    rerender(<BadgeStateChip state="warn" />);
    expect(screen.getByText("warn")).toBeInTheDocument();
    rerender(<BadgeStateChip state="unknown" />);
    expect(screen.getByText("unknown")).toBeInTheDocument();
  });
});

describe("DimensionBar", () => {
  it("shows baseline -> current with the raw delta", () => {
    render(
      <DimensionBar label="correctness" baseline={100} current={82.5} />,
    );
    expect(screen.getByText("correctness")).toBeInTheDocument();
    expect(screen.getByText(/100 → 82\.5/)).toBeInTheDocument();
    expect(screen.getByText(/-17\.5/)).toBeInTheDocument();
  });

  it("renders gracefully with null inputs", () => {
    render(
      <DimensionBar label="efficiency" baseline={null} current={null} />,
    );
    expect(screen.getByText(/— → —/)).toBeInTheDocument();
  });
});

describe("Empty / ErrorNote", () => {
  it("renders a hint under the empty title", () => {
    render(<Empty title="No skills" hint="ingest a repo first" />);
    expect(screen.getByText("No skills")).toBeInTheDocument();
    expect(screen.getByText("ingest a repo first")).toBeInTheDocument();
  });

  it("renders error messages", () => {
    render(<ErrorNote message="api unreachable" />);
    expect(screen.getByText("api unreachable")).toBeInTheDocument();
  });
});
