"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { ApiError, authHeaders } from "@/lib/api";

export function isUnauthorized(e: unknown): boolean {
  return e instanceof ApiError && e.status === 401;
}

export function NoWallet({ what = "your holdings" }: { what?: string }) {
  return (
    <div className="rounded-md border border-border bg-surface p-4 shadow-1">
      <p className="text-sm font-semibold text-heading">No wallet connected yet</p>
      <p className="mt-1 max-w-[60ch] text-xs leading-relaxed text-muted">
        Connect a Base wallet and sync its balances to see {what} here. Nothing is guessed in
        the meantime.
      </p>
      <Link
        href="/desk/wallet"
        className="mt-3 inline-flex min-h-11 items-center rounded-sm border border-border bg-surface-2 px-3 text-xs text-text hover:border-accent hover:text-accent"
      >
        Connect a wallet <span aria-hidden="true">→</span>
      </Link>
    </div>
  );
}

export function useApi<T>(path: string, refreshKey = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    authHeaders()
      .then((headers) => fetch(`${path}`, { cache: "no-store", headers }))
      .then(async (r) => {
        // 404 is an empty book, not a failure: a fresh personal book has no
        // holdings until the first sync or seeded position. 401 is the same
        // thing for a visitor who has not connected a wallet yet.
        if (r.status === 404 || r.status === 401) return null;
        if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
        return r.json();
      })
      .then((j) => alive && (setData(j), setError(null)))
      .catch((e: unknown) => alive && setError(e instanceof Error ? e.message : "request failed"))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [path, refreshKey]);

  return { data, error, loading };
}

export function Skeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-2" role="status" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="h-8 animate-pulse rounded-sm bg-surface-2" style={{ width: `${92 - i * 7}%` }} />
      ))}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="rounded-sm border border-danger/40 bg-danger/10 p-4 text-sm text-text">
      <p className="text-danger">Data unavailable: {message}</p>
      <p className="mt-1 text-xs text-muted">
        The service did not answer. Live data is never fabricated here.
      </p>
      {onRetry ? (
        <button onClick={onRetry} className="mt-3 rounded-sm border border-border px-3 py-2 text-xs hover:bg-surface-2">
          Retry
        </button>
      ) : null}
    </div>
  );
}
