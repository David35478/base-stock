"use client";

import Link from "next/link";
import { useApi, Skeleton, ErrorBox } from "./components";
import { ageOf, pct, usd, type Asset, type Portfolio } from "@/lib/api";

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-md border border-border bg-surface p-4 shadow-1">
      <p className="text-[10px] uppercase tracking-wider text-muted">{label}</p>
      <p className="mt-1 text-xl font-bold text-heading tabular-nums">{value}</p>
      {sub ? <p className="mt-1 text-[11px] text-muted">{sub}</p> : null}
    </div>
  );
}

export default function OverviewPage() {
  const pf = useApi<Portfolio>("/api/portfolio");
  const assets = useApi<Asset[]>("/api/assets");

  return (
    <div className="space-y-6">
      <section>
        <p className="text-[10px] uppercase tracking-widest text-muted">Portfolio Manager · Non-custodial · Base</p>
        <h1 className="mt-1 text-2xl font-bold tracking-tight text-heading">
          Every allocation is computed, never invented
        </h1>
      </section>

      {pf.error ? (
        <ErrorBox message={pf.error} onRetry={() => location.reload()} />
      ) : pf.loading ? (
        <Skeleton rows={3} />
      ) : pf.data ? (
        <section aria-label="Portfolio summary" className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Total value" value={usd(pf.data.total_value_usd)} sub={pf.data.label} />
          <Stat
            label="Strategic"
            value={pct(pf.data.weights.strategic ?? 0)}
            sub={usd(pf.data.allocation_usd.strategic)}
          />
          <Stat
            label="Tactical"
            value={pct(pf.data.weights.tactical ?? 0)}
            sub={usd(pf.data.allocation_usd.tactical)}
          />
          <Stat
            label="Cash"
            value={pct(pf.data.weights.cash ?? 0)}
            sub={usd(pf.data.allocation_usd.cash)}
          />
        </section>
      ) : null}

      <section aria-label="Holdings" className="rounded-md border border-border bg-surface shadow-1">
        <header className="flex items-center justify-between border-b border-border px-4 py-3">
          <h2 className="text-sm font-bold text-heading">Current holdings</h2>
          <Link href="/desk/portfolio" className="text-xs text-accent hover:underline">
            Manage <span aria-hidden="true">→</span>
          </Link>
        </header>
        {pf.loading ? (
          <div className="p-4"><Skeleton rows={4} /></div>
        ) : pf.data ? (
          <div className="overflow-x-auto">
            <table className="w-full table-fixed text-left text-xs">
            <thead className="text-[10px] uppercase tracking-wider text-muted">
              <tr>
                <th className="px-4 py-2">Book</th>
                <th className="px-4 py-2">Symbol</th>
                <th className="px-4 py-2 text-right">Quantity</th>
                <th className="px-4 py-2 text-right">Ref price</th>
                <th className="px-4 py-2 text-right">Value</th>
              </tr>
            </thead>
            <tbody>
              {pf.data.holdings.map((h) => (
                <tr key={h.id} className="border-t border-border/60">
                  <td className="px-4 py-2 capitalize">{h.book}</td>
                  <td className="px-4 py-2 text-heading">{h.symbol ?? "—"}</td>
                  <td className="px-4 py-2 text-right tabular-nums">{h.quantity.toLocaleString()}</td>
                  <td className="px-4 py-2 text-right tabular-nums">{usd(h.reference_price)}</td>
                  <td className="px-4 py-2 text-right tabular-nums">{usd(h.value_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        ) : (
          <p className="p-4 text-xs text-muted">
            No wallet connected yet —{" "}
            <Link href="/desk/wallet" className="text-accent underline underline-offset-2 hover:no-underline">
              connect your Base wallet
            </Link>{" "}
            to see your book.
          </p>
        )}
      </section>

      <section aria-label="Asset coverage" className="rounded-md border border-border bg-surface p-4 shadow-1">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-bold text-heading">Base tokenized-stock coverage</h2>
          <Link href="/desk/markets" className="text-xs text-accent hover:underline">
            Explore markets <span aria-hidden="true">→</span>
          </Link>
        </div>
        <p className="mt-2 text-2xl font-bold tabular-nums text-heading">
          {assets.loading ? "…" : assets.error ? "—" : `${assets.data!.length} assets`}
        </p>
        {assets.data && assets.data[0] ? (
          <p className="mt-1 text-[11px] text-muted">
            Source: <span className="text-accent">{assets.data[0].source}</span> · updated{" "}
            {ageOf(assets.data[0].fetched_at)} · reference values, not executable prices
          </p>
        ) : null}
      </section>
    </div>
  );
}
