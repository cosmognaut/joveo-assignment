import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { AlertCircle, ChevronDown } from "lucide-react";
import { DEMO_PRESETS, getRun, resumeRunStream, streamRun } from "../lib/api";
import type {
  BriefJson,
  ComputedStats,
  DemoPreset,
  InterruptPayload,
  JobPosting,
  RunRequest,
  SearchPlan,
  WorkMode,
} from "../types/vedette";
import { Footer } from "../components/Brand";
import { Navbar } from "../components/Navbar";
import { WorkflowRail, type RunPhase } from "../components/WorkflowRail";
import { ClarificationCard, PlanApprovalCard } from "../components/HitlCards";
import { BriefCanvas } from "../components/BriefCanvas";
import { PostingsTable } from "../components/PostingsTable";

const QUICK_CURRENCIES = ["USD", "INR", "EUR", "GBP", "CAD"];

function syncRunQueryParam(threadId: string | null) {
  const url = new URL(window.location.href);
  if (threadId) {
    url.searchParams.set("run", threadId);
  } else {
    url.searchParams.delete("run");
  }
  window.history.replaceState({}, "", `${url.pathname}${url.search}`);
}

export function WorkbenchPage({
  initialPreset,
  onGoHome,
}: {
  initialPreset: DemoPreset | null;
  onGoHome: () => void;
}) {
  // Intake form state
  const [role, setRole] = useState(initialPreset?.request.role ?? "");
  const [location, setLocation] = useState(initialPreset?.request.location ?? "");
  const [seniority, setSeniority] = useState(initialPreset?.request.seniority ?? "");
  const [workMode, setWorkMode] = useState<WorkMode>(
    initialPreset?.request.work_mode ?? "unspecified",
  );
  const [preferredCurrency, setPreferredCurrency] = useState(
    initialPreset?.request.preferred_currency ?? "",
  );
  const [requirePlanApproval, setRequirePlanApproval] = useState(false);

  // Live run state
  const [phase, setPhase] = useState<RunPhase>("idle");
  const [threadId, setThreadId] = useState<string | null>(null);
  const [trace, setTrace] = useState<string[]>([]);
  const [interrupt, setInterrupt] = useState<InterruptPayload | null>(null);
  const [briefJson, setBriefJson] = useState<BriefJson | null>(null);
  const [briefMarkdown, setBriefMarkdown] = useState<string | null>(null);
  const [computedStats, setComputedStats] = useState<ComputedStats | null>(null);
  const [postings, setPostings] = useState<JobPosting[]>([]);
  const [postingsLoading, setPostingsLoading] = useState(false);
  const [apiWarnings, setApiWarnings] = useState<string[]>([]);
  const [runNotes, setRunNotes] = useState<string[]>([]);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Elapsed timer
  const [elapsedMs, setElapsedMs] = useState(0);
  const runStartRef = useRef<number | null>(null);
  const lastRequestRef = useRef<RunRequest | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const resumeInFlightRef = useRef(false);
  const roleInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (phase !== "running") return;
    if (runStartRef.current == null) runStartRef.current = performance.now();
    const id = window.setInterval(() => {
      if (runStartRef.current != null) {
        setElapsedMs(performance.now() - runStartRef.current);
      }
    }, 100);
    return () => window.clearInterval(id);
  }, [phase]);

  const hydrateCompletedRun = useCallback(async (tid: string) => {
    setPostingsLoading(true);
    try {
      const data = await getRun(tid);
      setPostings(data.postings || []);
      setApiWarnings(data.api_warnings || []);
      setRunNotes(data.run_notes || []);
      if (data.brief_json) setBriefJson(data.brief_json);
      if (data.brief_markdown) setBriefMarkdown(data.brief_markdown);
      if (data.computed_stats) setComputedStats(data.computed_stats);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to hydrate postings";
      setApiWarnings((prev) => (prev.includes(msg) ? prev : [...prev, msg]));
    } finally {
      setPostingsLoading(false);
    }
  }, []);

  const executeRun = useCallback(
    async (req: RunRequest, externalCtrl?: AbortController) => {
      resumeInFlightRef.current = false;
      abortRef.current?.abort();
      const ctrl = externalCtrl ?? new AbortController();
      abortRef.current = ctrl;
      lastRequestRef.current = req;

      setPhase("running");
      setErrorMessage(null);
      setThreadId(null);
      syncRunQueryParam(null);
      setTrace([]);
      setInterrupt(null);
      setBriefJson(null);
      setBriefMarkdown(null);
      setComputedStats(null);
      setPostings([]);
      setApiWarnings([]);
      setRunNotes([]);
      setElapsedMs(0);
      runStartRef.current = performance.now();

      await streamRun(
        req,
        {
          onNode: (node) => {
            setTrace((prev) => [...prev, node]);
          },
          onInterrupted: (payload) => {
            if (runStartRef.current != null) {
              setElapsedMs(performance.now() - runStartRef.current);
            }
            setThreadId(payload.thread_id);
            syncRunQueryParam(payload.thread_id);
            setTrace(payload.trace);
            setInterrupt(payload.interrupt);
            setPhase("interrupted");
          },
          onCompleted: (payload) => {
            if (runStartRef.current != null) {
              setElapsedMs(performance.now() - runStartRef.current);
            }
            setThreadId(payload.thread_id);
            syncRunQueryParam(payload.thread_id);
            setTrace(payload.trace);
            setInterrupt(null);
            setBriefJson(payload.brief_json);
            setBriefMarkdown(payload.brief_markdown);
            setComputedStats(payload.computed_stats);
            setRunNotes(payload.brief_json?.run_notes || []);
            setPhase("completed");
            void hydrateCompletedRun(payload.thread_id);
          },
          onError: (msg) => {
            setErrorMessage(msg);
            setPhase("error");
          },
        },
        ctrl.signal,
      );
    },
    [hydrateCompletedRun],
  );

  const executeResume = useCallback(
    async (resumePayload: unknown) => {
      if (!threadId || resumeInFlightRef.current) return;
      resumeInFlightRef.current = true;
      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;

      setPhase("running");
      setErrorMessage(null);
      setInterrupt(null);
      const baseElapsed = elapsedMs;
      runStartRef.current = performance.now() - baseElapsed;

      try {
        await resumeRunStream(
          threadId,
          resumePayload,
          {
            onNode: (node) => {
              setTrace((prev) => [...prev, node]);
            },
            onInterrupted: (payload) => {
              if (runStartRef.current != null) {
                setElapsedMs(performance.now() - runStartRef.current);
              }
              setThreadId(payload.thread_id);
              syncRunQueryParam(payload.thread_id);
              setTrace((prev) => [...prev, ...payload.trace]);
              setInterrupt(payload.interrupt);
              setPhase("interrupted");
            },
            onCompleted: (payload) => {
              if (runStartRef.current != null) {
                setElapsedMs(performance.now() - runStartRef.current);
              }
              setThreadId(payload.thread_id);
              syncRunQueryParam(payload.thread_id);
              setTrace((prev) => [...prev, ...payload.trace]);
              setInterrupt(null);
              setBriefJson(payload.brief_json);
              setBriefMarkdown(payload.brief_markdown);
              setComputedStats(payload.computed_stats);
              setRunNotes(payload.brief_json?.run_notes || []);
              setPhase("completed");
              void hydrateCompletedRun(payload.thread_id);
            },
            onError: (msg) => {
              setErrorMessage(msg);
              setPhase("error");
            },
          },
          ctrl.signal,
        );
      } finally {
        resumeInFlightRef.current = false;
      }
    },
    [elapsedMs, hydrateCompletedRun, threadId],
  );

  // Trigger preset or restore ?run=<thread_id> on mount (StrictMode-safe)
  useEffect(() => {
    const ctrl = new AbortController();

    if (initialPreset) {
      const req: RunRequest = {
        ...initialPreset.request,
        require_plan_approval: false,
        user_id: "web",
      };
      const timer = window.setTimeout(() => {
        if (!ctrl.signal.aborted) {
          void executeRun(req, ctrl);
        }
      }, 0);
      return () => {
        window.clearTimeout(timer);
        ctrl.abort();
      };
    }

    const params = new URLSearchParams(window.location.search);
    const existingId = params.get("run")?.trim();
    if (!existingId) {
      return () => abortRef.current?.abort();
    }

    setThreadId(existingId);
    setPhase("running");
    getRun(existingId, ctrl.signal)
      .then((data) => {
        if (ctrl.signal.aborted) return;
        setThreadId(data.thread_id);
        setApiWarnings(data.api_warnings || []);
        setRunNotes(data.run_notes || []);
        setPostings(data.postings || []);
        if (data.status === "interrupted" && data.interrupt) {
          setInterrupt(data.interrupt);
          setPhase("interrupted");
        } else {
          setBriefJson(data.brief_json);
          setBriefMarkdown(data.brief_markdown);
          setComputedStats(data.computed_stats);
          if (data.brief_json?.role) setRole(data.brief_json.role);
          if (data.brief_json?.location) setLocation(data.brief_json.location);
          setPhase("completed");
        }
      })
      .catch((err) => {
        if (ctrl.signal.aborted) return;
        const msg = err instanceof Error ? err.message : "Failed to restore run";
        setErrorMessage(msg);
        setPhase("error");
      });

    return () => {
      ctrl.abort();
      abortRef.current?.abort();
    };
  }, [executeRun, initialPreset]);

  const handleFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!role.trim() || !location.trim()) {
      setErrorMessage("Please enter both a target role and location to start.");
      return;
    }
    const req: RunRequest = {
      role: role.trim(),
      location: location.trim(),
      seniority: seniority.trim(),
      work_mode: workMode,
      preferred_currency: preferredCurrency.trim().toUpperCase() || null,
      require_plan_approval: requirePlanApproval,
      demo_cache_key: null,
      user_id: "web",
    };
    void executeRun(req);
  };

  const handlePresetClick = (preset: DemoPreset) => {
    setRole(preset.request.role);
    setLocation(preset.request.location);
    setSeniority(preset.request.seniority);
    setWorkMode(preset.request.work_mode);
    setPreferredCurrency(preset.request.preferred_currency ?? "");
    const req: RunRequest = {
      ...preset.request,
      require_plan_approval: requirePlanApproval,
      user_id: "web",
    };
    void executeRun(req);
  };

  const handleNewRun = useCallback(() => {
    abortRef.current?.abort();
    setPhase("idle");
    setThreadId(null);
    syncRunQueryParam(null);
    setTrace([]);
    setInterrupt(null);
    setBriefJson(null);
    setBriefMarkdown(null);
    setComputedStats(null);
    setPostings([]);
    setPostingsLoading(false);
    setApiWarnings([]);
    setRunNotes([]);
    setErrorMessage(null);
    setElapsedMs(0);
    roleInputRef.current?.focus();
  }, []);

  const isBusy = phase === "running";

  return (
    <div className="flex min-h-screen flex-col bg-pave-workbench-flow">
      <Navbar
        page="workbench"
        onGoHome={onGoHome}
        onOpenWorkbench={handleNewRun}
        onNewRun={handleNewRun}
      />

      <main className="mx-auto min-h-[540px] w-full max-w-6xl flex-1 space-y-6 px-6 pt-24 pb-8 sm:pt-28">
        {/* Top Filter & Intake Bar */}
        <section>
          <form
            onSubmit={handleFormSubmit}
            className="rounded-2xl border border-white/60 bg-white/90 p-5 text-[#0A0E1F] shadow-xl backdrop-blur-md"
          >
            <div className="flex flex-wrap items-end gap-3 lg:flex-nowrap">
              <label className="block w-full lg:w-auto lg:flex-[1.4] lg:min-w-[170px]">
                <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-600">
                  Role
                </span>
                <input
                  ref={roleInputRef}
                  type="text"
                  required
                  value={role}
                  onChange={(e) => setRole(e.target.value)}
                  placeholder="e.g. Data Analyst"
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-[#0A0E1F] placeholder:font-normal placeholder:text-slate-400 focus:border-[#2563FF] focus:outline-none"
                />
              </label>

              <label className="block w-full lg:w-auto lg:flex-[1.4] lg:min-w-[170px]">
                <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-600">
                  Location
                </span>
                <input
                  type="text"
                  required
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  placeholder="e.g. Bangalore, India"
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-[#0A0E1F] placeholder:font-normal placeholder:text-slate-400 focus:border-[#2563FF] focus:outline-none"
                />
              </label>

              <label className="block w-full sm:flex-1 lg:min-w-[130px]">
                <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-600">
                  Seniority
                </span>
                <input
                  type="text"
                  value={seniority}
                  onChange={(e) => setSeniority(e.target.value)}
                  placeholder="Optional, e.g. Senior"
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-[#0A0E1F] placeholder:font-normal placeholder:text-slate-400 focus:border-[#2563FF] focus:outline-none"
                />
              </label>

              <label className="block w-full shrink-0 sm:w-[140px]">
                <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-600">
                  Work Mode
                </span>
                <div className="relative">
                  <select
                    value={workMode}
                    onChange={(e) => setWorkMode(e.target.value as WorkMode)}
                    className="h-10 w-full appearance-none rounded-lg border border-slate-200 bg-white pr-9 pl-3 text-xs font-medium text-[#0A0E1F] focus:border-[#2563FF] focus:outline-none"
                  >
                    <option value="unspecified">Unspecified</option>
                    <option value="remote">Remote</option>
                    <option value="hybrid">Hybrid</option>
                    <option value="onsite">Onsite</option>
                    <option value="any">Any</option>
                  </select>
                  <ChevronDown className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-600" />
                </div>
              </label>

              <label className="block w-full shrink-0 sm:w-[96px]">
                <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-600">
                  Currency
                </span>
                <input
                  type="text"
                  list="vedette-currencies"
                  maxLength={5}
                  value={preferredCurrency}
                  onChange={(e) => setPreferredCurrency(e.target.value.toUpperCase())}
                  placeholder="Auto"
                  className="font-mono-num h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium uppercase text-[#0A0E1F] placeholder:font-sans placeholder:font-normal placeholder:normal-case placeholder:text-slate-400 focus:border-[#2563FF] focus:outline-none"
                />
                <datalist id="vedette-currencies">
                  {QUICK_CURRENCIES.map((cur) => (
                    <option key={cur} value={cur} />
                  ))}
                </datalist>
              </label>

              <button
                type="submit"
                disabled={isBusy}
                className="btn-pave btn-pave-primary h-10 shrink-0 cursor-pointer px-5 text-xs whitespace-nowrap disabled:opacity-60"
              >
                {isBusy ? "Scouting..." : "Scout Market"}
              </button>
            </div>

            <div className="mt-3.5 flex flex-wrap items-center justify-between gap-3 border-t border-slate-200/80 pt-3.5">
              <div className="flex flex-wrap items-center gap-3.5">
                <span className="text-xs font-medium text-slate-600">Cached demos:</span>
                {DEMO_PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    disabled={isBusy}
                    onClick={() => handlePresetClick(preset)}
                    className="cursor-pointer text-xs font-medium text-[#1338D6] underline decoration-[#1338D6]/40 underline-offset-4 hover:text-[#2563FF] hover:decoration-[#2563FF] disabled:opacity-50"
                  >
                    {preset.label}
                  </button>
                ))}
              </div>

              <div className="inline-flex items-center gap-2.5 whitespace-nowrap">
                <button
                  type="button"
                  role="switch"
                  aria-checked={requirePlanApproval}
                  onClick={() => setRequirePlanApproval((v) => !v)}
                  className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border transition-colors ${
                    requirePlanApproval
                      ? "border-[#2563FF] bg-[#2563FF]"
                      : "border-slate-300 bg-slate-200"
                  }`}
                >
                  <span
                    className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow transition-transform ${
                      requirePlanApproval ? "translate-x-4" : "translate-x-0.5"
                    }`}
                  />
                </button>
                <span className="whitespace-nowrap text-xs font-medium text-slate-700">
                  Review search plan before fetching
                </span>
              </div>
            </div>
          </form>
        </section>

        {/* Inline Retry / Error Banner */}
        {errorMessage ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-rose-500/15 px-4 py-3 text-xs text-rose-200">
            <div className="flex min-w-0 items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span className="min-w-0 [overflow-wrap:anywhere]">{errorMessage}</span>
            </div>
            {lastRequestRef.current ? (
              <button
                type="button"
                onClick={() => lastRequestRef.current && void executeRun(lastRequestRef.current)}
                className="btn-pave btn-pave-dark cursor-pointer px-3.5 py-1.5 text-xs"
              >
                Retry run
              </button>
            ) : null}
          </div>
        ) : null}

        {/* Workflow Rail + Inline HITL Cards */}
        <WorkflowRail
          phase={phase}
          trace={trace}
          elapsedMs={elapsedMs}
          interruptType={interrupt?.type ?? null}
          relevantCount={computedStats?.relevant_count ?? null}
          totalFetched={computedStats?.total_fetched ?? null}
        >
          {interrupt?.type === "clarification" ? (
            <ClarificationCard
              interrupt={interrupt}
              disabled={isBusy}
              onSubmit={(payload) => void executeResume(payload)}
              onSkip={() => void executeResume([])}
            />
          ) : interrupt?.type === "plan_approval" ? (
            <PlanApprovalCard
              interrupt={interrupt}
              disabled={isBusy}
              onApprove={(editedPlan: SearchPlan) =>
                void executeResume({ plan: editedPlan })
              }
            />
          ) : null}
        </WorkflowRail>

        {/* Clean idle copy directly over sky-to-cobalt gradient */}
        {phase === "idle" ? (
          <div className="px-4 py-12 text-center">
            <p className="text-sm font-medium text-white/95">
              Enter a role and location above, or try a cached demo to run Vedette.
            </p>
          </div>
        ) : null}

        {/* Brief Canvas + Bottom Inspection Tabs */}
        {briefJson && computedStats ? (
          <div className="space-y-6">
            <BriefCanvas
              briefJson={briefJson}
              briefMarkdown={briefMarkdown}
              stats={computedStats}
              apiWarnings={apiWarnings}
              threadId={threadId}
            />
            <PostingsTable
              postings={postings}
              postingsLoading={postingsLoading}
              briefMarkdown={briefMarkdown}
              briefJson={briefJson}
              runNotes={runNotes}
            />
          </div>
        ) : null}
      </main>

      <Footer />
    </div>
  );
}
