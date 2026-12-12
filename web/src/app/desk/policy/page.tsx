"use client";

import { useCallback, useEffect, useState } from "react";
import { ErrorBox, NoWallet, Skeleton, isUnauthorized } from "../components";
import { ApiError, authHeaders, usd } from "@/lib/api";

const API = "";

type Targets = Record<string, Record<string, number>>;

interface Policy {
  targets: Targets;
  band: number;
  risk: { max_order_usd: number; max_daily_usd: number; max_position_pct: number };
  notify_url: string | null;
}

interface PnlRow {
  symbol: string;
  quantity: number;
  cost_basis_usd: number;
  market_value_usd: number | null;
  unrealized_pnl_usd: number | null;
  realized_pnl_usd: number;
}

interface Performance {
  positions: PnlRow[];
  realized_pnl_usd: number;
  unrealized_pnl_usd: number;
  total_pnl_usd: number;
  note: string;
}

interface StandingOrder {
  id: number;
  kind: string;
  symbol: string;
  trigger_price: number | null;
  notional_usd: number | null;
  quantity: number | null;
  interval_days: number | null;
  status: string;
  last_proposal_id: number | null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    cache: "no-store",
    ...init,
    headers: { ...(init?.headers ?? {}), ...(await authHeaders()) },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(res.status, body.detail ?? `${res.status} ${res.statusText}`);
  }
  return (await res.json()) as T;
}

const BOOKS = ["strategic", "tactical"] as const;

function Card({ title, children, hint }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-md border border-border bg-surface p-4 shadow-1">
      <h2 className="text-sm font-bold text-heading">{title}</h2>
      {hint ? <p className="mt-1 text-[11px] text-muted">{hint}</p> : null}
      <div className="mt-3">{children}</div>
    </section>
  );
}

const input =
  "min-h-11 rounded-sm border border-border bg-surface-2 px-3 text-xs tabular-nums";
const btn =
  "min-h-11 rounded-sm bg-accent px-4 text-xs font-bold text-bg hover:opacity-90 active:translate-y-px disabled:opacity-40";
const btnGhost =
  "min-h-9 rounded-sm border border-border px-3 text-[11px] text-muted hover:bg-surface-2 disabled:opacity-40";

