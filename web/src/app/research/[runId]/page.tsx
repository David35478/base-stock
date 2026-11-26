"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ErrorBox, Skeleton } from "../../components";
import { ageOf } from "@/lib/api";
import {
  AGENT_LABELS,
  QUALITY_STYLE,
  STANCE_LABEL,
  getRun,
  type AgentReport,
} from "@/lib/research";

function QualityBadge({ q }: { q: AgentReport["data_quality"] }) {
  return (
    <span
      className={`inline-block rounded-sm border px-2 py-0.5 text-[10px] uppercase tracking-wider ${QUALITY_STYLE[q]}`}
      title={`Data quality: ${q}`}
    >
      {q === "unavailable" ? "no data" : q}
    </span>
  );
}

function ReportCard({ r }: { r: AgentReport }) {
  const metricEntries = Object.entries(r.metrics).filter(
    ([k]) => k !== "risk_flags" && k !== "challenges"
  );
  return (
    <article className="rounded-md border border-border bg-surface p-4 shadow-1">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-bold text-heading">{AGENT_LABELS[r.agent]}</h2>
        <QualityBadge q={r.data_quality} />
        <span className="rounded-sm border border-border bg-surface-2 px-2 py-0.5 text-[10px] text-muted">
          {STANCE_LABEL[r.stance]}
        </span>
        <span className="ml-auto text-[10px] text-muted tabular-nums">
          confidence {(r.confidence * 100).toFixed(0)}% · {r.mode}
          {r.model ? ` (${r.model})` : ""}
        </span>
      </div>
      <p className="mt-2 text-xs leading-relaxed text-text">{r.summary}</p>
      <ul className="mt-2 list-disc space-y-1 pl-4 text-[11px] leading-relaxed text-muted">
        {r.findings.map((f, i) => (
          <li key={i}>{f}</li>
        ))}
      </ul>
      {metricEntries.length > 0 ? (
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-[11px] md:grid-cols-3">
          {metricEntries.map(([k, v]) => (
            <div key={k} className="flex justify-between gap-2 border-t border-border/50 pt-1">
              <dt className="text-muted">{k.replaceAll("_", " ")}</dt>
              <dd className="text-right font-mono text-text tabular-nums">
                {v === null ? "—" : String(v)}
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
      <footer className="mt-3 border-t border-border/50 pt-2">
        <p className="text-[10px] uppercase tracking-wider text-muted">Sources</p>
        {r.sources.length === 0 ? (
          <p className="mt-1 text-[11px] text-warn">
            No sources — this agent made no claims.
          </p>
        ) : (
          <ul className="mt-1 space-y-0.5 text-[10px] text-muted">
            {r.sources.map((s, i) => (
              <li key={i} className="font-mono">
                {s.dataset} · {s.ref} · {s.source_system}
                {s.fetched_at ? ` · ${ageOf(s.fetched_at)}` : ""}
              </li>
            ))}
          </ul>
        )}
      </footer>
    </article>
  );
}

export default function RunDetailPage() {
  const params = useParams<{ runId: string }>();
  const runId = Number(params?.runId);
  const [run, setRun] = useState<Awaited<ReturnType<typeof getRun>> | null>(null);
  const [error, setError] = useState<string | null>(null);

  function load() {
    getRun(runId)
      .then(setRun)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "request failed"));
  }
  useEffect(load, [runId]);
  useEffect(() => {
    if (run?.status === "running") {
      const t = setTimeout(load, 1500);
      return () => clearTimeout(t);
    }
  }, [run]);

  if (error) return <ErrorBox message={error} onRetry={load} />;
  if (!run) return <Skeleton rows={6} />;

  const worst = run.reports.some((r) => r.data_quality === "unavailable")
    ? "unavailable"
    : run.reports.some((r) => r.data_quality === "stale")
      ? "stale"
      : run.reports.every((r) => r.data_quality === "live")
        ? "live"
        : "snapshot";

  return (
    <div className="space-y-4">
      <header>
        <p className="text-[10px] uppercase tracking-widest text-muted">
          <Link href="/research" className="hover:text-text">Research</Link> · Run #{run.run_id}
        </p>
        <h1 className="mt-1 flex flex-wrap items-center gap-2 text-2xl font-bold tracking-tight text-heading">
          {run.symbol}
          <QualityBadge q={worst} />
          <span className="rounded-sm border border-border bg-surface-2 px-2 py-0.5 text-[10px] uppercase tracking-wider text-muted">
            {run.status}
          </span>
        </h1>
        <p className="mt-1 font-mono text-[10px] text-muted">{run.asset_address}</p>
        {run.error ? <p className="mt-2 text-xs text-warn">Run error: {run.error}</p> : null}
      </header>

      <div className="grid gap-4 lg:grid-cols-2">
        {run.reports.map((r) => (
          <ReportCard key={r.agent} r={r} />
        ))}
      </div>

      <p className="text-[11px] leading-relaxed text-muted">
        Research output is informational only. Reports are computed from labeled market data
        (live Coinbase API rows or discovery snapshots — see each badge); no trading, custody or
        wallet keys are involved. Stances are not investment advice.
      </p>
    </div>
  );
}
