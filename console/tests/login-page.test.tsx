// Integration test: the login/register page against a stubbed auth API.
// Covers: mode tabs, register form extras, the login round-trip (token
// storage + redirect), error rendering and the demo seam.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import LoginPage from "@/app/login/page";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: push, push }),
}));

function jsonRes(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function stubApi(routes: Record<string, unknown>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    for (const [suffix, body] of Object.entries(routes)) {
      if (url === suffix || url.startsWith(suffix + "?")) {
        if (typeof body === "function") {
          const out = (body as (init?: RequestInit) => unknown)(init);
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

const AUTH_OK = {
  user: {
    id: "u1",
    email: "dev@example.com",
    name: "Dev",
    created_at: "2026-12-01T10:00:00Z",
    last_login_at: "2026-12-05T10:00:00Z",
  },
  org: {
    id: "o1",
    name: "Dev's workspace",
    slug: "dev",
    plan: "free",
    created_at: "2026-12-01T10:00:00Z",
  },
  api_token: "dwt_freshsessiontoken",
};

beforeEach(() => {
  window.localStorage.clear();
  push.mockClear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Login page", () => {
  it("renders sign-in by default with the demo seam hidden", async () => {
    stubApi({ "/api/demo-token": { available: false } });

    render(<LoginPage />);

    expect(
      await screen.findByRole("button", { name: /^Sign in$/ }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Create an account" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Use the demo account")).toBeNull();
    expect(
      screen.queryByPlaceholderText("Dana Whitfield"),
    ).toBeNull();
  });

  it("switches to the register form with extra fields", async () => {
    stubApi({ "/api/demo-token": { available: false } });
    const user = userEvent.setup();

    render(<LoginPage />);
    await screen.findByText("Sign in to the console");

    await user.click(screen.getByRole("button", { name: "Create an account" }));

    expect(screen.getByPlaceholderText("Dana Whitfield")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Acme Agents")).toBeInTheDocument();
    expect(screen.getByText(/at least 8 characters/i)).toBeInTheDocument();
  });

  it("logs in: POSTs credentials, stores the session token, redirects", async () => {
    const fetchMock = stubApi({
      "/api/demo-token": { available: false },
      "/api/v1/auth/login": AUTH_OK,
    });
    const user = userEvent.setup();

    render(<LoginPage />);
    await screen.findByText("Sign in to the console");

    await user.type(screen.getByPlaceholderText("you@company.com"), "dev@example.com");
    await user.type(screen.getByPlaceholderText("••••••••"), "hunter2secret");
    await user.click(screen.getByRole("button", { name: /^Sign in$/ }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/"));
    expect(window.localStorage.getItem("dw_token")).toBe(
      "dwt_freshsessiontoken",
    );
    const loginCall = fetchMock.mock.calls.find(([url]) =>
      String(url).endsWith("/api/v1/auth/login"),
    );
    expect(loginCall).toBeDefined();
    const body = JSON.parse((loginCall![1] as RequestInit).body as string);
    expect(body).toEqual({ email: "dev@example.com", password: "hunter2secret" });
  });

  it("registers: sends name + org and stores the minted token", async () => {
    const fetchMock = stubApi({
      "/api/demo-token": { available: false },
      "/api/v1/auth/register": AUTH_OK,
    });
    const user = userEvent.setup();

    render(<LoginPage />);
    await screen.findByText("Sign in to the console");
    await user.click(screen.getByRole("button", { name: "Create an account" }));
    await screen.findByText("Create your account");

    await user.type(screen.getByPlaceholderText("Dana Whitfield"), "Dev");
    await user.type(screen.getByPlaceholderText("Acme Agents"), "Acme Agents");
    await user.type(screen.getByPlaceholderText("you@company.com"), "dev@example.com");
    await user.type(screen.getByPlaceholderText("••••••••"), "hunter2secret");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    await waitFor(() => expect(push).toHaveBeenCalledWith("/"));
    expect(window.localStorage.getItem("dw_token")).toBe(
      "dwt_freshsessiontoken",
    );
    const regCall = fetchMock.mock.calls.find(([url]) =>
      String(url).endsWith("/api/v1/auth/register"),
    );
    expect(regCall).toBeDefined();
    const body = JSON.parse((regCall![1] as RequestInit).body as string);
    expect(body).toEqual({
      email: "dev@example.com",
      password: "hunter2secret",
      name: "Dev",
      org_name: "Acme Agents",
    });
  });

  it("shows the API error message on a rejected login", async () => {
    stubApi({
      "/api/demo-token": { available: false },
      "/api/v1/auth/login": () => jsonRes({ error: "invalid email or password" }, 401),
    });
    const user = userEvent.setup();

    render(<LoginPage />);
    await screen.findByText("Sign in to the console");

    await user.type(screen.getByPlaceholderText("you@company.com"), "dev@example.com");
    await user.type(screen.getByPlaceholderText("••••••••"), "wrongpass1");
    await user.click(screen.getByRole("button", { name: /^Sign in$/ }));

    expect(
      await screen.findByText("invalid email or password"),
    ).toBeInTheDocument();
    expect(push).not.toHaveBeenCalled();
  });

  it("offers the seeded demo account when the seam is enabled", async () => {
    stubApi({
      "/api/demo-token": {
        available: true,
        email: "demo@driftwatch.dev",
        password: "driftwatch-demo-2026",
      },
    });

    render(<LoginPage />);

    expect(
      await screen.findByText("Use the demo account"),
    ).toBeInTheDocument();
    expect(screen.getByText("demo@driftwatch.dev")).toBeInTheDocument();
  });
});
