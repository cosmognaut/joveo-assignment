import { useState, type FormEvent } from "react";
import { X } from "lucide-react";
import type {
  ClarificationInterrupt,
  DatePosted,
  PlanApprovalInterrupt,
  SearchPlan,
  WorkMode,
} from "../types/vedette";
import { StatusPill } from "./Brand";

const WORK_MODES: { value: WorkMode; label: string }[] = [
  { value: "unspecified", label: "Keep unchanged / unspecified" },
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "Onsite" },
  { value: "any", label: "Any" },
];

const DATE_OPTIONS: { value: DatePosted; label: string }[] = [
  { value: "today", label: "Today" },
  { value: "3days", label: "Last 3 days" },
  { value: "week", label: "Last week" },
  { value: "month", label: "Last month" },
  { value: "all", label: "All time" },
];

export function ClarificationCard({
  interrupt,
  disabled,
  onSubmit,
  onSkip,
}: {
  interrupt: ClarificationInterrupt;
  disabled: boolean;
  onSubmit: (resumePayload: Record<string, unknown>) => void;
  onSkip: () => void;
}) {
  const [answers, setAnswers] = useState<string[]>(() =>
    interrupt.questions.map(() => ""),
  );
  const [workMode, setWorkMode] = useState<WorkMode>("unspecified");
  const [currency, setCurrency] = useState("");

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const payload: Record<string, unknown> = {
      answers: interrupt.questions.map((question, idx) => ({
        question,
        answer: (answers[idx] || "").trim(),
      })),
    };
    if (workMode !== "unspecified") {
      payload.work_mode = workMode;
    }
    if (currency.trim()) {
      payload.preferred_currency = currency.trim().toUpperCase();
    }
    onSubmit(payload);
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="rounded-2xl bg-[#1A244A]/85 p-5 md:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3.5">
        <h3 className="text-base font-medium text-white">
          Confirm scope before searching
        </h3>
        <StatusPill tone="amber" dot microTag>
          Clarification interrupt
        </StatusPill>
      </div>

      <div className="mt-2 space-y-3.5">
        {interrupt.questions.map((question, idx) => (
          <label key={idx} className="block">
            <span className="mb-1.5 block text-xs font-medium text-slate-200">
              {idx + 1}. {question}
            </span>
            <input
              type="text"
              value={answers[idx] ?? ""}
              onChange={(e) => {
                const next = [...answers];
                next[idx] = e.target.value;
                setAnswers(next);
              }}
              placeholder="Enter answer (leave blank to proceed with assumptions)"
              disabled={disabled}
              className="w-full rounded-lg bg-[#080C1F]/80 px-3 py-2.5 text-sm font-normal text-white placeholder:text-slate-300/70 focus:outline-none focus:ring-2 focus:ring-[#2563FF]"
            />
          </label>
        ))}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 pt-2 sm:grid-cols-2">
        <label className="block">
          <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-300">
            Work Mode Override
          </span>
          <select
            value={workMode}
            onChange={(e) => setWorkMode(e.target.value as WorkMode)}
            disabled={disabled}
            className="w-full rounded-lg bg-[#080C1F]/80 px-3 py-2.5 text-sm font-medium text-white focus:outline-none focus:ring-2 focus:ring-[#2563FF]"
          >
            {WORK_MODES.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
        </label>

        <label className="block">
          <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-300">
            Preferred Currency Override
          </span>
          <input
            type="text"
            maxLength={5}
            value={currency}
            onChange={(e) => setCurrency(e.target.value.toUpperCase())}
            placeholder="Optional (e.g. USD, INR, EUR)"
            disabled={disabled}
            className="font-mono-num w-full rounded-lg bg-[#080C1F]/80 px-3 py-2.5 text-sm uppercase text-white placeholder:font-sans placeholder:normal-case placeholder:text-slate-300/70 focus:outline-none focus:ring-2 focus:ring-[#2563FF]"
          />
        </label>
      </div>

      <div className="mt-5 flex flex-wrap items-center justify-end gap-3">
        <button
          type="button"
          onClick={onSkip}
          disabled={disabled}
          className="btn-pave btn-pave-dark h-10 cursor-pointer px-4 text-xs disabled:opacity-50"
        >
          Skip &amp; use assumptions
        </button>
        <button
          type="submit"
          disabled={disabled}
          className="btn-pave btn-pave-primary h-10 cursor-pointer px-5 text-xs disabled:opacity-50"
        >
          Continue Run
        </button>
      </div>
    </form>
  );
}

