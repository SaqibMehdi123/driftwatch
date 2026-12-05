"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export const TOKEN_KEY = "dw_token";
export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  window.localStorage.setItem(TOKEN_KEY, token.trim());
}

export function clearToken(): void {
  window.localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function safeParse(text: string): { error?: string } & Record<string, unknown> {
  try {
    return JSON.parse(text);
  } catch {
    return { error: text.slice(0, 300) };
  }
}

/** Authenticated fetch against the same-origin API proxy. */
export async function api<T>(
  path: string,
  opts: { method?: string; json?: unknown } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let body: string | undefined;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  }
  const method = opts.method ?? (opts.json !== undefined ? "POST" : "GET");
  const hadToken = !!token;
  const res = await fetch(path, { method, headers, body, cache: "no-store" });
  if (
    res.status === 401 &&
    hadToken && // 401 on unauthenticated calls (login/register) is a real error
    typeof window !== "undefined" &&
    !window.location.pathname.startsWith("/login")
  ) {
    clearToken();
    // Non-React module: a hard redirect is the correct global fallback here.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.href = "/login";
    throw new ApiError("session expired", 401);
  }
  const text = await res.text();
  const data = text ? safeParse(text) : ({} as Record<string, unknown>);
  if (!res.ok) {
    throw new ApiError(
      typeof data.error === "string" ? data.error : res.statusText,
      res.status,
    );
  }
  return data as T;
}

export interface UseApiResult<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  refresh: () => void;
}

/** Data hook: fetch on mount/path change, optional polling, manual refresh. */
export function useApi<T>(
  path: string | null,
  opts: { refreshMs?: number } = {},
): UseApiResult<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(!!path);
  const [tick, setTick] = useState(0);
  const hasData = useRef(false);

  useEffect(() => {
    if (!path) return;
    let alive = true;
    if (!hasData.current) setLoading(true);
    api<T>(path)
      .then((d) => {
        if (!alive) return;
        hasData.current = true;
        setData(d);
        setError(null);
      })
      .catch((e: unknown) => {
        if (!alive) return;
        setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [path, tick]);

  useEffect(() => {
    if (!path || !opts.refreshMs) return;
    const handle = setInterval(() => setTick((t) => t + 1), opts.refreshMs);
    return () => clearInterval(handle);
  }, [path, opts.refreshMs]);

  const refresh = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, refresh };
}

/** Authenticated fetch returning raw text (e.g. badge SVG). */
export async function apiText(path: string): Promise<string> {
  const token = getToken();
  const res = await fetch(path, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    cache: "no-store",
  });
  if (!res.ok) throw new ApiError(res.statusText, res.status);
  return res.text();
}

const BOOT_NOW = Date.now();

/**
 * A periodically-updating clock, so components never call Date.now()
 * during render (keeps renders pure for the React compiler).
 */
export function useNow(intervalMs = 15000): number {
  const [now, setNow] = useState(BOOT_NOW);
  useEffect(() => {
    const handle = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(handle);
  }, [intervalMs]);
  return now;
}
