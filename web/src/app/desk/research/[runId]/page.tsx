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
  type DebateRecord,
  type DecisionRecord,
  type EvidenceItem,
  type RiskReport,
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

function pct(x: number): string {
  return `${(x * 100).toFixed(0)}%`;
}

function ScoreBar({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex items-center gap-2 text-[11px]">
      <span className="w-14 shrink-0 text-muted">{label}</span>
      <div className="h-2 flex-1 overflow-hidden rounded-sm bg-surface-2">
        <div
          className={label === "Bull" ? "h-full bg-accent" : label === "Bear" ? "h-full bg-warn" : "h-full bg-border"}
          style={{ width: pct(value) }}
        />
      </div>
      <span className="w-10 text-right font-mono tabular-nums text-text">{pct(value)}</span>
    </div>
  );
}

function EvidenceList({ items, empty }: { items: EvidenceItem[]; empty: string }) {
  if (items.length === 0) return <p className="text-[11px] text-muted">{empty}</p>;
  return (
    <ul className="space-y-1">
      {items.map((i, idx) => (
        <li key={`${i.agent}-${idx}`} className="text-[11px] leading-relaxed">
          <span className="font-semibold text-heading">{AGENT_LABELS[i.agent]}</span>
          <span className="ml-1 font-mono text-[10px] text-muted">
            w {i.weight.toFixed(2)} · {i.data_quality}
            {i.discounted ? " · discounted" : ""}
          </span>
          <span className="ml-1 text-text">— {i.claim}</span>
        </li>
      ))}
    </ul>
  );
}

function DebatePanel({ d }: { d: DebateRecord }) {
  return (
    <section className="rounded-md border border-border bg-surface p-4 shadow-1">
      <h2 className="text-sm font-bold text-heading">Debate</h2>
      <p className="mt-1 text-[11px] text-muted">{d.summary}</p>
      <div className="mt-3 space-y-1">
        <ScoreBar label="Bull" value={d.scores.bull_share} />
        <ScoreBar label="Bear" value={d.scores.bear_share} />
        <ScoreBar label="Undecided" value={d.scores.neutral_share} />
      </div>
      <ol className="mt-3 space-y-2">
        {d.rounds.map((r) => (
          <li key={r.round} className="rounded-sm border border-border/60 p-2">
            <p className="text-[10px] uppercase tracking-wider text-muted">Round {r.round}</p>
            {[r.bull, r.bear].map((t) => (
              <p key={t.side} className="mt-1 text-[11px] leading-relaxed text-text">
                <span className="font-semibold uppercase text-muted">{t.side}:</span> {t.statement}
              </p>
            ))}
          </li>
        ))}
      </ol>
    </section>
  );
}

const RISK_STYLE: Record<string, string> = {
  pass: "border-accent/40 bg-accent/10 text-accent",
  warn: "border-warn/40 bg-warn/10 text-warn",
  fail: "border-warn bg-warn/20 text-warn",
  skip: "border-border bg-surface-2 text-muted",
};

function RiskPanel({ r }: { r: RiskReport }) {
  return (
    <section className="rounded-md border border-border bg-surface p-4 shadow-1">
      <h2 className="flex items-center gap-2 text-sm font-bold text-heading">
        Risk Manager
        <span className={`rounded-sm border px-2 py-0.5 text-[10px] uppercase tracking-wider ${RISK_STYLE[r.overall]}`}>
          {r.overall}{r.blocked ? " · blocked" : ""}
        </span>
      </h2>
      <dl className="mt-3 space-y-2">
        {r.checks.map((c) => (
          <div key={c.name} className="flex items-start gap-2 border-t border-border/50 pt-2 first:border-0 first:pt-0">
            <span className={`shrink-0 rounded-sm border px-1.5 py-0.5 text-[10px] uppercase ${RISK_STYLE[c.status]}`}>
              {c.status}
            </span>
            <div>
              <dt className="text-[11px] font-semibold text-heading">{c.name.replaceAll("_", " ")}</dt>
              <dd className="text-[11px] text-muted">{c.detail}</dd>
            </div>
          </div>
        ))}
      </dl>
    </section>
  );
}

function DecisionPanel({ d }: { d: DecisionRecord }) {
  return (
    <section className={`rounded-md border p-4 shadow-1 ${d.action === "blocked" ? "border-warn bg-warn/5" : "border-border bg-surface"}`}>
      <h2 className="flex flex-wrap items-center gap-2 text-sm font-bold text-heading">
        CIO Decision
        <span className="rounded-sm border border-border bg-surface-2 px-2 py-0.5 text-[10px] uppercase tracking-wider text-muted">
          {d.verdict} · {d.action}
        </span>
        <span className="ml-auto font-mono text-[10px] text-muted tabular-nums">
          score {d.score >= 0 ? "+" : ""}{d.score.toFixed(2)} · conf {pct(d.confidence)} · {d.mode}
        </span>
      </h2>
      <p className="mt-2 text-xs leading-relaxed text-text">{d.summary}</p>
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <div>
          <p className="text-[10px] uppercase tracking-wider text-muted">Rationale (evidence for)</p>
          <div className="mt-1">
            <EvidenceList items={d.rationale} empty="No weighted evidence supports the verdict." />
          </div>
        </div>
        <div>
          <p className="text-[10px] uppercase tracking-wider text-muted">Dissent (evidence against)</p>
          <div className="mt-1">
            <EvidenceList items={d.dissent} empty="No weighted evidence against the verdict." />
          </div>
        </div>
      </div>
      {d.risk_blockers.length > 0 ? (
        <p className="mt-3 text-[11px] text-warn">Risk blockers: {d.risk_blockers.join(", ")}</p>
      ) : null}
    </section>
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
          <Link href="/desk/research" className="hover:text-text">Research</Link> · Run #{run.run_id}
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

      {run.decision ? <DecisionPanel d={run.decision} /> : null}
      {run.risk ? <RiskPanel r={run.risk} /> : null}
      {run.debate ? <DebatePanel d={run.debate} /> : null}

      <div className="grid gap-4 lg:grid-cols-2">
        {run.reports.map((r) => (
          <ReportCard key={r.agent} r={r} />
        ))}
      </div>

      <p className="text-[11px] leading-relaxed text-muted">
        Research output is informational only. Reports are computed from labeled market data
        (live Coinbase API rows or discovery snapshots — see each badge). Trading is never part of
        a research run, and this manager holds no keys and never signs; swaps are prepared for your
        own wallet to sign. Stances are not investment advice.
      </p>
    </div>
  );
}
