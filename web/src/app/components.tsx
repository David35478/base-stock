"use client";

import { useEffect, useState } from "react";

import { authHeaders } from "@/lib/api";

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
        // holdings until the first sync or seeded position.
        if (r.status === 404) return null;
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
        The API on port 8000 may be down. Live data is never fabricated here.
      </p>
      {onRetry ? (
        <button onClick={onRetry} className="mt-3 rounded-sm border border-border px-3 py-2 text-xs hover:bg-surface-2">
          Retry
        </button>
      ) : null}
    </div>
  );
}
