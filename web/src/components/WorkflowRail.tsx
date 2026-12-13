import { useState, type ReactNode } from "react";
import { StatusPill, type PillTone } from "./Brand";

export type RunPhase = "idle" | "running" | "interrupted" | "completed" | "error";

type StageStatus = "completed" | "running" | "needs_input" | "skipped" | "pending";

interface StageView {
  num: string;
  title: string;
  status: StageStatus;
  detail: string;
  cardBg: string;
  inkMode: "light-on-dark" | "dark-on-bright";
}

function statusDisplay(status: StageStatus): {
  label: string;
  dotColor: string;
  pulse: boolean;
} {
  switch (status) {
    case "completed":
      return { label: "Completed", dotColor: "bg-[#12D14B]", pulse: false };
    case "running":
      return { label: "Running", dotColor: "bg-white", pulse: true };
    case "needs_input":
      return { label: "Needs Input", dotColor: "bg-[#F3F76F]", pulse: true };
    case "skipped":
      return { label: "Skipped", dotColor: "bg-current opacity-50", pulse: false };
    default:
      return { label: "Pending", dotColor: "bg-current opacity-40", pulse: false };
  }
}

function stateClass(status: StageStatus): string {
  if (status === "running") {
    return "opacity-100 ring-2 ring-white/75 shadow-[0_14px_40px_rgba(37,99,255,0.28)]";
  }
  if (status === "needs_input") {
    return "opacity-100 ring-2 ring-[#F3F76F] shadow-[0_14px_40px_rgba(243,247,111,0.22)]";
  }
  if (status === "completed") {
    return "opacity-100";
  }
  if (status === "skipped") {
    return "opacity-45 saturate-50";
  }
  return "opacity-35 saturate-50";
}

