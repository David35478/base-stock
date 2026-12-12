"use client";

import { useCallback, useEffect, useState } from "react";
import { ErrorBox, NoWallet, Skeleton, isUnauthorized } from "../components";
import {
  approveProposal,
  createProposal,
  getDrift,
  getPlan,
  listProposals,
  rejectProposal,
  type DriftRow,
  type OrderRow,
  type ProposalSummary,
  type TradePlan,
} from "@/lib/allocation";

const pct = (x: number) => `${(x * 100).toFixed(0)}%`;

function DriftTable({ rows, band }: { rows: DriftRow[]; band: number }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead>
          <tr className="text-[10px] uppercase tracking-wider text-muted">
            <th className="py-1 pr-3">Book</th>
            <th className="py-1 pr-3">Symbol</th>
            <th className="py-1 pr-3 text-right">Weight</th>
            <th className="py-1 pr-3 text-right">Target</th>
            <th className="py-1 pr-3 text-right">Gap</th>
            <th className="py-1">State</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={`${r.book}-${r.symbol}-${i}`} className="border-t border-border/50">
              <td className="py-1.5 pr-3 text-muted">{r.book}</td>
              <td className="py-1.5 pr-3 font-semibold text-heading">{r.symbol}</td>
              <td className="py-1.5 pr-3 text-right font-mono tabular-nums">{pct(r.weight)}</td>
              <td className="py-1.5 pr-3 text-right font-mono tabular-nums text-muted">
                {r.target === null ? "—" : pct(r.target)}
              </td>
              <td className="py-1.5 pr-3 text-right font-mono tabular-nums">
                {r.gap === null ? "—" : `${r.gap >= 0 ? "+" : ""}${pct(r.gap)}`}
              </td>
              <td className="py-1.5">
                {r.note ? (
                  <span className="text-[11px] text-muted">{r.note}</span>
                ) : r.drifted ? (
                  <span className="rounded-sm border border-warn/40 bg-warn/10 px-1.5 py-0.5 text-[10px] uppercase text-warn">
                    drifted &gt; {pct(band)}
                  </span>
                ) : (
                  <span className="text-[11px] text-muted">on target</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function OrderTable({ orders }: { orders: OrderRow[] }) {
  if (orders.length === 0)
    return <p className="text-xs text-muted">No orders: every position is inside the drift band.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead>
          <tr className="text-[10px] uppercase tracking-wider text-muted">
            <th className="py-1 pr-3">Side</th>
            <th className="py-1 pr-3">Symbol</th>
            <th className="py-1 pr-3 text-right">Quantity</th>
            <th className="py-1 pr-3 text-right">Notional</th>
            <th className="py-1 pr-3 text-right">Est. impact</th>
            <th className="py-1">Reason</th>
          </tr>
        </thead>
        <tbody>
          {orders.map((o, i) => (
            <tr key={`${o.symbol}-${i}`} className="border-t border-border/50">
              <td className={`py-1.5 pr-3 font-semibold ${o.side === "buy" ? "text-accent" : "text-warn"}`}>
                {o.side.toUpperCase()}
              </td>
              <td className="py-1.5 pr-3 font-semibold text-heading">{o.symbol}</td>
              <td className="py-1.5 pr-3 text-right font-mono tabular-nums">{o.quantity.toFixed(4)}</td>
              <td className="py-1.5 pr-3 text-right font-mono tabular-nums">${o.notional_usd.toFixed(2)}</td>
              <td className="py-1.5 pr-3 text-right font-mono tabular-nums text-muted">{o.est_impact_bps.toFixed(1)} bps</td>
              <td className="py-1.5 text-[11px] text-muted">{o.reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function AllocationPage() {
  const [drift, setDrift] = useState<{ rows: DriftRow[]; band: number } | null>(null);
  const [plan, setPlan] = useState<TradePlan | null>(null);
  const [proposals, setProposals] = useState<ProposalSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [needsWallet, setNeedsWallet] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    Promise.all([getDrift(), getPlan(), listProposals()])
      .then(([d, p, pr]) => {
        setDrift({ rows: d.drift, band: d.band });
        setPlan(p);
        setProposals(pr);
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
      });
  }, []);

  useEffect(load, [load]);

  const act = (fn: () => Promise<unknown>) => {
    setBusy(true);
    fn().then(load).catch((e: unknown) => setError(e instanceof Error ? e.message : "request failed")).finally(() => setBusy(false));
  };

  const pending = proposals.find((p) => p.status === "pending");

  return (
    <div className="mx-auto max-w-5xl space-y-4 p-4 md:p-6">
      <header>
        <h1 className="text-lg font-bold text-heading">Allocation</h1>
        <p className="mt-1 text-xs text-muted">
          Target policy, drift vs targets, and rebalancing proposals. Every number is
          deterministic math over labeled snapshot prices — never an LLM output.
        </p>
      </header>

      {needsWallet ? (
        <NoWallet what="your drift, trade plan and proposals" />
      ) : (
        <>
      {error ? <ErrorBox message={error} onRetry={load} /> : null}
      {!drift || !plan ? (
        error ? null : <Skeleton rows={6} />
      ) : (
        <>
          <section className="rounded-md border border-border bg-surface p-4 shadow-1">
            <h2 className="text-sm font-bold text-heading">Drift vs targets</h2>
            <DriftTable rows={drift.rows} band={drift.band} />
          </section>

          <section className="rounded-md border border-border bg-surface p-4 shadow-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-heading">Deterministic trade plan</h2>
              {plan.net_cash_usd !== undefined ? (
                <span className="font-mono text-[11px] text-muted">
                  net cash {plan.net_cash_usd >= 0 ? "+" : ""}${plan.net_cash_usd.toFixed(2)}
                </span>
              ) : null}
            </div>
            <div className="mt-3">
              <OrderTable orders={plan.orders} />
            </div>
            {plan.skipped && plan.skipped.length > 0 ? (
              <ul className="mt-2 space-y-1">
                {plan.skipped.map((s, i) => (
                  <li key={i} className="text-[11px] text-muted">
                    {s.symbol}: skipped — {s.reason}
                  </li>
                ))}
              </ul>
            ) : null}
            {plan.post?.note ? <p className="mt-2 text-[10px] text-muted">{plan.post.note}</p> : null}
          </section>

          <section className="rounded-md border border-border bg-surface p-4 shadow-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-heading">Rebalance proposals</h2>
              <button
                disabled={busy}
                onClick={() => act(createProposal)}
                className="rounded-sm border border-border px-3 py-2 text-xs hover:bg-surface-2 disabled:opacity-50"
              >
                Create proposal from current plan
              </button>
            </div>
            {pending ? (
              <div className="mt-3 rounded-sm border border-warn/40 bg-warn/5 p-3">
                <p className="text-xs font-semibold text-heading">
                  Proposal #{pending.id} is pending your approval
                </p>
                <p className="mt-1 text-[11px] text-muted">
                  Approving applies {pending.orders} order(s) to this book. Each order stays
                  pending until your own Base wallet signs it — this server never signs.
                </p>
                <div className="mt-2 flex gap-2">
                  <button
                    disabled={busy}
                    onClick={() => act(() => approveProposal(pending.id))}
                    className="rounded-sm border border-accent/50 bg-accent/10 px-3 py-2 text-xs text-accent hover:bg-accent/20 disabled:opacity-50"
                  >
                    Approve
                  </button>
                  <button
                    disabled={busy}
                    onClick={() => act(() => rejectProposal(pending.id))}
                    className="rounded-sm border border-border px-3 py-2 text-xs hover:bg-surface-2 disabled:opacity-50"
                  >
                    Reject
                  </button>
                </div>
              </div>
            ) : null}
            <ul className="mt-3 space-y-1">
              {proposals.map((p) => (
                <li key={p.id} className="flex items-center justify-between border-t border-border/50 pt-1 text-[11px] first:border-0">
                  <span className="font-mono text-muted">#{p.id}</span>
                  <span className="text-muted">{p.orders} order(s)</span>
                  <span className="font-semibold text-heading">{p.status}</span>
                </li>
              ))}
              {proposals.length === 0 ? <li className="text-[11px] text-muted">No proposals yet.</li> : null}
            </ul>
          </section>
        </>
      )}
        </>
      )}
    </div>
  );
}
