"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ErrorBox, Skeleton } from "../components";
import { ageOf } from "@/lib/api";
import {
  AGENT_LABELS,
  listAssets,
  listRuns,
  startRun,
  type RunSummary,
} from "@/lib/research";

export default function ResearchPage() {
  const router = useRouter();
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [assets, setAssets] = useState<
    { contract_address: string; symbol: string; name: string }[] | null
  >(null);
  const [address, setAddress] = useState("");
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listRuns().then(setRuns).catch((e: unknown) => setError(e instanceof Error ? e.message : "request failed"));
    listAssets().then(setAssets).catch(() => setAssets([]));
  }, []);

  const selected = useMemo(
    () => assets?.find((a) => a.contract_address.toLowerCase() === address.toLowerCase()),
    [assets, address]
  );

  async function run() {
    if (!selected || starting) return;
    setStarting(true);
    setError(null);
    try {
      const detail = await startRun(selected.contract_address);
      router.push(`/research/${detail.run_id}`);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "run failed");
      setStarting(false);
    }
  }

  return (
    <div className="space-y-4">
      <header>
        <p className="text-[10px] uppercase tracking-widest text-muted">Research · Six agents</p>
        <h1 className="mt-1 text-2xl font-bold tracking-tight text-heading">Agent research runs</h1>
        <p className="mt-1 max-w-2xl text-xs text-muted">
          Fundamentals, Technical, Liquidity, Valuation and Quant Risk run first; the independent
          Contrarian challenges their conclusions. Every report cites the datasets it was computed
          from — agents never invent sources, and unavailable data yields “No view”, not guesses.
        </p>
      </header>

      <div className="rounded-md border border-border bg-surface p-4 shadow-1">
        <label htmlFor="asset" className="text-[10px] uppercase tracking-wider text-muted">
          Start a run — pick an asset (by address)
        </label>
        <div className="mt-2 flex flex-wrap gap-2">
          <select
            id="asset"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
            className="min-h-11 min-w-56 flex-1 rounded-sm border border-border bg-surface px-3 text-sm text-text"
          >
            <option value="">Select an asset…</option>
            {(assets ?? []).slice(0, 200).map((a) => (
              <option key={a.contract_address} value={a.contract_address}>
                {a.symbol} — {a.name}
              </option>
            ))}
          </select>
          <button
            onClick={run}
            disabled={!selected || starting}
            className="min-h-11 rounded-sm border border-accent/50 bg-accent/10 px-4 text-xs font-bold text-accent hover:bg-accent/20 disabled:opacity-40"
          >
            {starting ? "Running six agents…" : "Run research"}
          </button>
        </div>
        {selected ? (
          <p className="mt-2 font-mono text-[10px] text-muted">{selected.contract_address}</p>
        ) : null}
      </div>

      {error ? (
        <ErrorBox message={error} onRetry={() => listRuns().then(setRuns)} />
      ) : runs === null ? (
        <Skeleton rows={5} />
      ) : runs.length === 0 ? (
        <p className="text-xs text-muted">No runs yet — start one above.</p>
      ) : (
        <div className="overflow-x-auto rounded-md border border-border bg-surface shadow-1">
          <table className="w-full text-left text-xs">
            <thead className="text-[10px] uppercase tracking-wider text-muted">
              <tr>
                <th className="px-3 py-2">Run</th>
                <th className="px-3 py-2">Symbol</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Agents</th>
                <th className="px-3 py-2 text-right">Updated</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.run_id} className="border-t border-border/60 hover:bg-surface-2">
                  <td className="px-3 py-2">
                    <Link href={`/research/${r.run_id}`} className="font-bold text-accent hover:underline">
                      #{r.run_id}
                    </Link>
                  </td>
                  <td className="px-3 py-2 font-bold text-heading">{r.symbol}</td>
                  <td className="px-3 py-2">{r.status}</td>
                  <td className="px-3 py-2">
                    {r.agents_done}/{Object.keys(AGENT_LABELS).length}
                  </td>
                  <td className="px-3 py-2 text-right text-muted tabular-nums">
                    {r.updated_at ? ageOf(r.updated_at) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
