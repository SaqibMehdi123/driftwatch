"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { api, clearToken, useApi } from "@/lib/api";
import type {
  MeInfo,
  SkillRow,
  TokenCreateResult,
  TokenRow,
  WebhookCreateResult,
  WebhookRow,
} from "@/lib/types";
import {
  Badge,
  Btn,
  Card,
  CopyBtn,
  Empty,
  ErrorNote,
  Field,
  SkeletonRows,
  inputCls,
  toast,
} from "@/components/ui";
import {
  IconCheckCircle,
  IconKey,
  IconShield,
  IconTrash,
  IconZap,
} from "@/components/icons";
import { fmtDate, relTime } from "@/lib/format";

const EVENTS = [
  "drift.alert",
  "model_update.detected",
  "sla.breached",
  "report.created",
];

const PLANS: Record<string, { price: string; skills: string; quota: number; sla: string }> = {
  free: { price: "$0", skills: "3 skills", quota: 3, sla: "no SLA" },
  team: { price: "$299/mo", skills: "50 skills", quota: 50, sla: "48h SLA" },
  business: { price: "$799/mo", skills: "250 skills", quota: 250, sla: "24h SLA" },
  enterprise: { price: "$2,500+/mo", skills: "750+ skills", quota: 750, sla: "12h SLA" },
};