export default function PolicyPage() {
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [perf, setPerf] = useState<Performance | null>(null);
  const [orders, setOrders] = useState<StandingOrder[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [needsWallet, setNeedsWallet] = useState(false);

  const [weights, setWeights] = useState<Record<string, { symbol: string; weight: string }[]>>({});
  const [band, setBand] = useState("");
  const [risk, setRisk] = useState({ max_order_usd: "", max_daily_usd: "", max_position_pct: "" });
  const [hook, setHook] = useState("");
  const [draft, setDraft] = useState({
    kind: "limit_buy", symbol: "NVDAc", notional_usd: "", quantity: "",
    trigger_price: "", interval_days: "7",
  });

  const load = useCallback(() => {
    setLoading(true);
    Promise.all([
      request<Policy>("/api/policy"),
      request<Performance>("/api/performance"),
      request<{ orders: StandingOrder[] }>("/api/orders"),
    ])
      .then(([p, pf, o]) => {
        setPolicy(p);
        setPerf(pf);
        setOrders(o.orders);
        const w: Record<string, { symbol: string; weight: string }[]> = {};
        for (const b of BOOKS) {
          w[b] = Object.entries(p.targets[b] ?? {}).map(([symbol, weight]) => ({
            symbol, weight: String(weight),
          }));
        }
        setWeights(w);
        setBand(String(p.band));
        setRisk({
          max_order_usd: String(p.risk.max_order_usd),
          max_daily_usd: String(p.risk.max_daily_usd),
          max_position_pct: String(p.risk.max_position_pct),
        });
        setHook(p.notify_url ?? "");
        setError(null);
        setNeedsWallet(false);
      })
      .catch((e: unknown) => {
        if (isUnauthorized(e)) {
          setNeedsWallet(true);
          setError(null);
          return;
        }
        setError(e instanceof Error ? e.message : "request failed");
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, []);

  async function act(fn: () => Promise<unknown>, message: string) {
    setBusy(true);
    setNotice(null);
    try {
      await fn();
      setNotice(message);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "request failed");
    } finally {
      setBusy(false);
    }
  }

  function saveTargets() {
    const targets: Targets = { strategic: {}, tactical: {}, cash: {} };
    for (const b of BOOKS) {
      for (const row of weights[b] ?? []) {
        if (!row.symbol.trim()) continue;
        targets[b][row.symbol.trim()] = Number(row.weight);
      }
    }
    act(
      () => request("/api/policy/targets", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ targets, band: Number(band) }),
      }),
      "Targets saved.",
    );
  }

  function saveRisk() {
    act(
      () => request("/api/policy/risk", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          risk: {
            max_order_usd: Number(risk.max_order_usd),
            max_daily_usd: Number(risk.max_daily_usd),
            max_position_pct: Number(risk.max_position_pct),
          },
        }),
      }),
      "Risk limits saved.",
    );
  }

  function saveHook() {
    act(
      () => request("/api/policy/notify", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ webhook_url: hook }),
      }),
      hook ? "Notifications on." : "Notifications off.",
    );
  }

  function createOrder() {
    const body: Record<string, unknown> = { kind: draft.kind, symbol: draft.symbol.trim() };
    if (draft.notional_usd) body.notional_usd = Number(draft.notional_usd);
    if (draft.quantity) body.quantity = Number(draft.quantity);
    if (draft.trigger_price) body.trigger_price = Number(draft.trigger_price);
    if (draft.kind === "dca_buy") body.interval_days = Number(draft.interval_days);
    act(
      () => request("/api/orders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }),
      "Standing order created.",
    );
  }

  const header = (
    <header>
      <p className="text-[10px] uppercase tracking-widest text-muted">Policy · this book</p>
      <h1 className="mt-1 text-2xl font-bold tracking-tight text-heading">
        Targets, limits and automation
      </h1>
      <p className="mt-1 text-xs text-muted">
        Every rebalance, trade and autopilot pass for this book reads these settings.
        The wallet always signs; nothing here can move funds.
      </p>
    </header>
  );

  if (needsWallet) {
    return (
      <div className="space-y-4">
        {header}
        <NoWallet what="your targets, risk limits, P&L and standing orders" />
      </div>
    );
  }
  if (error && !policy) return <ErrorBox message={error} onRetry={load} />;
  if (loading && !policy) return <Skeleton rows={6} />;

  return (
    <div className="space-y-4">
      {header}

      {error ? <ErrorBox message={error} onRetry={load} /> : null}
      {notice ? (
        <p className="rounded-sm border border-accent/40 bg-accent/10 px-3 py-2 text-xs text-accent">
          {notice}
        </p>
      ) : null}

      {perf ? (
        <Card title="Performance" hint={perf.note}>
          <div className="grid grid-cols-3 gap-3">
            {[
              ["Realized", perf.realized_pnl_usd],
              ["Unrealized", perf.unrealized_pnl_usd],
              ["Total", perf.total_pnl_usd],
            ].map(([label, value]) => (
              <div key={String(label)} className="rounded-sm border border-border bg-surface-2 p-3">
                <p className="text-[10px] uppercase tracking-wider text-muted">{label}</p>
                <p className={`mt-1 text-sm font-bold tabular-nums ${
                  Number(value) < 0 ? "text-danger" : "text-heading"}`}>
                  {usd(Number(value))}
                </p>
              </div>
            ))}
          </div>
          {perf.positions.length > 0 ? (
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="text-[10px] uppercase tracking-wider text-muted">
                  <tr>
                    <th className="py-1 pr-3">Symbol</th>
                    <th className="py-1 pr-3 text-right">Qty</th>
                    <th className="py-1 pr-3 text-right">Cost</th>
                    <th className="py-1 pr-3 text-right">Value</th>
                    <th className="py-1 text-right">Unrealized</th>
                  </tr>
                </thead>
                <tbody>
                  {perf.positions.map((p) => (
                    <tr key={p.symbol} className="border-t border-border/60">
                      <td className="py-1.5 pr-3 font-semibold text-heading">{p.symbol}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums">{p.quantity}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums">{usd(p.cost_basis_usd)}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums">{usd(p.market_value_usd)}</td>
                      <td className="py-1.5 text-right tabular-nums">
                        {usd(p.unrealized_pnl_usd)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </Card>
      ) : null}

      <Card title="Target allocation" hint="Weights per book, 0–1. The remainder of a book is cash.">
        {BOOKS.map((book) => (
          <div key={book} className="mb-3">
            <p className="text-[10px] uppercase tracking-wider text-muted">{book}</p>
            {(weights[book] ?? []).map((row, i) => (
              <div key={i} className="mt-1 flex gap-2">
                <input
                  aria-label={`${book} symbol ${i + 1}`}
                  value={row.symbol}
                  onChange={(e) => {
                    const next = [...(weights[book] ?? [])];
                    next[i] = { ...row, symbol: e.target.value };
                    setWeights({ ...weights, [book]: next });
                  }}
                  className={`${input} w-32`}
                  placeholder="NVDAc"
                />
                <input
                  aria-label={`${book} weight ${i + 1}`}
                  type="number" min="0" max="1" step="0.01"
                  value={row.weight}
                  onChange={(e) => {
                    const next = [...(weights[book] ?? [])];
                    next[i] = { ...row, weight: e.target.value };
                    setWeights({ ...weights, [book]: next });
                  }}
                  className={`${input} w-24`}
                />
                <button
                  className={btnGhost}
                  onClick={() => setWeights({
                    ...weights,
                    [book]: (weights[book] ?? []).filter((_, j) => j !== i),
                  })}
                >
                  Remove
                </button>
              </div>
            ))}
            <button
              className={`${btnGhost} mt-2`}
              onClick={() => setWeights({
                ...weights,
                [book]: [...(weights[book] ?? []), { symbol: "", weight: "0" }],
              })}
            >
              Add position
            </button>
          </div>
        ))}
        <label className="mt-2 block text-[10px] uppercase tracking-wider text-muted" htmlFor="band">
          Rebalance band (fraction)
        </label>
        <input id="band" type="number" min="0.01" max="1" step="0.01" value={band}
               onChange={(e) => setBand(e.target.value)} className={`${input} mt-1 w-24`} />
        <div>
          <button onClick={saveTargets} disabled={busy} className={`${btn} mt-3`}>
            Save targets
          </button>
        </div>
      </Card>

      <Card title="Risk limits" hint="Enforced before any order is sized.">
        <div className="grid gap-3 md:grid-cols-3">
          {([
            ["max_order_usd", "Max single order ($)"],
            ["max_daily_usd", "Max 24h turnover ($)"],
            ["max_position_pct", "Max position share (0–1)"],
          ] as const).map(([key, label]) => (
            <label key={key} className="block text-[10px] uppercase tracking-wider text-muted">
              {label}
              <input
                type="number" min="0" step="any"
                value={risk[key]}
                onChange={(e) => setRisk({ ...risk, [key]: e.target.value })}
                className={`${input} mt-1 w-full`}
              />
            </label>
          ))}
        </div>
        <button onClick={saveRisk} disabled={busy} className={`${btn} mt-3`}>
          Save limits
        </button>
      </Card>

      <Card title="Notifications"
            hint="Webhook posted when a proposal is filed, drift breaches, or an execution finishes.">
        <div className="flex flex-wrap gap-2">
          <input
            aria-label="Webhook URL"
            value={hook}
            onChange={(e) => setHook(e.target.value)}
            className={`${input} min-w-0 flex-1`}
            placeholder="https://hooks.example.com/base-stock"
          />
          <button onClick={saveHook} disabled={busy} className={btn}>Save</button>
        </div>
      </Card>

      <Card title="Standing orders"
            hint="Limit orders and DCA schedules file a pending proposal when they trigger.">
        <div className="flex flex-wrap gap-2">
          <select
            aria-label="Order kind"
            value={draft.kind}
            onChange={(e) => setDraft({ ...draft, kind: e.target.value })}
            className={input}
          >
            <option value="limit_buy">limit buy</option>
            <option value="limit_sell">limit sell</option>
            <option value="dca_buy">DCA buy</option>
          </select>
          <input aria-label="Symbol" value={draft.symbol}
                 onChange={(e) => setDraft({ ...draft, symbol: e.target.value })}
                 className={`${input} w-32`} placeholder="NVDAc" />
          {draft.kind !== "limit_sell" ? (
            <input aria-label="Notional USD" type="number" min="0" step="any"
                   value={draft.notional_usd}
                   onChange={(e) => setDraft({ ...draft, notional_usd: e.target.value })}
                   className={`${input} w-28`} placeholder="$ amount" />
          ) : (
            <input aria-label="Quantity" type="number" min="0" step="any"
                   value={draft.quantity}
                   onChange={(e) => setDraft({ ...draft, quantity: e.target.value })}
                   className={`${input} w-28`} placeholder="quantity" />
          )}
          {draft.kind !== "dca_buy" ? (
            <input aria-label="Trigger price" type="number" min="0" step="any"
                   value={draft.trigger_price}
                   onChange={(e) => setDraft({ ...draft, trigger_price: e.target.value })}
                   className={`${input} w-32`} placeholder="trigger price" />
          ) : (
            <input aria-label="Interval days" type="number" min="1" step="1"
                   value={draft.interval_days}
                   onChange={(e) => setDraft({ ...draft, interval_days: e.target.value })}
                   className={`${input} w-28`} placeholder="days" />
          )}
          <button onClick={createOrder} disabled={busy} className={btn}>Create</button>
          <button
            className={btnGhost}
            disabled={busy}
            onClick={() => act(() => request("/api/orders/run", { method: "POST" }),
                               "Checked every active order.")}
          >
            Run now
          </button>
        </div>

        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-[10px] uppercase tracking-wider text-muted">
              <tr>
                <th className="py-1 pr-3">Kind</th>
                <th className="py-1 pr-3">Symbol</th>
                <th className="py-1 pr-3 text-right">Trigger</th>
                <th className="py-1 pr-3 text-right">Amount</th>
                <th className="py-1 pr-3">Status</th>
                <th className="py-1"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {orders.length === 0 ? (
                <tr className="border-t border-border/60">
                  <td colSpan={6} className="py-4 text-center text-muted">
                    No standing orders yet.
                  </td>
                </tr>
              ) : null}
              {orders.map((o) => (
                <tr key={o.id} className="border-t border-border/60">
                  <td className="py-1.5 pr-3">{o.kind.replace("_", " ")}</td>
                  <td className="py-1.5 pr-3 font-semibold text-heading">{o.symbol}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{usd(o.trigger_price)}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">
                    {o.notional_usd != null ? usd(o.notional_usd)
                      : o.quantity != null ? `${o.quantity} units` : "—"}
                  </td>
                  <td className="py-1.5 pr-3">
                    <span className="rounded-sm border border-border px-1.5 py-0.5 text-[10px] uppercase">
                      {o.status}
                    </span>
                  </td>
                  <td className="py-1.5 text-right">
                    {o.status === "active" ? (
                      <button
                        className={btnGhost}
                        disabled={busy}
                        onClick={() => act(
                          () => request(`/api/orders/${o.id}`, { method: "DELETE" }),
                          "Order cancelled.")}
                      >
                        Cancel
                      </button>
                    ) : o.last_proposal_id != null ? (
                      <span className="text-[11px] text-muted">proposal #{o.last_proposal_id}</span>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