export function PlanApprovalCard({
  interrupt,
  disabled,
  onApprove,
}: {
  interrupt: PlanApprovalInterrupt;
  disabled: boolean;
  onApprove: (plan: SearchPlan) => void;
}) {
  const [plan, setPlan] = useState<SearchPlan>(() => ({ ...interrupt.plan }));
  const [newVariant, setNewVariant] = useState("");

  const addVariant = () => {
    const trimmed = newVariant.trim();
    if (!trimmed) return;
    if (!plan.title_variants.includes(trimmed)) {
      setPlan((prev) => ({
        ...prev,
        title_variants: [...prev.title_variants, trimmed],
      }));
    }
    setNewVariant("");
  };

  const removeVariant = (target: string) => {
    setPlan((prev) => ({
      ...prev,
      title_variants: prev.title_variants.filter((v) => v !== target),
    }));
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    onApprove({
      ...plan,
      country_code: plan.country_code.trim().toLowerCase() || "us",
      local_currency: plan.local_currency.trim().toUpperCase() || "USD",
      work_from_home: plan.resolved_work_mode === "remote",
    });
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="rounded-2xl bg-[#1A244A]/85 p-5 md:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3.5">
        <h3 className="text-base font-medium text-white">
          Review &amp; edit search plan
        </h3>
        <StatusPill tone="amber" dot microTag>
          Plan approval interrupt
        </StatusPill>
      </div>

      {plan.rationale ? (
        <p className="mt-2 rounded-xl bg-[#080C1F]/65 px-3.5 py-2.5 text-xs leading-relaxed text-slate-200">
          <span className="font-medium text-white">Planner rationale:</span>{" "}
          {plan.rationale}
        </p>
      ) : null}

      <div className="mt-4">
        <span className="mb-1.5 block text-[11px] font-medium uppercase tracking-wider text-slate-300">
          Title Variants
        </span>
        <div className="flex flex-wrap items-center gap-2 rounded-xl bg-[#080C1F]/65 p-3">
          {plan.title_variants.map((variant) => (
            <span
              key={variant}
              className="inline-flex items-center gap-1.5 rounded-md bg-[#2563FF]/30 px-2.5 py-1 text-xs font-medium text-white"
            >
              {variant}
              <button
                type="button"
                aria-label={`Remove ${variant}`}
                onClick={() => removeVariant(variant)}
                disabled={disabled}
                className="cursor-pointer rounded p-0.5 text-slate-200 hover:bg-white/15 hover:text-white"
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          ))}
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={newVariant}
              onChange={(e) => setNewVariant(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  addVariant();
                }
              }}
              placeholder="Add title variant"
              disabled={disabled}
              className="w-44 rounded-lg bg-[#121936] px-2.5 py-1.5 text-xs text-white placeholder:text-slate-300/70 focus:outline-none focus:ring-2 focus:ring-[#2563FF]"
            />
            <button
              type="button"
              onClick={addVariant}
              disabled={disabled || !newVariant.trim()}
              className="btn-pave btn-pave-dark h-8 cursor-pointer px-3 text-xs disabled:opacity-40"
            >
              Add
            </button>
          </div>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <label className="block lg:col-span-2">
          <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-300">
            Location Query
          </span>
          <input
            type="text"
            value={plan.location_query}
            onChange={(e) => setPlan({ ...plan, location_query: e.target.value })}
            disabled={disabled}
            className="w-full rounded-lg bg-[#080C1F]/80 px-3 py-2 text-sm text-white focus:outline-none focus:ring-2 focus:ring-[#2563FF]"
          />
        </label>

        <label className="block">
          <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-300">
            Country Code
          </span>
          <input
            type="text"
            maxLength={3}
            value={plan.country_code}
            onChange={(e) => setPlan({ ...plan, country_code: e.target.value.toLowerCase() })}
            disabled={disabled}
            className="font-mono-num w-full rounded-lg bg-[#080C1F]/80 px-3 py-2 text-sm lowercase text-white focus:outline-none focus:ring-2 focus:ring-[#2563FF]"
          />
        </label>

        <label className="block">
          <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-300">
            Local Currency
          </span>
          <input
            type="text"
            maxLength={5}
            value={plan.local_currency}
            onChange={(e) => setPlan({ ...plan, local_currency: e.target.value.toUpperCase() })}
            disabled={disabled}
            className="font-mono-num w-full rounded-lg bg-[#080C1F]/80 px-3 py-2 text-sm uppercase text-white focus:outline-none focus:ring-2 focus:ring-[#2563FF]"
          />
        </label>

        <label className="block">
          <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-300">
            Date Posted
          </span>
          <select
            value={plan.date_posted}
            onChange={(e) =>
              setPlan({ ...plan, date_posted: e.target.value as DatePosted })
            }
            disabled={disabled}
            className="w-full rounded-lg bg-[#080C1F]/80 px-3 py-2 text-sm text-white focus:outline-none focus:ring-2 focus:ring-[#2563FF]"
          >
            {DATE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <label className="block">
          <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-300">
            Resolved Role
          </span>
          <input
            type="text"
            value={plan.resolved_role}
            onChange={(e) => setPlan({ ...plan, resolved_role: e.target.value })}
            disabled={disabled}
            className="w-full rounded-lg bg-[#080C1F]/80 px-3 py-2 text-sm text-white focus:outline-none focus:ring-2 focus:ring-[#2563FF]"
          />
        </label>
        <label className="block">
          <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-300">
            Resolved Location
          </span>
          <input
            type="text"
            value={plan.resolved_location}
            onChange={(e) => setPlan({ ...plan, resolved_location: e.target.value })}
            disabled={disabled}
            className="w-full rounded-lg bg-[#080C1F]/80 px-3 py-2 text-sm text-white focus:outline-none focus:ring-2 focus:ring-[#2563FF]"
          />
        </label>
        <label className="block">
          <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-300">
            Resolved Work Mode
          </span>
          <select
            value={plan.resolved_work_mode}
            onChange={(e) =>
              setPlan({ ...plan, resolved_work_mode: e.target.value as WorkMode })
            }
            disabled={disabled}
            className="w-full rounded-lg bg-[#080C1F]/80 px-3 py-2 text-sm text-white focus:outline-none focus:ring-2 focus:ring-[#2563FF]"
          >
            {WORK_MODES.map((m) => (
              <option key={m.value} value={m.value}>
                {m.value === "unspecified" ? "Unspecified" : m.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="mt-5 flex justify-end">
        <button
          type="submit"
          disabled={disabled}
          className="btn-pave btn-pave-primary h-10 cursor-pointer px-5 text-xs disabled:opacity-50"
        >
          Approve &amp; Fetch
        </button>
      </div>
    </form>
  );
}
