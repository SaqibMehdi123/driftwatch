// Unit tests for the pure formatting helpers (lib/format.ts).
import { describe, expect, it } from "vitest";
import {
  deltaText,
  fmtDate,
  pct,
  relTime,
  runDuration,
  shortId,
} from "@/lib/format";

describe("relTime", () => {
  it("returns em dash for null/undefined", () => {
    expect(relTime(null)).toBe("—");
    expect(relTime(undefined)).toBe("—");
  });

  it("returns just now under 45s ago", () => {
    expect(relTime(Math.floor(Date.now() / 1000) - 10)).toBe("just now");
  });

  it("formats minutes, hours, days and months ago", () => {
    const s = Math.floor(Date.now() / 1000);
    expect(relTime(s - 5 * 60)).toBe("5m ago");
    expect(relTime(s - 3 * 3600)).toBe("3h ago");
    expect(relTime(s - 2 * 86400)).toBe("2d ago");
    expect(relTime(s - 40 * 86400)).toBe("1mo ago");
  });

  it("formats future timestamps with in-", () => {
    expect(relTime(Math.floor(Date.now() / 1000) + 10 * 60)).toBe("in 10m");
  });

  it("accepts ISO strings", () => {
    expect(relTime(new Date(Date.now() - 10_000).toISOString())).toBe(
      "just now",
    );
  });
});

describe("fmtDate", () => {
  it("returns em dash for null/undefined/invalid", () => {
    expect(fmtDate(null)).toBe("—");
    expect(fmtDate(undefined)).toBe("—");
    expect(fmtDate("not-a-date")).toBe("—");
  });

  it("parses ISO strings and unix seconds", () => {
    expect(fmtDate("2026-12-05T10:00:00Z")).toMatch(/Dec/);
    expect(fmtDate(Math.floor(Date.now() / 1000))).toMatch(/Dec|Jan/);
  });
});

describe("runDuration", () => {
  it("returns em dash when unfinished", () => {
    expect(runDuration(null, null)).toBe("—");
    expect(runDuration("2026-12-05T10:00:00Z", null)).toBe("—");
  });

  it("formats ms and seconds", () => {
    expect(
      runDuration("2026-12-05T10:00:00Z", "2026-12-05T10:00:00.900Z"),
    ).toBe("900ms");
    expect(
      runDuration("2026-12-05T10:00:00Z", "2026-12-05T10:00:02.500Z"),
    ).toBe("2.5s");
  });

  it("returns em dash for negative durations", () => {
    expect(
      runDuration("2026-12-05T10:00:10Z", "2026-12-05T10:00:00Z"),
    ).toBe("—");
  });
});

describe("shortId / pct / deltaText", () => {
  it("truncates ids with ellipsis", () => {
    expect(shortId("abcdefghijklmnop")).toBe("abcdefgh…");
    expect(shortId("")).toBe("—");
  });

  it("formats percentages", () => {
    expect(pct(99.6)).toBe("100%");
    expect(pct(87.4)).toBe("87%");
    expect(pct(null)).toBe("—");
  });

  it("formats deltas with explicit sign", () => {
    expect(deltaText(1.23)).toBe("+1.2");
    expect(deltaText(-4.56)).toBe("-4.6");
    expect(deltaText(0)).toBe("0");
    expect(deltaText(null)).toBe("—");
  });
});
