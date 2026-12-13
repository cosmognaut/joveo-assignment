import { DEMO_PRESETS } from "../lib/api";
import type { DemoPreset } from "../types/vedette";
import { Footer } from "../components/Brand";
import { Navbar } from "../components/Navbar";

interface BentoCardSpec {
  num: string;
  title: string;
  desc: string;
  cardClass: string;
  numClass: string;
  titleClass: string;
  bodyClass: string;
  graphic?: "intake" | "plan";
  ctaLabel?: string;
}

const BENTO_CARDS: BentoCardSpec[] = [
  {
    num: "01",
    title: "Intake & Clarify",
    desc: "Pauses ambiguous requests via LangGraph HITL to confirm seniority, metro, and work mode before spending API credits.",
    cardClass: "bg-[#2563FF]",
    numClass: "text-white/80",
    titleClass: "text-white",
    bodyClass: "text-white/85",
    graphic: "intake",
    ctaLabel: "Try HITL demo",
  },
  {
    num: "02",
    title: "Search Plan",
    desc: "Drafts editable title variants, local ISO currency, and search windows with optional human review before execution.",
    cardClass: "bg-[#A86BFF]",
    numClass: "text-[#0A0E1F]/70",
    titleClass: "text-[#0A0E1F]",
    bodyClass: "text-[#0A0E1F]/80",
    graphic: "plan",
    ctaLabel: "Open in workbench",
  },
  {
    num: "03",
    title: "Fetch & Broaden",
    desc: "Runs concurrent JSearch v2 calls and broadens thin result sets deterministically up to two retries.",
    cardClass: "bg-[#F3F76F]",
    numClass: "text-[#0A0E1F]/70",
    titleClass: "text-[#0A0E1F]",
    bodyClass: "text-[#0A0E1F]/80",
  },
  {
    num: "04",
    title: "Parallel Analysis",
    desc: "Fans out 10-posting chunks via Send() workers to verify role relevance and normalize industry skills.",
    cardClass: "bg-[#12D14B]",
    numClass: "text-[#0A0E1F]/75",
    titleClass: "text-[#0A0E1F]",
    bodyClass: "text-[#0A0E1F]/80",
  },
  {
    num: "05",
    title: "Stats & Brief",
    desc: "Computes live FX conversion, IQR outlier bounds, recency buckets, and confidence tiers purely in Python.",
    cardClass: "bg-[#2563FF]",
    numClass: "text-white/80",
    titleClass: "text-white",
    bodyClass: "text-white/85",
  },
];

