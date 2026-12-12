"use client";

import { useCallback, useEffect, useState } from "react";
import { ErrorBox, Skeleton } from "../components";
import { getHistory, getAgentActivity, getHealth, type HistoryEvent, type AgentStat, type Health } from "@/lib/history";

function EventRow({ e }: { e: HistoryEvent }) {
  const when = e.created_at ? new Date(e.created_at).toLocaleString() : "—";
  if (e.kind === "cio_decision") {
    return (
      <li className="border-t border-border/50 py-2 first:border-0">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
          <span className="rounded-sm border border-border bg-surface-2 px-1.5 py-0.5 text-[10px] uppercase text-muted">CIO</span>
          <span className="font-semibold text-heading">{e.symbol}</span>
          <span className="text-text">{e.verdict} · {e.action}</span>
          <span className="font-mono text-[10px] text-muted">
            score {(e.score ?? 0) >= 0 ? "+" : ""}{(e.score ?? 0).toFixed(2)} · conf {((e.confidence ?? 0) * 100).toFixed(0)}%
          </span>
        </p>
        <p className="mt-0.5 text-[10px] text-muted">
          run #{e.run_id} · {when}
          {e.risk_blockers && e.risk_blockers.length > 0 ? ` · blocked by ${e.risk_blockers.join(", ")}` : ""}
        </p>
      </li>
    );
  }
  if (e.kind === "rebalance_proposal") {
    return (
      <li className="border-t border-border/50 py-2 first:border-0">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
          <span className="rounded-sm border border-border bg-surface-2 px-1.5 py-0.5 text-[10px] uppercase text-muted">Proposal</span>
          <span className="text-text">#{e.id} · {e.orders} order(s)</span>
          <span className="font-semibold text-heading">{e.status}</span>
          {e.net_cash_usd !== null && e.net_cash_usd !== undefined ? (
            <span className="font-mono text-[10px] text-muted">net {e.net_cash_usd >= 0 ? "+" : ""}${e.net_cash_usd.toFixed(2)}</span>
          ) : null}
        </p>
        <p className="mt-0.5 text-[10px] text-muted">{when}</p>
      </li>
    );
  }
  return (
    <li className="border-t border-border/50 py-2 first:border-0">
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
        <span className="rounded-sm border border-border bg-surface-2 px-1.5 py-0.5 text-[10px] uppercase text-muted">Audit</span>
        <span className="break-all text-text">{e.actor}: {e.audit_action}</span>
      </p>
      <p className="mt-0.5 break-all font-mono text-[10px] text-muted">{JSON.stringify(e.payload ?? {})} · {when}</p>
    </li>
  );
}

export default function HistoryPage() {
  const [events, setEvents] = useState<HistoryEvent[] | null>(null);
  const [stats, setStats] = useState<AgentStat[] | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    Promise.all([getHistory(), getAgentActivity(), getHealth()])
      .then(([h, a, hl]) => { setEvents(h); setStats(a); setHealth(hl); setError(null); })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "request failed"));
  }, []);
  useEffect(load, [load]);

  return (
    <div className="mx-auto max-w-5xl space-y-4 p-4 md:p-6">
      <header>
        <h1 className="text-lg font-bold text-heading">History</h1>
        <p className="mt-1 text-xs text-muted">
          Every decision, proposal and system action, newest first. Append-only: nothing here can be edited or deleted.
        </p>
      </header>

      {error ? <ErrorBox message={error} onRetry={load} /> : null}
      {!events || !stats || !health ? (
        error ? null : <Skeleton rows={8} />
      ) : (
        <>
          <section className="grid gap-3 md:grid-cols-2">
            <div className="rounded-md border border-border bg-surface p-4 shadow-1">
              <h2 className="text-sm font-bold text-heading">Agent activity</h2>
              <div className="mt-2 overflow-x-auto">
                <table className="w-full max-w-full table-fixed text-left text-[11px]">
                  <thead>
                    <tr className="text-[10px] uppercase tracking-wider text-muted">
                      <th className="py-1 pr-3">Agent</th>
                      <th className="py-1 pr-3 text-right">Reports</th>
                      <th className="py-1 pr-3 text-right">Avg conf</th>
                      <th className="py-1 pr-3">Bull/Bear/Neut/NoView</th>
                      <th className="py-1">Live/Snap</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stats.map((s) => (
                      <tr key={s.agent} className="border-t border-border/50">
                        <td className="py-1 pr-3 font-semibold text-heading">{s.agent}</td>
                        <td className="py-1 pr-3 text-right font-mono tabular-nums">{s.reports}</td>
                        <td className="py-1 pr-3 text-right font-mono tabular-nums">{s.avg_confidence.toFixed(2)}</td>
                        <td className="py-1 pr-3 font-mono tabular-nums text-muted">
                          {s.stances.bullish}/{s.stances.bearish}/{s.stances.neutral}/{s.stances.no_view}
                        </td>
                        <td className="py-1 font-mono tabular-nums text-muted">{s.quality.live}/{s.quality.snapshot}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            <div className="rounded-md border border-border bg-surface p-4 shadow-1">
              <h2 className="text-sm font-bold text-heading">Reliability</h2>
              <dl className="mt-2 space-y-1 text-[11px]">
                <div className="flex justify-between"><dt className="text-muted">System</dt>
                  <dd className={health.status === "ok" ? "text-accent" : "text-warn"}>{health.status}</dd></div>
                <div className="flex justify-between"><dt className="text-muted">Database</dt>
                  <dd className="text-text">{health.database ? "connected" : "down"}</dd></div>
                <div className="flex justify-between"><dt className="text-muted">Agent runs</dt>
                  <dd className="text-text">{health.agent_runs} total · {health.agent_runs_failed} failed</dd></div>
                <div className="flex justify-between"><dt className="text-muted">Last decision</dt>
                  <dd className="text-text">{health.last_decision_at ? new Date(health.last_decision_at).toLocaleString() : "none"}</dd></div>
              </dl>
            </div>
          </section>

          <section className="rounded-md border border-border bg-surface p-4 shadow-1">
            <h2 className="text-sm font-bold text-heading">Audit trail ({events.length})</h2>
            <ul className="mt-2">
              {events.map((e, i) => <EventRow key={`${e.kind}-${e.id}-${i}`} e={e} />)}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}
