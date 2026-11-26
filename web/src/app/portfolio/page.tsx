"use client";

import { useEffect, useState } from "react";
import { Skeleton, ErrorBox } from "../components";
import { pct, usd, type Holding, type Portfolio } from "@/lib/api";

const API = ""; // same-origin: proxied to the FastAPI service by /api/[...path]

export default function PortfolioPage() {
  const [pf, setPf] = useState<Portfolio | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState({ book: "strategic", symbol: "", quantity: "" });
  const [assets, setAssets] = useState<{ symbol: string; contract_address: string }[]>([]);
  const [busy, setBusy] = useState(false);

  function load() {
    setLoading(true);
    Promise.all([
      fetch(`${API}/api/portfolio`, { cache: "no-store" }),
      fetch(`${API}/api/assets`, { cache: "no-store" }),
    ])
      .then(async ([p, a]) => {
        if (!p.ok || !a.ok) throw new Error(`${p.status}/${a.status}`);
        setPf(await p.json());
        setAssets(await a.json());
        setError(null);
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "request failed"))
      .finally(() => setLoading(false));
  }

  useEffect(load, []);

  async function addHolding() {
    const asset = assets.find((a) => a.symbol === form.symbol);
    if (form.book !== "cash" && !asset) return;
    setBusy(true);
    try {
      const res = await fetch(`${API}/api/portfolio/holdings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          book: form.book,
          asset_address: form.book === "cash" ? null : asset!.contract_address,
          quantity: Number(form.quantity),
        }),
      });
      if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
      setForm({ ...form, symbol: "", quantity: "" });
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "add failed");
    } finally {
      setBusy(false);
    }
  }

  async function removeHolding(id: number) {
    setBusy(true);
    try {
      const res = await fetch(`${API}/api/portfolio/holdings/${id}`, { method: "DELETE" });
      if (!res.ok) throw new Error(String(res.status));
      load();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <header>
        <p className="text-[10px] uppercase tracking-widest text-muted">Portfolio · Simulated</p>
        <h1 className="mt-1 text-2xl font-bold tracking-tight text-heading">
          Strategic &amp; tactical books
        </h1>
        <p className="mt-1 text-xs text-muted">
          {pf?.label ?? "SIMULATED / DEMO"} — quantities persist in Postgres; values use labeled
          reference prices.
        </p>
      </header>

      {error ? <ErrorBox message={error} onRetry={load} /> : loading ? <Skeleton rows={6} /> : pf ? (
        <>
          <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {(["strategic", "tactical", "cash"] as const).map((b) => (
              <div key={b} className="rounded-md border border-border bg-surface p-4 shadow-1">
                <p className="text-[10px] uppercase tracking-wider text-muted">{b}</p>
                <p className="mt-1 text-lg font-bold tabular-nums text-heading">
                  {pct(pf.weights[b] ?? 0)}
                </p>
                <p className="text-[11px] text-muted">{usd(pf.allocation_usd[b])}</p>
              </div>
            ))}
            <div className="rounded-md border border-border bg-surface p-4 shadow-1">
              <p className="text-[10px] uppercase tracking-wider text-muted">Total</p>
              <p className="mt-1 text-lg font-bold tabular-nums text-accent">
                {usd(pf.total_value_usd)}
              </p>
              <p className="text-[11px] text-muted">
                {pf.unpriced_positions} unpriced position{pf.unpriced_positions === 1 ? "" : "s"}
              </p>
            </div>
          </section>

          <section className="overflow-x-auto rounded-md border border-border bg-surface shadow-1">
            <table className="w-full text-left text-xs">
              <thead className="text-[10px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-3 py-2">Book</th>
                  <th className="px-3 py-2">Symbol</th>
                  <th className="px-3 py-2 text-right">Quantity</th>
                  <th className="px-3 py-2 text-right">Value</th>
                  <th className="px-3 py-2"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {pf.holdings.map((h: Holding) => (
                  <tr key={h.id} className="border-t border-border/60">
                    <td className="px-3 py-2 capitalize">{h.book}</td>
                    <td className="px-3 py-2 text-heading">{h.symbol ?? "USDC"}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{h.quantity.toLocaleString()}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{usd(h.value_usd)}</td>
                    <td className="px-3 py-2 text-right">
                      <button
                        onClick={() => removeHolding(h.id)}
                        disabled={busy}
                        aria-label={`Remove ${h.symbol ?? "cash"} holding`}
                        className="min-h-11 rounded-sm border border-border px-3 text-[11px] text-danger hover:bg-danger/10 disabled:opacity-50"
                      >
                        Remove
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <section className="rounded-md border border-border bg-surface p-4 shadow-1">
            <h2 className="text-sm font-bold text-heading">Add holding</h2>
            <div className="mt-3 flex flex-wrap gap-2">
              <label className="sr-only" htmlFor="book">Book</label>
              <select
                id="book"
                value={form.book}
                onChange={(e) => setForm({ ...form, book: e.target.value, symbol: "" })}
                className="min-h-11 rounded-sm border border-border bg-surface-2 px-3 text-xs"
              >
                <option value="strategic">strategic</option>
                <option value="tactical">tactical</option>
                <option value="cash">cash</option>
              </select>
              {form.book !== "cash" ? (
                <>
                  <label className="sr-only" htmlFor="sym">Asset</label>
                  <select
                    id="sym"
                    value={form.symbol}
                    onChange={(e) => setForm({ ...form, symbol: e.target.value })}
                    className="min-h-11 flex-1 rounded-sm border border-border bg-surface-2 px-3 text-xs"
                  >
                    <option value="">Select asset…</option>
                    {assets.slice(0, 200).map((a) => (
                      <option key={a.contract_address} value={a.symbol}>{a.symbol}</option>
                    ))}
                  </select>
                </>
              ) : null}
              <label className="sr-only" htmlFor="qty">Quantity</label>
              <input
                id="qty"
                type="number"
                min="0"
                step="any"
                value={form.quantity}
                onChange={(e) => setForm({ ...form, quantity: e.target.value })}
                placeholder="Quantity"
                className="min-h-11 w-32 rounded-sm border border-border bg-surface-2 px-3 text-xs tabular-nums"
              />
              <button
                onClick={addHolding}
                disabled={busy || !form.quantity || (form.book !== "cash" && !form.symbol)}
                className="min-h-11 rounded-sm bg-accent px-4 text-xs font-bold text-bg hover:opacity-90 active:translate-y-px disabled:opacity-40"
              >
                Add
              </button>
            </div>
          </section>
        </>
      ) : null}
    </div>
  );
}