function FlowConnector({ direction }: { direction: "right" | "left" | "down" }) {
  if (direction === "down") {
    return (
      <svg viewBox="0 0 24 36" className="h-9 w-6" fill="none" aria-hidden="true">
        <line
          x1="12"
          y1="2"
          x2="12"
          y2="28"
          stroke="rgba(255,255,255,0.4)"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
        <path
          d="M7 23 L12 29 L17 23"
          stroke="rgba(255,255,255,0.4)"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    );
  }

  if (direction === "left") {
    return (
      <svg viewBox="0 0 32 24" className="h-6 w-8" fill="none" aria-hidden="true">
        <line
          x1="28"
          y1="12"
          x2="6"
          y2="12"
          stroke="rgba(255,255,255,0.4)"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
        <path
          d="M11 7 L5 12 L11 17"
          stroke="rgba(255,255,255,0.4)"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    );
  }

  return (
    <svg viewBox="0 0 32 24" className="h-6 w-8" fill="none" aria-hidden="true">
      <line
        x1="4"
        y1="12"
        x2="26"
        y2="12"
        stroke="rgba(255,255,255,0.4)"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
      <path
        d="M21 7 L27 12 L21 17"
        stroke="rgba(255,255,255,0.4)"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function BentoGraphic({ type }: { type: "intake" | "plan" }) {
  if (type === "intake") {
    return (
      <div
        aria-hidden="true"
        className="mt-6 grid grid-cols-3 gap-2 rounded-xl bg-white/12 p-3 backdrop-blur-xs"
      >
        <div className="rounded-lg bg-white/15 px-2.5 py-2">
          <div className="text-[10px] font-medium text-white/75">Role</div>
          <div className="mt-0.5 truncate text-xs font-medium text-white">Engineer</div>
        </div>
        <div className="rounded-lg bg-white/15 px-2.5 py-2">
          <div className="text-[10px] font-medium text-white/75">Mode</div>
          <div className="font-mono-num mt-0.5 truncate text-xs font-medium text-[#F3F76F]">
            clarify
          </div>
        </div>
        <div className="rounded-lg bg-white/15 px-2.5 py-2">
          <div className="text-[10px] font-medium text-white/75">Credits</div>
          <div className="font-mono-num mt-0.5 truncate text-xs font-medium text-white">
            0 spent
          </div>
        </div>
      </div>
    );
  }

  return (
    <div
      aria-hidden="true"
      className="mt-6 grid grid-cols-3 gap-2 rounded-xl bg-[#0A0E1F]/10 p-3"
    >
      <div className="rounded-lg bg-white/35 px-2.5 py-2">
        <div className="text-[10px] font-medium text-[#0A0E1F]/70">Currency</div>
        <div className="font-mono-num mt-0.5 text-xs font-medium text-[#0A0E1F]">INR / USD</div>
      </div>
      <div className="rounded-lg bg-white/35 px-2.5 py-2">
        <div className="text-[10px] font-medium text-[#0A0E1F]/70">Window</div>
        <div className="font-mono-num mt-0.5 text-xs font-medium text-[#0A0E1F]">month</div>
      </div>
      <div className="rounded-lg bg-white/35 px-2.5 py-2">
        <div className="text-[10px] font-medium text-[#0A0E1F]/70">Variants</div>
        <div className="font-mono-num mt-0.5 text-xs font-medium text-[#0A0E1F]">3 titles</div>
      </div>
    </div>
  );
}

function BentoCard({
  card,
  onAction,
}: {
  card: BentoCardSpec;
  onAction?: () => void;
}) {
  return (
    <div className={`flex h-full flex-col justify-between rounded-[20px] p-6 md:p-7 ${card.cardClass}`}>
      <div>
        <div className="flex items-center justify-between gap-3">
          <span className={`font-mono-num text-xs font-semibold ${card.numClass}`}>
            {card.num}
          </span>
        </div>
        <h3 className={`mt-3 text-xl font-medium tracking-[-0.015em] ${card.titleClass}`}>
          {card.title}
        </h3>
        <p className={`mt-2 text-sm leading-relaxed ${card.bodyClass}`}>
          {card.desc}
        </p>
        {card.graphic ? <BentoGraphic type={card.graphic} /> : null}
      </div>

      {card.ctaLabel && onAction ? (
        <div className="mt-6">
          <button
            type="button"
            onClick={onAction}
            className="btn-pave btn-pave-secondary h-10 cursor-pointer px-5 text-xs"
          >
            {card.ctaLabel}
          </button>
        </div>
      ) : null}
    </div>
  );
}

export function LandingPage({
  onOpenWorkbench,
  onRunPreset,
}: {
  onOpenWorkbench: () => void;
  onRunPreset: (preset: DemoPreset) => void;
}) {
  return (
    <div className="flex min-h-screen flex-col bg-[#080C1F]">
      <Navbar
        page="landing"
        onGoHome={() => window.scrollTo({ top: 0, behavior: "smooth" })}
        onOpenWorkbench={onOpenWorkbench}
      />

      <main className="flex-1">
        {/* Top Hero Band: full-bleed icy aqua -> cobalt -> midnight navy */}
        <section className="bg-pave-hero-flow px-6 pt-32 pb-20 sm:pt-40 sm:pb-28">
          <div className="mx-auto max-w-6xl">
            <div className="mx-auto max-w-3xl text-center">
              <h1 className="text-center text-5xl font-medium leading-[1.06] tracking-[-0.03em] text-[#0A0E1F] md:text-[66px]">
                Meet vedette,
                <br />
                your AI talent market scout.
              </h1>

              <p className="mx-auto mt-5 max-w-xl text-center text-base font-medium leading-relaxed text-[#0A0E1F]/80 md:text-lg">
                Live hiring-market benchmarks, FX-normalized pay bands, and
                grounded briefs with human-in-the-loop control.
              </p>

              <div className="mt-8 flex justify-center">
                <button
                  type="button"
                  onClick={onOpenWorkbench}
                  className="btn-pave btn-pave-primary h-11 cursor-pointer px-6 text-[15px]"
                >
                  Launch vedette
                </button>
              </div>
            </div>
          </div>

          {/* 3-Card Dark Navy Hero Showcase Strip (borderless tonal elevation, full-viewport span) */}
          <div className="mx-auto mt-14 grid w-full max-w-[1480px] grid-cols-1 gap-5 lg:grid-cols-[1fr_1.28fr_1fr] lg:items-stretch lg:px-4">
              {/* Left Card: HITL Scope & Credit Guard */}
              <div className="flex flex-col rounded-[24px] bg-[#0B0F24] p-5 shadow-[0_24px_70px_rgba(6,10,36,0.48)] md:p-6">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-medium text-slate-300">
                    Pauses vague prompts
                  </span>
                  <span className="rounded-lg bg-[#1A244A] px-2.5 py-1 font-mono-num text-[11px] font-medium text-[#F3F76F]">
                    0 credits spent
                  </span>
                </div>

                <div className="mt-4 flex flex-1 flex-col justify-between rounded-2xl bg-gradient-to-b from-[#1D327A] to-[#132054] p-5">
                  <div>
                    <div className="text-xs font-medium text-slate-300">
                      Input received
                    </div>
                    <div className="mt-1 text-lg font-medium tracking-tight text-white">
                      “Engineer, Texas”
                    </div>

                    <div className="mt-5 space-y-2.5">
                      {[
                        { label: "Discipline", value: "Senior Backend" },
                        { label: "Metro", value: "Austin, TX" },
                        { label: "Work mode", value: "Hybrid" },
                      ].map((row) => (
                        <div
                          key={row.label}
                          className="flex items-center justify-between gap-2 rounded-xl bg-[#0B0F24]/55 px-3 py-2 text-xs"
                        >
                          <span className="text-slate-300">{row.label}</span>
                          <span className="font-medium text-white">{row.value}</span>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="mt-5 flex items-center justify-between gap-2 border-t border-white/10 pt-3.5 text-[11px]">
                    <span className="inline-flex items-center gap-1.5 font-medium text-[#72C2FF]">
                      <span className="h-1.5 w-1.5 rounded-full bg-[#72C2FF]" />
                      LangGraph HITL
                    </span>
                    <span className="font-mono-num text-slate-300">
                      max 3 questions
                    </span>
                  </div>
                </div>
              </div>

              {/* Center Card: Compensation & Market Benchmark */}
              <div className="flex flex-col rounded-[24px] bg-[#0B0F24] p-5 shadow-[0_30px_90px_rgba(6,10,36,0.58)] md:p-6">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="text-sm font-medium text-slate-300">
                    Helps with insights like
                  </span>
                  <div className="rounded-xl bg-[#2563FF] px-3.5 py-1.5 text-xs font-medium text-white sm:text-sm">
                    Senior Backend · Austin, TX · Hybrid
                  </div>
                </div>

                <div className="mt-4 flex flex-1 flex-col justify-between rounded-2xl bg-gradient-to-b from-[#1D327A] to-[#132054] p-6">
                  <div>
                    <div className="text-xs font-medium text-slate-300">
                      Suggested base pay
                    </div>
                    <div className="font-mono-num mt-1 text-3xl font-medium tracking-tight text-white md:text-4xl">
                      $145k–$175k
                    </div>
                  </div>

                  <div className="mt-6 space-y-5">
                    {/* Row 1: Market */}
                    <div>
                      <div className="mb-2 flex items-center justify-between text-xs font-medium">
                        <span className="text-slate-200">Market</span>
                        <span className="font-mono-num text-white">$125k–$190k</span>
                      </div>
                      <div className="relative h-3 w-full overflow-hidden rounded-md bg-white/10">
                        <div
                          className="animate-pave-bar relative h-full rounded-md bg-gradient-to-r from-[#72C2FF] via-[#3B82F6] to-[#2563FF]"
                          style={{ marginLeft: "8%", width: "84%" }}
                        >
                          <span className="absolute inset-y-0 left-[22%] w-[2px] bg-white/90" />
                          <span className="absolute inset-y-0 left-[54%] w-[2px] bg-white" />
                          <span className="absolute inset-y-0 left-[82%] w-[2px] bg-white/90" />
                        </div>
                      </div>
                      <div className="font-mono-num mt-1.5 flex justify-between px-[16%] text-[10px] font-medium text-slate-300">
                        <span>25th</span>
                        <span className="text-white">50th (median)</span>
                        <span>75th</span>
                      </div>
                    </div>

                    {/* Row 2: Remote listings */}
                    <div>
                      <div className="mb-2 flex items-center justify-between text-xs font-medium">
                        <span className="text-slate-200">Remote listings</span>
                        <span className="font-mono-num text-white">$140k–$180k</span>
                      </div>
                      <div className="relative h-2.5 w-full overflow-hidden rounded-md bg-white/10">
                        <div
                          className="animate-pave-bar relative h-full rounded-md bg-white/90"
                          style={{ marginLeft: "20%", width: "58%" }}
                        >
                          <span className="absolute inset-y-0 left-0 w-[2px] bg-[#0B0F24]" />
                          <span className="absolute inset-y-0 left-1/2 w-[2px] -translate-x-1/2 bg-[#2563FF]" />
                          <span className="absolute inset-y-0 right-0 w-[2px] bg-[#0B0F24]" />
                        </div>
                      </div>
                    </div>

                    {/* Row 3: Disclosed postings */}
                    <div>
                      <div className="mb-2 flex items-center justify-between text-xs font-medium">
                        <span className="text-slate-200">Disclosed postings</span>
                        <span className="font-mono-num text-slate-200">68% · n=34</span>
                      </div>
                      <div className="h-2.5 w-full overflow-hidden rounded-md bg-white/10">
                        <div
                          className="animate-pave-bar h-full rounded-md bg-[#3B82F6]/70"
                          style={{ width: "68%" }}
                        />
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              {/* Right Card: Deterministic Math & Provenance */}
              <div className="flex flex-col rounded-[24px] bg-[#0B0F24] p-5 shadow-[0_24px_70px_rgba(6,10,36,0.48)] md:p-6">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-medium text-slate-300">
                    Zero LLM math
                  </span>
                  <span className="rounded-lg bg-[#1A244A] px-2.5 py-1 font-mono-num text-[11px] font-medium text-[#4ADE80]">
                    GBP =&gt; USD
                  </span>
                </div>

                <div className="mt-4 flex flex-1 flex-col justify-between rounded-2xl bg-gradient-to-b from-[#1D327A] to-[#132054] p-5">
                  <div>
                    <div className="text-xs font-medium text-slate-300">
                      Registered Nurse · London
                    </div>
                    <div className="mt-1 flex items-baseline gap-2">
                      <span className="font-mono-num text-2xl font-medium tracking-tight text-white">
                        $76,362
                      </span>
                      <span className="text-xs text-slate-300">FX-adjusted</span>
                    </div>

                    <div className="mt-5 space-y-2.5">
                      {[
                        { label: "Outlier filter", value: "Tukey 1.5× IQR" },
                        { label: "Annualization", value: "40h/wk FTE" },
                        { label: "Pay fallback", value: "Regex text parse" },
                      ].map((row) => (
                        <div
                          key={row.label}
                          className="flex items-center justify-between gap-2 rounded-xl bg-[#0B0F24]/55 px-3 py-2 text-xs"
                        >
                          <span className="text-slate-300">{row.label}</span>
                          <span className="font-mono-num font-medium text-white">
                            {row.value}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="mt-5 flex items-center justify-between gap-2 border-t border-white/10 pt-3.5 text-[11px]">
                    <span className="inline-flex items-center gap-1.5 font-medium text-[#4ADE80]">
                      <span className="h-1.5 w-1.5 rounded-full bg-[#12D14B]" />
                      Deterministic Python
                    </span>
                    <span className="font-mono-num text-slate-300">
                      .md &amp; .json export
                    </span>
                  </div>
                </div>
              </div>
          </div>
        </section>

        {/* Lower Section: #080C1F Deep Midnight Navy + 2+3 Saturated Pave Bento */}
        <section id="how-it-works" className="bg-[#080C1F] px-6 pt-16 pb-12 sm:pt-24 sm:pb-16">
          <div className="mx-auto max-w-6xl">
            <div className="grid grid-cols-1 gap-6 md:grid-cols-12 md:items-start">
              <div className="md:col-span-6">
                <h2 className="max-w-md text-3xl font-medium leading-[1.12] tracking-[-0.025em] text-white md:text-4xl">
                  Dive deeper into how vedette works
                </h2>
              </div>
              <div className="md:col-span-6">
                <p className="text-sm font-normal leading-relaxed text-slate-300 md:text-base">
                  Every market brief flows through five verifiable LangGraph
                  stages: human scope confirmation, editable query planning,
                  concurrent JSearch extraction, and deterministic Python stats.
                </p>
              </div>
            </div>

            {/* Mobile sequential stack: 01 -> 05 */}
            <div className="mt-10 flex flex-col gap-4 md:hidden">
              {BENTO_CARDS.map((card, idx) => (
                <BentoCard
                  key={card.num}
                  card={card}
                  onAction={
                    idx === 0
                      ? () => onRunPreset(DEMO_PRESETS[1])
                      : idx === 1
                        ? onOpenWorkbench
                        : undefined
                  }
                />
              ))}
            </div>

            {/* Desktop 2-top + 3-bottom S-Flow */}
            <div className="mt-12 hidden flex-col md:flex">
              <div className="grid grid-cols-[1fr_32px_1fr] items-stretch">
                <BentoCard
                  card={BENTO_CARDS[0]}
                  onAction={() => onRunPreset(DEMO_PRESETS[1])}
                />
                <div className="flex items-center justify-center">
                  <FlowConnector direction="right" />
                </div>
                <BentoCard
                  card={BENTO_CARDS[1]}
                  onAction={onOpenWorkbench}
                />
              </div>

              <div className="grid h-10 grid-cols-[1fr_32px_1fr]">
                <div />
                <div />
                <div className="flex items-center justify-center">
                  <FlowConnector direction="down" />
                </div>
              </div>

              <div className="grid grid-cols-[1fr_32px_1fr_32px_1fr] items-stretch">
                <BentoCard card={BENTO_CARDS[4]} />
                <div className="flex items-center justify-center">
                  <FlowConnector direction="left" />
                </div>
                <BentoCard card={BENTO_CARDS[3]} />
                <div className="flex items-center justify-center">
                  <FlowConnector direction="left" />
                </div>
                <BentoCard card={BENTO_CARDS[2]} />
              </div>
            </div>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}
