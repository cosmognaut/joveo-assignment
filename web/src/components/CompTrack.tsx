import { formatCurrency } from "../lib/api";
import type { ComputedStats } from "../types/vedette";
import { StatusPill, type PillTone } from "./Brand";

function confidenceTone(conf: ComputedStats["pay_confidence"]): PillTone {
  if (conf === "High") return "emerald";
  if (conf === "Medium") return "amber";
  return "rose";
}

export function CompTrack({ stats }: { stats: ComputedStats }) {
  const { median, p25, p75, target_currency, disclosure_rate, disclosed_count, pay_confidence } =
    stats;

  const pctDisclosure = `${(disclosure_rate * 100).toFixed(1)}%`;

  if (median === null) {
    return (
      <div className="flex h-full flex-col justify-between">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <span className="text-[11px] font-medium uppercase tracking-wider text-slate-300">
              Annualized Compensation Band
            </span>
            <p className="mt-1.5 text-sm font-medium text-slate-200">
              Not disclosed (insufficient salary data)
            </p>
          </div>
          <StatusPill tone={confidenceTone(pay_confidence)} dot microTag>
            {pay_confidence} pay confidence
          </StatusPill>
        </div>

        <div className="mt-5 rounded-xl bg-[#1A244A] px-4 py-4">
          <div className="h-2.5 w-full rounded-md bg-white/10" />
          <div className="mt-3 flex items-center justify-between text-xs text-slate-200">
            <span>No verified salary samples passed USD bounds</span>
            <span className="font-mono-num text-white">
              Disclosure: {pctDisclosure} ({disclosed_count})
            </span>
          </div>
        </div>
      </div>
    );
  }

  const low = p25 ?? median;
  const high = p75 ?? median;
  const span = high - low;
  const pad = span > 0 ? span * 0.25 : Math.max(median * 0.15, 1);
  const minDomain = Math.max(0, low - pad);
  const maxDomain = high + pad;
  const domainSpan = Math.max(maxDomain - minDomain, 1);

  const toPct = (v: number) => Math.max(4, Math.min(96, ((v - minDomain) / domainSpan) * 100));
  const leftPct = toPct(low);
  const rightPct = toPct(high);
  const medPct = toPct(median);

  return (
    <div className="flex h-full flex-col justify-between">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <span className="text-[11px] font-medium uppercase tracking-wider text-slate-300">
            Annualized Compensation Band ({target_currency})
          </span>
          <div className="mt-1 flex flex-wrap items-baseline gap-2.5">
            <span className="font-mono-num text-2xl font-medium tracking-tight text-white">
              {formatCurrency(median, target_currency)}
            </span>
            <span className="text-xs font-medium text-slate-200">median</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <span className="font-mono-num rounded-md bg-[#1A244A] px-2 py-0.5 text-[11px] font-medium text-slate-200">
            Disclosure {pctDisclosure} · n={disclosed_count}
          </span>
          <StatusPill tone={confidenceTone(pay_confidence)} dot microTag>
            {pay_confidence} pay confidence
          </StatusPill>
        </div>
      </div>

      {/* Pave-style horizontal percentile track */}
      <div className="mt-6">
        <div className="relative h-8">
          {/* Baseline rail */}
          <div className="absolute top-3.5 right-0 left-0 h-2 rounded-md bg-white/10" />

          {/* Interquartile range bar (P25 -> P75) */}
          <div
            className="animate-pave-bar absolute top-3 h-3 rounded-md bg-gradient-to-r from-[#78C7FF] via-[#3B82F6] to-[#2563FF] shadow-[0_0_20px_rgba(37,99,255,0.45)]"
            style={{
              left: `${leftPct}%`,
              width: `${Math.max(rightPct - leftPct, 2)}%`,
            }}
          />

          {/* P25 tick */}
          <div
            className="absolute top-2 h-5 w-[2px] -translate-x-1/2 rounded-sm bg-white/85"
            style={{ left: `${leftPct}%` }}
            title={`P25: ${formatCurrency(low, target_currency)}`}
          />

          {/* Median prominent marker */}
          <div
            className="absolute top-1.5 flex -translate-x-1/2 flex-col items-center"
            style={{ left: `${medPct}%` }}
            title={`Median: ${formatCurrency(median, target_currency)}`}
          >
            <span className="h-5 w-5 rounded-full border-2 border-white bg-[#F3F76F] shadow-[0_2px_10px_rgba(243,247,111,0.55)]" />
          </div>

          {/* P75 tick */}
          <div
            className="absolute top-2 h-5 w-[2px] -translate-x-1/2 rounded-sm bg-white/85"
            style={{ left: `${rightPct}%` }}
            title={`P75: ${formatCurrency(high, target_currency)}`}
          />
        </div>

        <div className="mt-2 grid grid-cols-3 gap-2 pt-2.5 text-xs">
          <div>
            <span className="block text-[10px] font-medium uppercase tracking-wider text-slate-300">
              P25 Floor
            </span>
            <span className="font-mono-num font-medium text-white">
              {formatCurrency(low, target_currency)}
            </span>
          </div>
          <div className="text-center">
            <span className="block text-[10px] font-medium uppercase tracking-wider text-[#F3F76F]">
              Median (P50)
            </span>
            <span className="font-mono-num font-medium text-[#F3F76F]">
              {formatCurrency(median, target_currency)}
            </span>
          </div>
          <div className="text-right">
            <span className="block text-[10px] font-medium uppercase tracking-wider text-slate-300">
              P75 Ceiling
            </span>
            <span className="font-mono-num font-medium text-white">
              {formatCurrency(high, target_currency)}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
