import { useState } from "react";
import {
  AlertTriangle,
  Award,
  Check,
  Copy,
  Download,
  FileJson,
  Info,
  Sparkles,
} from "lucide-react";
import type { BriefJson, ComputedStats, ConfidenceTier, HiringOutlook, NamedCount } from "../types/vedette";
import { StatusPill, type PillTone } from "./Brand";
import { CompTrack } from "./CompTrack";

function outlookTone(outlook: HiringOutlook): PillTone {
  if (outlook === "Favourable") return "emerald";
  if (outlook === "Competitive") return "amber";
  return "rose";
}

function confidenceTone(conf: ConfidenceTier): PillTone {
  if (conf === "High") return "emerald";
  if (conf === "Medium") return "amber";
  return "rose";
}

function downloadBlob(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function HorizontalBarList({
  title,
  items,
  emptyLabel,
  barColor,
  className = "",
}: {
  title: string;
  items: NamedCount[];
  emptyLabel: string;
  barColor: string;
  className?: string;
}) {
  const max = Math.max(...items.map((i) => i.count), 1);

  return (
    <div className={`min-w-0 rounded-2xl bg-[#121936] p-5 ${className}`}>
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-medium text-white">{title}</h3>
        <span className="font-mono-num shrink-0 text-[11px] text-slate-300">
          {items.length} tracked
        </span>
      </div>

      {items.length === 0 ? (
        <p className="mt-4 text-xs text-slate-200">{emptyLabel}</p>
      ) : (
        <div className="mt-4 space-y-2.5">
          {items.map((item) => {
            const pct = Math.max(6, Math.round((item.count / max) * 100));
            return (
              <div key={item.name} className="space-y-1">
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="truncate font-medium text-slate-100">{item.name}</span>
                  <span className="font-mono-num shrink-0 text-slate-200">{item.count}</span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-sm bg-[#1A244A]">
                  <div
                    className={`animate-pave-bar h-full rounded-sm ${barColor}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function BriefCanvas({
  briefJson,
  briefMarkdown,
  stats,
  apiWarnings,
  threadId,
}: {
  briefJson: BriefJson;
  briefMarkdown: string | null;
  stats: ComputedStats;
  apiWarnings: string[];
  threadId: string | null;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopyMd = async () => {
    if (!briefMarkdown) return;
    try {
      await navigator.clipboard.writeText(briefMarkdown);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // clipboard blocked
    }
  };

  const fileSlug = `${briefJson.role}-${briefJson.location}`
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "") || (threadId ?? "brief");

  const rec = stats.recency;
  const recTotal = Math.max(
    rec.days_0_7 + rec.days_8_14 + rec.days_15_30 + rec.older_than_30d + rec.unknown,
    1,
  );
  const matchPct =
    stats.total_fetched > 0
      ? Math.min(100, Math.max(0, Math.round((stats.relevant_count / stats.total_fetched) * 100)))
      : 0;
  const fresh7dPct =
    stats.relevant_count > 0 ? Math.round((rec.days_0_7 / stats.relevant_count) * 100) : 0;
  const volToneClass =
    stats.volume_confidence === "High"
      ? { text: "text-[#4ADE80]", dot: "bg-[#12D14B]" }
      : stats.volume_confidence === "Medium"
        ? { text: "text-[#F3F76F]", dot: "bg-[#F3F76F]" }
        : { text: "text-[#FDA4AF]", dot: "bg-[#FB7185]" };
  const recSegments = [
    { label: "0-7d", count: rec.days_0_7, color: "#2563FF" },
    { label: "8-14d", count: rec.days_8_14, color: "#72C2FF" },
    { label: "15-30d", count: rec.days_15_30, color: "#A86BFF" },
    { label: "30d+", count: rec.older_than_30d, color: "#64748B" },
    { label: "Unknown", count: rec.unknown, color: "#334155" },
  ];

  const outlookBorderClass =
    briefJson.hiring_outlook === "Favourable"
      ? "border-[#12D14B]/70"
      : briefJson.hiring_outlook === "Competitive"
        ? "border-[#F3F76F]/70"
        : "border-[#FB7185]/70";

  return (
    <div className="space-y-5">
      {/* Executive Header */}
      <section className="rounded-2xl bg-[#121936] p-6 sm:p-7">
        <div className="flex flex-col justify-between gap-4 md:flex-row md:items-start">
          <div className="min-w-0 space-y-2.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <StatusPill tone={outlookTone(briefJson.hiring_outlook)} dot microTag>
                {briefJson.hiring_outlook}
              </StatusPill>
              <span className="text-xs font-medium text-slate-200">
                {briefJson.location}
              </span>
              {threadId ? (
                <span className="font-mono-num text-[11px] text-slate-300">
                  · {threadId.slice(0, 8)}
                </span>
              ) : null}
            </div>
            <h1 className="text-3xl font-medium tracking-[-0.025em] text-white [overflow-wrap:anywhere] sm:text-4xl">
              {briefJson.role}
            </h1>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-2">
            {briefMarkdown ? (
              <button
                type="button"
                onClick={handleCopyMd}
                className="btn-pave btn-pave-dark inline-flex h-9 cursor-pointer items-center gap-1.5 px-3.5 text-xs"
              >
                {copied ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-[#12D14B]" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5 text-slate-300" />
                    Copy Markdown
                  </>
                )}
              </button>
            ) : null}
            {briefMarkdown ? (
              <button
                type="button"
                onClick={() =>
                  downloadBlob(`vedette-${fileSlug}.md`, briefMarkdown, "text/markdown;charset=utf-8")
                }
                className="btn-pave btn-pave-dark inline-flex h-9 cursor-pointer items-center gap-1.5 px-3.5 text-xs"
              >
                <Download className="h-3.5 w-3.5 text-slate-300" />
                .md
              </button>
            ) : null}
            <button
              type="button"
              onClick={() =>
                downloadBlob(
                  `vedette-${fileSlug}.json`,
                  JSON.stringify({ brief: briefJson, stats }, null, 2),
                  "application/json;charset=utf-8",
                )
              }
              className="btn-pave btn-pave-dark inline-flex h-9 cursor-pointer items-center gap-1.5 px-3.5 text-xs"
            >
              <FileJson className="h-3.5 w-3.5 text-slate-300" />
              .json
            </button>
          </div>
        </div>

        <div className="mt-5 grid grid-cols-1 gap-5 border-t border-white/[0.08] pt-5 lg:grid-cols-12">
          <div className={briefJson.hiring_outlook_reason ? "min-w-0 lg:col-span-7" : "min-w-0 lg:col-span-12"}>
            <span className="block text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Executive Summary
            </span>
            <p className="mt-2 max-w-[68ch] text-[15px] leading-[1.68] text-slate-100 [overflow-wrap:anywhere]">
              {briefJson.summary}
            </p>
          </div>

          {briefJson.hiring_outlook_reason ? (
            <div
              className={`min-w-0 rounded-xl border-l-2 bg-[#1A244A]/80 p-4 lg:col-span-5 ${outlookBorderClass}`}
            >
              <span className="block text-[11px] font-medium uppercase tracking-wider text-slate-300">
                Outlook Rationale
              </span>
              <p className="mt-1.5 text-[13px] leading-[1.6] text-slate-200 [overflow-wrap:anywhere]">
                {briefJson.hiring_outlook_reason}
              </p>
            </div>
          ) : null}
        </div>
      </section>

      {/* 4-Card KPI & Benchmark Strip */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-5">
        <div className="min-w-0 rounded-2xl bg-[#121936] p-5 lg:col-span-2">
          <CompTrack stats={stats} />
        </div>

        <div className="flex min-w-0 flex-col justify-between space-y-4 rounded-2xl bg-[#121936] p-5">
          <div className="space-y-3">
            <div>
              <span className="text-[11px] font-medium uppercase tracking-wider text-slate-300">
                Market Demand
              </span>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="font-mono-num text-3xl font-medium tracking-tight text-white">
                  {stats.relevant_count}
                </span>
                <span className="text-sm text-slate-300">relevant</span>
              </div>
              <p className="mt-1 font-mono-num text-xs text-slate-300">
                of {stats.total_fetched} fetched · {matchPct}% match
              </p>
            </div>

            <div
              className="flex h-2.5 w-full overflow-hidden rounded-md bg-[#1A244A]"
              title={`${matchPct}% match (${stats.relevant_count} of ${stats.total_fetched} fetched)`}
            >
              <div
                className="animate-pave-bar h-full rounded-md bg-[#2563FF]"
                style={{ width: `${matchPct}%` }}
              />
            </div>
          </div>

          <span
            className={`inline-flex w-fit whitespace-nowrap items-center gap-1.5 rounded-md bg-[#1A244A] px-2.5 py-1 text-xs font-medium ${volToneClass.text}`}
          >
            <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${volToneClass.dot}`} />
            {stats.volume_confidence} confidence
          </span>
        </div>

        <div className="flex min-w-0 flex-col space-y-4 rounded-2xl bg-[#121936] p-5">
          <div>
            <span className="text-[11px] font-medium uppercase tracking-wider text-slate-300">
              Posting Recency
            </span>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="text-3xl font-medium font-mono tabular-nums tracking-tight text-white">
                {fresh7dPct}%
              </span>
              <span className="text-sm text-slate-300">in last 7d</span>
            </div>
            <p className="mt-1 font-mono-num text-xs text-slate-300">
              {rec.days_0_7} of {stats.relevant_count} relevant listings
            </p>
          </div>

          <div className="flex h-2.5 w-full overflow-hidden rounded-md bg-[#1A244A]">
            {recSegments.map((seg) =>
              seg.count > 0 ? (
                <div
                  key={seg.label}
                  style={{
                    width: `${(seg.count / recTotal) * 100}%`,
                    backgroundColor: seg.color,
                  }}
                  title={`${seg.label}: ${seg.count}`}
                />
              ) : null,
            )}
          </div>

          <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-[11px]">
            {recSegments.map((seg) => (
              <div key={seg.label} className="flex items-center justify-between gap-1">
                <span className="inline-flex items-center gap-1.5 text-slate-200">
                  <span
                    className="h-2 w-2 rounded-full"
                    style={{ backgroundColor: seg.color }}
                  />
                  {seg.label}
                </span>
                <span className="font-mono-num font-medium text-white">{seg.count}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="flex min-w-0 flex-col justify-between rounded-2xl bg-[#121936] p-5">
          <div>
            <span className="text-[11px] font-medium uppercase tracking-wider text-slate-300">
              Positioning &amp; Channels
            </span>
            <p className="mt-1.5 text-sm font-medium text-white [overflow-wrap:anywhere]">
              {briefJson.recommendations.suggested_job_title || briefJson.role}
            </p>
            <span className="mt-0.5 block text-[11px] text-slate-300">
              Suggested market title
            </span>
          </div>
          <div className="mt-4 flex flex-wrap gap-1.5">
            {stats.publishers.length > 0 ? (
              stats.publishers.slice(0, 4).map((pub) => (
                <span
                  key={pub.name}
                  className="inline-flex items-center gap-1 rounded-md bg-[#1A244A] px-2 py-0.5 text-[11px] font-medium text-slate-200"
                >
                  {pub.name}
                  <span className="font-mono-num text-slate-300">{pub.count}</span>
                </span>
              ))
            ) : (
              <span className="text-xs text-slate-200">No channel data</span>
            )}
          </div>
        </div>
      </section>

      {/* Key Insights (compact 2-column grid) */}
      <section className="rounded-2xl bg-[#121936] p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-1">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-[#72C2FF]" />
            <h2 className="text-sm font-medium text-white">Key Insights</h2>
          </div>
          <span className="text-[11px] text-slate-300">
            Confidence resolved deterministically
          </span>
        </div>

        {briefJson.insights.length === 0 ? (
          <p className="mt-4 text-xs text-slate-200">
            No grounded insights generated for this sample.
          </p>
        ) : (
          <ul className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
            {briefJson.insights.map((insight, idx) => {
              const spanOddLast =
                briefJson.insights.length % 2 === 1 && idx === briefJson.insights.length - 1;
              return (
                <li
                  key={idx}
                  className={`flex min-w-0 flex-col justify-between rounded-xl bg-[#1A244A] p-3.5 ${
                    spanOddLast ? "md:col-span-2" : ""
                  }`}
                >
                  <p className="text-sm leading-snug text-slate-100 [overflow-wrap:anywhere]">
                    {insight.claim}
                  </p>
                  <div className="mt-2.5 flex flex-wrap items-center gap-2">
                    <StatusPill tone={confidenceTone(insight.confidence)} dot microTag>
                      {insight.confidence} confidence
                    </StatusPill>
                    <span className="rounded-md bg-[#2563FF]/25 px-2 py-0.5 text-[11px] font-medium text-[#93C5FD]">
                      {insight.basis === "pay" ? "Pay" : "Volume"} basis
                    </span>
                    <span className="font-mono-num rounded-md bg-white/10 px-2 py-0.5 text-[11px] font-medium text-slate-200">
                      n={insight.evidence_count}
                    </span>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {/* 3-Column Market Breakdown & Methodology */}
      <section className="grid grid-cols-1 gap-5 md:grid-cols-2 lg:grid-cols-12 lg:items-start">
        <div className="min-w-0 lg:col-span-4">
          <HorizontalBarList
            title="Top Skills"
            items={stats.top_skills}
            emptyLabel="No verified skills extracted."
            barColor="bg-[#2563FF]"
          />
        </div>

        <div className="min-w-0 lg:col-span-4">
          <HorizontalBarList
            title="Top Hiring Employers"
            items={stats.top_employers}
            emptyLabel="No employers recorded."
            barColor="bg-[#A86BFF]"
          />
        </div>

        <div className="flex min-w-0 flex-col gap-5 md:col-span-2 lg:col-span-4">
          <div className="rounded-2xl bg-[#121936] p-5">
            <div className="flex items-center gap-2 pb-1">
              <Award className="h-4 w-4 text-[#12D14B]" />
              <h2 className="text-sm font-medium text-white">Common Benefits</h2>
            </div>
            {stats.top_benefits.length === 0 ? (
              <p className="mt-4 text-xs text-slate-200">
                No structured benefits disclosed across matching postings.
              </p>
            ) : (
              <div className="mt-4 flex flex-wrap gap-2">
                {stats.top_benefits.map((benefit) => (
                  <span
                    key={benefit.name}
                    className="inline-flex items-center gap-1.5 rounded-md bg-[#1A244A] px-2.5 py-1 text-xs font-medium text-slate-100"
                  >
                    {benefit.name}
                    <span className="font-mono-num text-[11px] text-slate-300">
                      {benefit.count}
                    </span>
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="min-w-0 overflow-hidden rounded-2xl bg-[#121936] p-5">
            <div className="flex items-center gap-2 pb-1">
              <Info className="h-4 w-4 text-slate-300" />
              <h2 className="text-sm font-medium text-white">
                Methodology &amp; Trust
              </h2>
            </div>

            <div className="mt-4 grid grid-cols-2 gap-3">
              <div className="rounded-xl bg-[#1A244A] p-3">
                <span className="block text-[10px] font-medium uppercase tracking-wider text-slate-300">
                  Outliers Dropped
                </span>
                <span className="font-mono-num mt-1 block text-lg font-medium text-white">
                  {stats.outliers_dropped}
                </span>
              </div>
              <div className="rounded-xl bg-[#1A244A] p-3">
                <span className="block text-[10px] font-medium uppercase tracking-wider text-slate-300">
                  Currency Inferred
                </span>
                <span className="font-mono-num mt-1 block text-lg font-medium text-white">
                  {stats.currency_inferred ? "Yes" : "No"}
                </span>
              </div>
            </div>

            {stats.assumptions.length > 0 ? (
              <div className="mt-4 min-w-0">
                <span className="text-[11px] font-medium uppercase tracking-wider text-slate-300">
                  Statistical Assumptions
                </span>
                <ul className="mt-2 space-y-1.5 text-xs text-slate-200">
                  {stats.assumptions.map((assumption, idx) => {
                    const display = assumption.replace(
                      /\bposting ([A-Za-z0-9+/=_-]{25,})\b/g,
                      (_, id: string) => `posting ${id.slice(0, 8)}…${id.slice(-4)}`,
                    );
                    return (
                      <li key={idx} className="flex min-w-0 items-start gap-2">
                        <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-slate-300" />
                        <span className="min-w-0 [overflow-wrap:anywhere]">{display}</span>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ) : null}

            {apiWarnings.length > 0 ? (
              <div className="mt-4 min-w-0 rounded-xl bg-amber-500/15 p-3">
                <div className="flex items-center gap-1.5 text-xs font-medium text-amber-200">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                  API Warnings
                </div>
                <ul className="mt-1.5 space-y-1 text-xs text-amber-200">
                  {apiWarnings.map((warning, idx) => (
                    <li key={idx} className="[overflow-wrap:anywhere]">
                      {warning}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        </div>
      </section>
    </div>
  );
}