function ConnectorArrow({
  direction,
  active,
}: {
  direction: "right" | "left" | "down";
  active: boolean;
}) {
  const stroke = active ? "#F3F76F" : "rgba(255, 255, 255, 0.4)";

  if (direction === "down") {
    return (
      <svg viewBox="0 0 24 36" className="h-9 w-6" fill="none" aria-hidden="true">
        <line
          x1="12"
          y1="2"
          x2="12"
          y2="28"
          stroke={stroke}
          strokeWidth="1.75"
          strokeLinecap="round"
        />
        <path
          d="M7 23 L12 29 L17 23"
          stroke={stroke}
          strokeWidth="1.75"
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
          stroke={stroke}
          strokeWidth="1.75"
          strokeLinecap="round"
        />
        <path
          d="M11 7 L5 12 L11 17"
          stroke={stroke}
          strokeWidth="1.75"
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
        stroke={stroke}
        strokeWidth="1.75"
        strokeLinecap="round"
      />
      <path
        d="M21 7 L27 12 L21 17"
        stroke={stroke}
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function StageCard({ stage }: { stage: StageView }) {
  const status = statusDisplay(stage.status);
  const isLightText = stage.inkMode === "light-on-dark";
  const titleCls = isLightText ? "text-white" : "text-[#0A0E1F]";
  const detailCls = isLightText ? "text-white/85" : "text-[#0A0E1F]/80";
  const numCls = isLightText ? "text-white/80" : "text-[#0A0E1F]/70";
  const tagCls = isLightText
    ? "bg-white/15 text-white"
    : "bg-[#0A0E1F]/10 text-[#0A0E1F]";
  const dotCls =
    stage.status === "completed" && !isLightText
      ? "bg-[#0A0E1F]"
      : stage.status === "completed"
        ? "bg-[#F3F76F]"
        : status.dotColor;

  return (
    <div
      className={`flex h-full flex-col justify-between rounded-[18px] p-5 transition-all duration-300 ${stage.cardBg} ${stateClass(stage.status)}`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className={`font-mono-num text-xs font-semibold ${numCls}`}>
          {stage.num}
        </span>
        <span
          className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-[11px] font-medium ${tagCls}`}
        >
          <span
            className={`h-1.5 w-1.5 rounded-full ${dotCls} ${status.pulse ? "animate-pulse" : ""}`}
          />
          {status.label}
        </span>
      </div>

      <div className="mt-4">
        <h3 className={`text-base font-medium tracking-[-0.01em] ${titleCls}`}>
          {stage.title}
        </h3>
        <p className={`mt-1 text-xs font-medium ${detailCls}`}>{stage.detail}</p>
      </div>
    </div>
  );
}

export function WorkflowRail({
  phase,
  trace,
  elapsedMs,
  interruptType,
  relevantCount = null,
  totalFetched = null,
  children,
}: {
  phase: RunPhase;
  trace: string[];
  elapsedMs: number;
  interruptType: "clarification" | "plan_approval" | null;
  relevantCount?: number | null;
  totalFetched?: number | null;
  children?: ReactNode;
}) {
  const [expandedWhenDone, setExpandedWhenDone] = useState(false);

  if (phase === "idle" && trace.length === 0 && !children) {
    return null;
  }

  const completedSet = new Set(trace);
  const has = (node: string) => completedSet.has(node);
  const count = (node: string) => trace.filter((n) => n === node).length;

  const fetchCount = count("fetch_postings");
  const broadenCount = count("broaden_search");
  const analyzeCount = count("analyze_batch");
  const clarifyCount = count("clarify");
  const approveCount = count("approve_plan");

  const isBroadening = fetchCount > 0 && broadenCount >= fetchCount;
  const seconds = (elapsedMs / 1000).toFixed(1);

  // Stage 01 — Intake & Clarify (intake, clarify)
  let s1: StageStatus;
  if (phase === "interrupted" && interruptType === "clarification") {
    s1 = "needs_input";
  } else if (has("intake")) {
    s1 = "completed";
  } else if (phase === "running") {
    s1 = "running";
  } else {
    s1 = "pending";
  }

  // Stage 02 — Search Plan (plan_search, approve_plan)
  let s2: StageStatus;
  if (phase === "interrupted" && interruptType === "plan_approval") {
    s2 = "needs_input";
  } else if (has("plan_search")) {
    s2 = "completed";
  } else if (phase === "running" && s1 === "completed") {
    s2 = "running";
  } else {
    s2 = "pending";
  }

  // Stage 03 — Fetch & Broaden (fetch_postings, broaden_search)
  let s3: StageStatus;
  if (phase === "completed" && !has("fetch_postings")) {
    s3 = "skipped";
  } else if (
    phase === "running" &&
    s2 === "completed" &&
    (!has("fetch_postings") || isBroadening)
  ) {
    s3 = "running";
  } else if (has("fetch_postings") && !isBroadening) {
    s3 = "completed";
  } else {
    s3 = "pending";
  }

  // Stage 04 — Parallel Analysis (analyze_batch)
  let s4: StageStatus;
  if (
    (phase === "completed" || has("aggregate_and_brief")) &&
    !has("analyze_batch")
  ) {
    s4 = "skipped";
  } else if (
    has("analyze_batch") &&
    (has("aggregate_and_brief") || phase === "completed")
  ) {
    s4 = "completed";
  } else if (
    phase === "running" &&
    s3 === "completed" &&
    !has("aggregate_and_brief")
  ) {
    s4 = "running";
  } else {
    s4 = "pending";
  }

  // Stage 05 — Stats & Brief (aggregate_and_brief)
  let s5: StageStatus;
  if (has("aggregate_and_brief")) {
    s5 = "completed";
  } else if (
    phase === "running" &&
    s3 === "completed" &&
    totalFetched === 0 &&
    !has("aggregate_and_brief")
  ) {
    s5 = "running";
  } else {
    s5 = "pending";
  }

  // Detail lines
  const d1 =
    s1 === "needs_input"
      ? "Waiting for clarification"
      : clarifyCount > 0
        ? "Clarified via HITL"
        : s1 === "completed"
          ? "Scope verified"
          : s1 === "running"
            ? "Triaging role & location"
            : "Ambiguity triage & HITL clarification";

  const d2 =
    s2 === "needs_input"
      ? "Awaiting plan review"
      : approveCount > 0
        ? "Plan approved"
        : s2 === "completed"
          ? "Query & currency plan ready"
          : s2 === "running"
            ? "Drafting search queries"
            : "Title variants & local currency";

  const d3 =
    broadenCount > 0
      ? `Broadened ${broadenCount}× · ${fetchCount} fetches`
      : fetchCount > 0
        ? `${fetchCount} fetch${fetchCount === 1 ? "" : "es"} completed`
        : s3 === "running"
          ? "Fetching JSearch v2 postings"
          : s3 === "skipped"
            ? "Skipped · no postings fetched"
            : "Concurrent JSearch v2 calls";

  const d4 =
    analyzeCount > 0
      ? `${analyzeCount} parallel batch${analyzeCount === 1 ? "" : "es"}`
      : s4 === "running"
        ? "Extracting skills & relevance"
        : s4 === "skipped"
          ? "Skipped (0 postings)"
          : "Parallel Send() skill extraction";

  const d5 =
    s5 === "completed" && relevantCount != null
      ? `${relevantCount} relevant postings verified`
      : s5 === "completed"
        ? "FX, IQR & brief complete"
        : s5 === "running"
          ? "Computing FX & brief"
          : "Deterministic FX/IQR & brief";

  const stages: StageView[] = [
    {
      num: "01",
      title: "Intake & Clarify",
      status: s1,
      detail: d1,
      cardBg: "bg-[#2563FF]",
      inkMode: "light-on-dark",
    },
    {
      num: "02",
      title: "Search Plan",
      status: s2,
      detail: d2,
      cardBg: "bg-[#A86BFF]",
      inkMode: "dark-on-bright",
    },
    {
      num: "03",
      title: "Fetch & Broaden",
      status: s3,
      detail: d3,
      cardBg: "bg-[#F3F76F]",
      inkMode: "dark-on-bright",
    },
    {
      num: "04",
      title: "Parallel Analysis",
      status: s4,
      detail: d4,
      cardBg: "bg-[#12D14B]",
      inkMode: "dark-on-bright",
    },
    {
      num: "05",
      title: "Stats & Brief",
      status: s5,
      detail: d5,
      cardBg: "bg-[#2563FF]",
      inkMode: "light-on-dark",
    },
  ];

  if (phase === "completed" && !expandedWhenDone) {
    return (
      <div className="rounded-2xl bg-[#121936] px-5 py-3.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <StatusPill tone="emerald" dot>
              Completed
            </StatusPill>
            <span className="font-mono-num text-xs font-medium text-slate-300">
              Completed in {seconds}s · {trace.length} step
              {trace.length === 1 ? "" : "s"}
            </span>
          </div>
          <button
            type="button"
            onClick={() => setExpandedWhenDone(true)}
            className="btn-pave btn-pave-dark cursor-pointer px-3.5 py-1.5 text-xs"
          >
            Show pipeline
          </button>
        </div>
      </div>
    );
  }

  let phaseTone: PillTone = "neutral";
  let phaseLabel = "";
  let phasePulse = false;
  if (phase === "running") {
    phaseTone = "cobalt";
    phaseLabel = "Running";
    phasePulse = true;
  } else if (phase === "interrupted") {
    phaseTone = "amber";
    phaseLabel = "Needs Input";
    phasePulse = true;
  } else if (phase === "completed") {
    phaseTone = "emerald";
    phaseLabel = "Completed";
  } else if (phase === "error") {
    phaseTone = "rose";
    phaseLabel = "Halted";
  }

  return (
    <section
      aria-label="Workflow execution"
      className="overflow-hidden rounded-2xl bg-[#121936]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 px-5 pt-4 pb-1">
        <div className="flex items-center gap-3">
          <span className="text-sm font-medium tracking-tight text-white">
            LangGraph Pipeline
          </span>
          {phaseLabel ? (
            <StatusPill tone={phaseTone} dot pulse={phasePulse} microTag>
              {phaseLabel}
            </StatusPill>
          ) : null}
        </div>
        <div className="flex items-center gap-3">
          <span className="font-mono-num text-xs font-medium text-slate-300">
            {seconds}s
          </span>
          {phase === "completed" ? (
            <button
              type="button"
              onClick={() => setExpandedWhenDone(false)}
              className="btn-pave btn-pave-dark cursor-pointer px-3.5 py-1.5 text-xs"
            >
              Hide pipeline
            </button>
          ) : null}
        </div>
      </div>

      <div className="p-5">
        {/* Desktop S-flow */}
        <div className="hidden md:flex md:flex-col">
          <div className="grid grid-cols-[1fr_32px_1fr] items-stretch">
            <StageCard stage={stages[0]} />
            <div className="flex items-center justify-center">
              <ConnectorArrow direction="right" active={s1 === "completed"} />
            </div>
            <StageCard stage={stages[1]} />
          </div>

          <div className="grid h-10 grid-cols-[1fr_32px_1fr] items-center">
            <div />
            <div />
            <div className="flex items-center justify-center">
              <ConnectorArrow direction="down" active={s2 === "completed"} />
            </div>
          </div>

          <div className="grid grid-cols-[1fr_32px_1fr_32px_1fr] items-stretch">
            <StageCard stage={stages[4]} />
            <div className="flex items-center justify-center">
              <ConnectorArrow direction="left" active={s4 === "completed"} />
            </div>
            <StageCard stage={stages[3]} />
            <div className="flex items-center justify-center">
              <ConnectorArrow direction="left" active={s3 === "completed"} />
            </div>
            <StageCard stage={stages[2]} />
          </div>
        </div>

        {/* Mobile sequential stack: 01 -> 05 */}
        <div className="flex flex-col gap-3 md:hidden">
          {stages.map((stage) => (
            <StageCard key={stage.num} stage={stage} />
          ))}
        </div>
      </div>

      {phase === "interrupted" || children ? (
        <div className="px-5 pb-5">
          {children}
        </div>
      ) : null}
    </section>
  );
}
