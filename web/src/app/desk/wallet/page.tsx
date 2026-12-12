"use client";

import { useCallback, useEffect, useState } from "react";
import {
  api,
  useAccount,
  useConnect,
  useDisconnect,
  useSignMessage,
  type WalletStatus,
} from "../../wallet-provider";

const SYNC_MESSAGE = (address: string, ts: string) =>
  `Portfolio Manager: prove ownership of ${address} at ${ts}. Read-only tracking on Base. No trading, no transfers, no key access.`;

function fmtUsd(v: number | null) {
  if (v == null) return "—";
  return v.toLocaleString("en-US", { style: "currency", currency: "USD" });
}

function fmtTime(iso: string | null) {
  if (!iso) return "never";
  return new Date(iso).toISOString().replace("T", " ").slice(0, 16) + "Z";
}

export default function WalletPage() {
  const { address, isConnected } = useAccount();
  const { connect, connectors, isPending: connecting } = useConnect();
  const { disconnect } = useDisconnect();
  const { signMessageAsync } = useSignMessage();
  const [status, setStatus] = useState<WalletStatus | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setStatus(await api<WalletStatus>("/wallet/status"));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function run(label: string, fn: () => Promise<string>) {
    setBusy(label);
    setError(null);
    setNote(null);
    try {
      setNote(await fn());
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  const track = () =>
    run("track", async () => {
      const body = address ? { address } : await Promise.reject(new Error("wallet not connected"));
      await api("/wallet/connect", { method: "POST", body: JSON.stringify(body) });
      return `Tracking ${address} (unverified read-only). Sign a message to verify ownership.`;
    });

  const verify = () =>
    run("verify", async () => {
      const ts = new Date().toISOString();
      const message = SYNC_MESSAGE(address!, ts);
      const signature = await signMessageAsync({ message });
      await api("/wallet/connect", {
        method: "POST",
        body: JSON.stringify({ address, message, signature }),
      });
      return "Ownership verified by EIP-191 signature. Autopilot can now be enabled.";
    });

  const sync = () =>
    run("sync", async () => {
      const s = await api<WalletStatus>("/wallet/sync", { method: "POST" });
      return `Read ${s.positions} on-chain position(s), ${fmtUsd(s.total_value_usd)} tracked.`;
    });

  const toggleAutopilot = () =>
    run("autopilot", async () => {
      const s = await api<WalletStatus>("/wallet/autopilot", {
        method: "POST",
        body: JSON.stringify({
          enabled: !status?.autopilot,
          interval_minutes: status?.interval_minutes ?? 60,
        }),
      });
      return s.autopilot
        ? `Autopilot ON: the agent team re-scans every ${s.interval_minutes} min and files pending proposals. It never approves or executes — approval stays with you.`
        : "Autopilot OFF.";
    });

  const tracked = status?.address != null;
  const canVerify = tracked && isConnected && address?.toLowerCase() === status?.address;

  return (
    <div className="space-y-6">
      <header className="space-y-1">
        <p className="text-[10px] uppercase tracking-widest text-muted">
          Wallet · Base chain 8453 · Non-custodial
        </p>
        <h1 className="text-heading text-xl font-bold tracking-tight">Your Wallet</h1>
        <p className="max-w-[65ch] text-sm leading-relaxed text-muted">
          Connect a Base wallet and the agent team researches and monitors your real holdings.
          The manager never holds keys and never signs: it reads public balances, and any
          rebalance it proposes waits for your explicit approval and your own wallet's signature.
        </p>
      </header>

      {error && (
        <div role="alert" className="rounded-sm border border-danger/50 bg-danger/10 px-3 py-2 text-xs text-danger">
          {error}
        </div>
      )}
      {note && (
        <div role="status" className="rounded-sm border border-accent/50 bg-accent/10 px-3 py-2 text-xs text-accent">
          {note}
        </div>
      )}

      <section className="grid gap-4 md:grid-cols-2">
        <div className="rounded-sm border border-border bg-surface p-4">
          <h2 className="text-heading text-sm font-bold">1. Connect wallet</h2>
          {!isConnected ? (
            <div className="mt-3 flex flex-wrap gap-2">
              {connectors.map((c) => (
                <button
                  key={c.uid}
                  onClick={() => connect({ connector: c })}
                  disabled={connecting}
                  className="min-h-[44px] rounded-sm border border-border bg-surface-2 px-3 text-xs text-text transition-colors hover:border-accent hover:text-accent active:translate-y-px disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {c.name}
                </button>
              ))}
            </div>
          ) : (
            <div className="mt-3 space-y-3">
              <p className="text-xs text-muted">
                Connected:{" "}
                <span className="text-text">{address?.slice(0, 6)}…{address?.slice(-4)}</span>
              </p>
              <button
                onClick={() => disconnect()}
                className="min-h-[44px] rounded-sm border border-border px-3 text-xs text-muted transition-colors hover:text-text"
              >
                Disconnect
              </button>
            </div>
          )}
        </div>

        <div className="rounded-sm border border-border bg-surface p-4">
          <h2 className="text-heading text-sm font-bold">2. Track with the agent team</h2>
          <div className="mt-3 flex flex-wrap gap-2">
            <button
              onClick={track}
              disabled={!isConnected || busy !== null}
              className="min-h-[44px] rounded-sm bg-accent px-3 text-xs font-bold text-bg transition-opacity hover:opacity-90 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-40"
            >
              {busy === "track" ? "Tracking…" : "Track this wallet"}
            </button>
            <button
              onClick={verify}
              disabled={!canVerify || busy !== null || status?.verified}
              className="min-h-[44px] rounded-sm border border-border bg-surface-2 px-3 text-xs transition-colors hover:border-accent hover:text-accent disabled:cursor-not-allowed disabled:opacity-40"
            >
              {busy === "verify" ? "Waiting for signature…" : status?.verified ? "Verified ✓" : "Verify ownership (sign)"}
            </button>
            <button
              onClick={sync}
              disabled={!tracked || busy !== null}
              className="min-h-[44px] rounded-sm border border-border bg-surface-2 px-3 text-xs transition-colors hover:border-accent hover:text-accent disabled:cursor-not-allowed disabled:opacity-40"
            >
              {busy === "sync" ? "Reading chain…" : "Sync balances"}
            </button>
          </div>
        </div>
      </section>

      <section className="rounded-sm border border-border bg-surface p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-heading text-sm font-bold">3. Autopilot monitor</h2>
          <button
            onClick={toggleAutopilot}
            disabled={!tracked || !status?.verified || busy !== null}
            aria-pressed={status?.autopilot ?? false}
            className={`min-h-[44px] rounded-sm px-3 text-xs font-bold transition-opacity disabled:cursor-not-allowed disabled:opacity-40 ${
              status?.autopilot
                ? "border border-danger/60 bg-danger/10 text-danger hover:opacity-90"
                : "bg-accent text-bg hover:opacity-90"
            }`}
          >
            {busy === "autopilot" ? "Switching…" : status?.autopilot ? "Stop autopilot" : "Enable autopilot"}
          </button>
        </div>
        <p className="mt-2 max-w-[70ch] text-xs leading-relaxed text-muted">
          When enabled (requires verified ownership), the agent team re-reads your balances on a
          schedule, reruns research on drifted holdings, and files a{" "}
          <span className="text-warn">pending</span> rebalance proposal. Proposals are executed
          only after you approve them in Rebalancing — the agent cannot approve, and nothing moves
          until your own wallet signs the swap.
        </p>
      </section>

      {status?.address != null && (
        <section aria-label="Tracking status" className="rounded-sm border border-border bg-surface">
          <h2 className="border-b border-border px-4 py-3 text-heading text-sm font-bold">
            Tracked wallet
          </h2>
          <dl className="grid grid-cols-2 gap-px bg-border text-xs md:grid-cols-3">
            {[
              ["Address", `${status.address.slice(0, 6)}…${status.address.slice(-4)}`],
              ["Verified", status.verified ? "yes (signature)" : "no"],
              ["Positions", String(status.positions)],
              ["Tracked value", fmtUsd(status.total_value_usd)],
              ["Last sync", fmtTime(status.last_sync_at)],
              ["Last autopilot scan", fmtTime(status.last_scan_at)],
            ].map(([k, v]) => (
              <div key={k} className="bg-surface px-4 py-3">
                <dt className="text-[10px] uppercase tracking-widest text-muted">{k}</dt>
                <dd className="mt-1 text-text tabular-nums">{v}</dd>
              </div>
            ))}
          </dl>
          <p className="border-t border-border px-4 py-3 text-[10px] text-muted">
            {status.execution} · network {status.network}
          </p>
        </section>
      )}
    </div>
  );
}
