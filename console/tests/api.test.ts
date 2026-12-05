// Unit tests for the browser API client (lib/api.ts) with a stubbed fetch.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, clearToken, getToken, setToken } from "@/lib/api";

const JSON_HEADERS = { "Content-Type": "application/json" };

function jsonRes(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: JSON_HEADERS,
  });
}

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("token storage", () => {
  it("stores, trims and clears the token", () => {
    expect(getToken()).toBeNull();
    setToken("  dwt_abc  ");
    expect(getToken()).toBe("dwt_abc");
    clearToken();
    expect(getToken()).toBeNull();
  });
});

describe("api()", () => {
  it("sends the bearer token and parses JSON", async () => {
    setToken("dwt_tok");
    const fetchMock = vi.fn(async () => jsonRes({ ok: true, value: 7 }));
    vi.stubGlobal("fetch", fetchMock);

    const data = await api<{ ok: boolean; value: number }>("/api/v1/x");
    expect(data).toEqual({ ok: true, value: 7 });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe("/api/v1/x");
    expect((init.headers as Record<string, string>).Authorization).toBe(
      "Bearer dwt_tok",
    );
  });

  it("serializes json bodies as POST by default", async () => {
    const fetchMock = vi.fn(async () => jsonRes({}));
    vi.stubGlobal("fetch", fetchMock);
    await api("/api/v1/y", { json: { a: 1 } });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe("/api/v1/y");
    expect(init.method).toBe("POST");
    expect(init.body).toBe(JSON.stringify({ a: 1 }));
  });

  it("throws ApiError with the server error message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => jsonRes({ error: "bad thing" }, 500)),
    );
    const err = await api("/api/v1/z").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(500);
    expect((err as ApiError).message).toBe("bad thing");
  });

  it("survives non-JSON error bodies", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response("gateway exploded", {
            status: 502,
            headers: JSON_HEADERS,
          }),
      ),
    );
    const err = await api("/api/v1/z").catch((e: unknown) => e);
    expect((err as ApiError).status).toBe(502);
    expect((err as ApiError).message).toContain("gateway exploded");
  });

  it("clears the token and redirects to /login on 401", async () => {
    setToken("dwt_stale");
    // jsdom's location is non-configurable; swap the whole object for the test
    const original = window.location;
    const fake = { href: "http://localhost/", pathname: "/" };
    Reflect.deleteProperty(window, "location");
    Object.defineProperty(window, "location", {
      value: fake,
      writable: true,
      configurable: true,
    });
    vi.stubGlobal("fetch", vi.fn(async () => jsonRes({ error: "no" }, 401)));
    try {
      await expect(api("/api/v1/secure")).rejects.toThrow("session expired");
      expect(getToken()).toBeNull();
      expect(fake.href).toBe("/login");
    } finally {
      Object.defineProperty(window, "location", {
        value: original,
        writable: true,
        configurable: true,
      });
    }
  });
});