export default function SettingsPage() {
  const router = useRouter();
  const me = useApi<MeInfo>("/api/v1/auth/me");
  const skills = useApi<{ skills: SkillRow[]; total: number }>(
    "/api/v1/skills?limit=1",
  );
  const hooks = useApi<{ webhooks: WebhookRow[] }>("/api/v1/webhooks");
  const tokens = useApi<{ tokens: TokenRow[] }>("/api/v1/tokens");

  // webhook form
  const [hookUrl, setHookUrl] = useState("");
  const [hookEvents, setHookEvents] = useState<string[]>([
    "drift.alert",
    "model_update.detected",
  ]);
  const [hookBusy, setHookBusy] = useState(false);
  const [hookSecret, setHookSecret] = useState<string | null>(null);

  // BYOK key form
  const [keyProvider, setKeyProvider] = useState("anthropic");
  const [keyLabel, setKeyLabel] = useState("production");
  const [keyValue, setKeyValue] = useState("");
  const [keyBusy, setKeyBusy] = useState(false);

  // API key form
  const [keyName, setKeyName] = useState("");
  const [keyScope, setKeyScope] = useState("read,write");
  const [tokenBusy, setTokenBusy] = useState(false);
  const [freshKey, setFreshKey] = useState<TokenCreateResult | null>(null);

  useEffect(() => {
    if (freshKey) {
      const t = setTimeout(() => setFreshKey(null), 60_000);
      return () => clearTimeout(t);
    }
  }, [freshKey]);

  const org = me.data?.org ?? null;
  const plan = PLANS[org?.plan ?? "team"] ?? PLANS.team;

  const curl = useMemo(
    () =>
      `curl -H "Authorization: Bearer dwt_…" \\\n  ${typeof window !== "undefined" ? window.location.origin : ""}/api/v1/drift`,
    [],
  );

  async function createWebhook() {
    setHookBusy(true);
    try {
      const created = await api<WebhookCreateResult>("/api/v1/webhooks", {
        json: { url: hookUrl.trim(), events: hookEvents },
      });
      setHookSecret(created.secret);
      setHookUrl("");
      toast("good", "Webhook created — store the signing secret now.");
      hooks.refresh();
    } catch (e) {
      toast("bad", e instanceof Error ? e.message : "failed to create webhook");
    } finally {
      setHookBusy(false);
    }
  }

  async function storeKey() {
    setKeyBusy(true);
    try {
      await api("/api/v1/keys", {
        json: { api_key: keyValue, provider: keyProvider, label: keyLabel },
      });
      toast(
        "good",
        `Key stored for ${keyProvider} (label “${keyLabel}”) — encrypted at rest; never returned by the API again.`,
      );
      setKeyValue("");
    } catch (e) {
      toast("bad", e instanceof Error ? e.message : "failed to store key");
    } finally {
      setKeyBusy(false);
    }
  }

  async function createToken() {
    setTokenBusy(true);
    try {
      const created = await api<TokenCreateResult>("/api/v1/tokens", {
        json: { name: keyName.trim() || "api key", scopes: keyScope },
      });
      setFreshKey(created);
      setKeyName("");
      toast("good", `API key “${created.name}” created — copy it now, it is shown once.`);
      tokens.refresh();
    } catch (e) {
      toast("bad", e instanceof Error ? e.message : "failed to create key");
    } finally {
      setTokenBusy(false);
    }
  }

  async function revokeToken(t: TokenRow) {
    try {
      const res = await api<{ revoked: boolean; was_current: boolean }>(
        `/api/v1/tokens/${t.id}`,
        { method: "DELETE" },
      );
      if (res.was_current) {
        toast("warn", "You revoked your current session key — signing out.");
        setTimeout(() => {
          clearToken();
          router.replace("/login");
        }, 1200);
      } else {
        toast("good", `Key “${t.name}” revoked.`);
      }
      tokens.refresh();
    } catch (e) {
      toast("bad", e instanceof Error ? e.message : "failed to revoke");
    }
  }

  if (me.error) return <ErrorNote message={me.error} />;

  return (
    <div className="space-y-5">
      <div className="grid gap-5 xl:grid-cols-2">
        {/* ------------------------------------------- account */}
        <Card title="Account">
          {!me.data ? (
            <SkeletonRows rows={3} cols={2} />
          ) : (
            <div className="flex items-start gap-3.5">
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-accentbg text-sm font-semibold text-accent">
                {(me.data.user?.name || org?.name || "?").slice(0, 1).toUpperCase()}
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-ink">
                  {me.data.user?.name ?? "API session"}
                </p>
                <p className="truncate text-xs text-dim">
                  {me.data.user?.email ?? "authenticated with a raw API key"}
                </p>
                <div className="mt-3 space-y-1.5 text-xs text-muted">
                  <p>
                    Member of{" "}
                    <span className="font-medium text-ink">{org?.name}</span>{" "}
                    <span className="font-mono text-dim">/{org?.slug}</span>
                  </p>
                  <p>
                    {me.data.user?.last_login_at
                      ? `Last sign-in ${relTime(me.data.user.last_login_at)}`
                      : "—"}
                  </p>
                </div>
              </div>
              <Badge tone="accent">{org?.plan ?? "…"}</Badge>
            </div>
          )}
        </Card>

        {/* ------------------------------------------- plan */}
        <Card title="Plan & usage">
          <div className="space-y-2.5 text-[13px]">
            <Row label="Price">{plan.price}</Row>
            <Row label="Skill quota">
              <span className="tnum">
                {skills.data?.total ?? 0} / {plan.skills}
              </span>
            </Row>
            <Row label="Re-run SLA">
              <Badge tone={org?.plan === "free" ? "dim" : "good"}>
                {plan.sla}
              </Badge>
            </Row>
            <Row label="Eval execution">
              <Badge tone="good">BYOK — runs on your model keys</Badge>
            </Row>
          </div>
          <div className="mt-4 h-1.5 w-full overflow-hidden rounded-full bg-panel2">
            <div
              className="h-full rounded-full bg-accent"
              style={{
                width: `${Math.min(100, ((skills.data?.total ?? 0) / plan.quota) * 100)}%`,
              }}
            />
          </div>
          <p className="mt-1.5 text-[11px] text-dim">
            usage towards the {org?.plan ?? "team"} quota
          </p>
        </Card>
      </div>

      {/* ------------------------------------------------- API keys */}
      <Card
        title="API keys"
        right={
          <span className="text-[11px] text-dim">
            authenticate the CLI, CI and scripts
          </span>
        }
      >
        {freshKey && (
          <div className="mb-4 rounded-lg border border-good/25 bg-goodbg p-3.5">
            <p className="flex items-center gap-2 text-[13px] font-medium text-good">
              <IconCheckCircle size={15} />
              “{freshKey.name}” created — copy it now, it will not be shown again.
            </p>
            <div className="mt-2.5 flex items-center gap-2">
              <code className="flex-1 overflow-x-auto rounded-md border border-good/20 bg-panel px-3 py-2 font-mono text-xs text-ink">
                {freshKey.api_token}
              </code>
              <CopyBtn value={freshKey.api_token} label="Copy key" />
            </div>
          </div>
        )}

        {tokens.error ? (
          <ErrorNote message={tokens.error} />
        ) : (tokens.data?.tokens ?? []).length === 0 && !tokens.loading ? (
          <Empty
            title="No API keys yet"
            hint="Create one below to use DriftWatch from the CLI or CI."
          />
        ) : tokens.loading && !tokens.data ? (
          <SkeletonRows rows={2} cols={3} />
        ) : (
          <ul className="mb-4 divide-y divide-edge rounded-lg border border-edge">
            {(tokens.data?.tokens ?? []).map((t) => (
              <li
                key={t.id}
                className="flex flex-wrap items-center gap-3 px-3.5 py-2.5"
              >
                <IconKey size={14} className="shrink-0 text-dim" />
                <span className="text-[13px] font-medium">{t.name}</span>
                {t.current && <Badge tone="accent">current session</Badge>}
                <span className="text-[11px] text-dim">
                  {t.scopes.split(",").join(" · ")}
                </span>
                <span className="ml-auto text-[11px] text-dim">
                  {t.last_used_at
                    ? `used ${relTime(t.last_used_at)}`
                    : `created ${fmtDate(t.created_at)}`}
                </span>
                <Btn size="sm" variant="danger" onClick={() => void revokeToken(t)}>
                  <IconTrash size={13} />
                  Revoke
                </Btn>
              </li>
            ))}
          </ul>
        )}

        <div className="grid gap-3 border-t border-edge pt-4 md:grid-cols-[1fr_200px_auto] md:items-end">
          <Field label="Key name">
            <input
              className={inputCls}
              value={keyName}
              onChange={(e) => setKeyName(e.target.value)}
              placeholder="ci-pipeline"
            />
          </Field>
          <Field label="Scopes">
            <select
              className={inputCls}
              value={keyScope}
              onChange={(e) => setKeyScope(e.target.value)}
            >
              <option value="read,write">read + write</option>
              <option value="read">read only</option>
            </select>
          </Field>
          <div className="flex md:pb-0.5">
            <Btn variant="primary" disabled={tokenBusy} onClick={() => void createToken()}>
              <IconKey size={14} />
              {tokenBusy ? "Creating…" : "Create key"}
            </Btn>
          </div>
        </div>
      </Card>

      <div className="grid gap-5 xl:grid-cols-2">
        {/* ------------------------------------------- webhooks */}
        <Card
          title={`Webhooks (${hooks.data?.webhooks.length ?? 0})`}
          right={
            <span className="text-[11px] text-dim">
              signed with X-DriftWatch-Signature
            </span>
          }
        >
          {hooks.error && (
            <div className="mb-3">
              <ErrorNote message={hooks.error} />
            </div>
          )}
          <ul className="mb-4 space-y-2">
            {(hooks.data?.webhooks ?? []).map((h) => (
              <li
                key={h.id}
                className="flex flex-wrap items-center gap-2 rounded-lg border border-edge bg-panel2/60 px-3 py-2"
              >
                <IconZap size={13} className="shrink-0 text-dim" />
                <span className="max-w-full truncate font-mono text-[11px] text-muted">
                  {h.url}
                </span>
                <div className="ml-auto flex flex-wrap gap-1">
                  {h.events.map((e) => (
                    <Badge key={e} tone="dim">
                      {e}
                    </Badge>
                  ))}
                </div>
              </li>
            ))}
            {(hooks.data?.webhooks ?? []).length === 0 && (
              <Empty title="No webhooks yet" hint="Add a Slack incoming URL" />
            )}
          </ul>

          {hookSecret && (
            <div className="mb-4 rounded-lg border border-warn/25 bg-warnbg px-3 py-2.5 text-xs text-warn">
              Webhook created. Store this signing secret now — it is shown only
              once:
              <code className="mt-1 block break-all font-mono">{hookSecret}</code>
            </div>
          )}

          <div className="space-y-3">
            <Field label="Endpoint URL">
              <input
                className={`${inputCls} font-mono text-xs`}
                value={hookUrl}
                onChange={(e) => setHookUrl(e.target.value)}
                placeholder="https://hooks.slack.com/services/…"
              />
            </Field>
            <div className="flex flex-wrap gap-1.5">
              {EVENTS.map((e) => (
                <button
                  key={e}
                  onClick={() =>
                    setHookEvents((cur) =>
                      cur.includes(e)
                        ? cur.filter((x) => x !== e)
                        : [...cur, e],
                    )
                  }
                  className={`rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                    hookEvents.includes(e)
                      ? "bg-accentbg text-accent"
                      : "bg-panel2 text-muted hover:text-ink"
                  }`}
                >
                  {e}
                </button>
              ))}
            </div>
            <Btn
              variant="primary"
              disabled={hookBusy || !hookUrl.trim().startsWith("http")}
              onClick={() => void createWebhook()}
              className="w-full"
            >
              {hookBusy ? "Creating…" : "Create webhook"}
            </Btn>
          </div>
        </Card>

        {/* ------------------------------------------- BYOK */}
        <Card
          title="Model keys (BYOK)"
          right={
            <Badge tone="good">
              <IconShield size={12} />
              encrypted at rest
            </Badge>
          }
        >
          <p className="mb-4 text-xs leading-relaxed text-dim">
            Evaluations run against your own provider keys. Keys are encrypted
            before storage and are decrypted only inside the sandboxed execution
            fabric — never returned by any API endpoint.
          </p>
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Provider">
                <select
                  className={inputCls}
                  value={keyProvider}
                  onChange={(e) => setKeyProvider(e.target.value)}
                >
                  <option value="anthropic">anthropic</option>
                  <option value="openai">openai</option>
                </select>
              </Field>
              <Field label="Label">
                <input
                  className={inputCls}
                  value={keyLabel}
                  onChange={(e) => setKeyLabel(e.target.value)}
                  placeholder="production"
                />
              </Field>
            </div>
            <Field label="API key">
              <input
                className={`${inputCls} font-mono text-xs`}
                type="password"
                value={keyValue}
                onChange={(e) => setKeyValue(e.target.value)}
                placeholder="sk-…"
              />
            </Field>
            <Btn
              variant="primary"
              disabled={keyBusy || !keyValue.trim()}
              onClick={() => void storeKey()}
              className="w-full"
            >
              {keyBusy ? "Storing…" : "Store key"}
            </Btn>
            <p className="text-[11px] leading-relaxed text-dim">
              The demo environment uses a deterministic mock model backend, so
              a key is not required — this form exercises the real vault path.
            </p>
          </div>
        </Card>
      </div>

      {/* ------------------------------------------- API usage */}
      <Card title="Using the API">
        <div className="space-y-4">
          <div>
            <p className="mb-1.5 text-[11px] font-semibold tracking-[0.06em] text-dim uppercase">
              Try it with any key from above
            </p>
            <div className="relative">
              <pre className="overflow-x-auto rounded-lg border border-edge2 bg-page px-3 py-2.5 font-mono text-[11px] leading-relaxed text-muted">
                {curl}
              </pre>
              <div className="absolute top-2 right-2">
                <CopyBtn value={curl} label="Copy" />
              </div>
            </div>
          </div>
          <p className="text-[11px] leading-relaxed text-dim">
            Full REST surface (OpenAPI/Swagger):{" "}
            <a
              href="/docs"
              target="_blank"
              rel="noreferrer"
              className="font-medium text-accent hover:underline"
            >
              /docs
            </a>
            . Rate limits: 240 reads/min, 60 writes/min per key; org-scoped
            isolation on every route.
          </p>
        </div>
      </Card>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <dt className="text-xs text-dim">{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}
