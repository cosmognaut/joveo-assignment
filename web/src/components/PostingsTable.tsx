import { useMemo, useState } from "react";
import { Check, Copy, ExternalLink, Search } from "lucide-react";
import { formatCurrency } from "../lib/api";
import type { BriefJson, JobPosting } from "../types/vedette";
import { StatusPill } from "./Brand";

type InspectionTab = "postings" | "markdown" | "notes";

function formatPostedDate(iso: string | null): string {
  if (!iso) return "—";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "—";
  return dt.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function formatPostingSalary(p: JobPosting): string {
  if (p.salary_string) return p.salary_string;
  if (p.salary_min != null || p.salary_max != null) {
    const cur = p.currency || "USD";
    const lo = p.salary_min != null ? formatCurrency(p.salary_min, cur) : "";
    const hi = p.salary_max != null ? formatCurrency(p.salary_max, cur) : "";
    const range = lo && hi && lo !== hi ? `${lo} - ${hi}` : lo || hi;
    return p.salary_period !== "unknown" ? `${range}/${p.salary_period}` : range;
  }
  return "—";
}

export function PostingsTable({
  postings,
  postingsLoading,
  briefMarkdown,
  briefJson,
  runNotes,
}: {
  postings: JobPosting[];
  postingsLoading: boolean;
  briefMarkdown: string | null;
  briefJson: BriefJson;
  runNotes: string[];
}) {
  const [tab, setTab] = useState<InspectionTab>("postings");
  const [query, setQuery] = useState("");
  const [remoteOnly, setRemoteOnly] = useState(false);
  const [salaryOnly, setSalaryOnly] = useState(false);
  const [copiedTab, setCopiedTab] = useState<string | null>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return postings.filter((p) => {
      if (remoteOnly && p.is_remote !== true) return false;
      if (salaryOnly && p.salary_min == null && p.salary_max == null && !p.salary_string) {
        return false;
      }
      if (!q) return true;
      return (
        p.title.toLowerCase().includes(q) ||
        p.company.toLowerCase().includes(q) ||
        p.location.toLowerCase().includes(q) ||
        (p.publisher || "").toLowerCase().includes(q)
      );
    });
  }, [postings, query, remoteOnly, salaryOnly]);

  const handleCopy = async (key: string, content: string) => {
    try {
      await navigator.clipboard.writeText(content);
      setCopiedTab(key);
      setTimeout(() => setCopiedTab(null), 1800);
    } catch {
      // ignore
    }
  };

  return (
    <section className="overflow-hidden rounded-2xl bg-[#121936]">
      {/* Tab header */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-3.5">
        <div className="flex items-center gap-5">
          {[
            { id: "postings" as const, label: "Source Postings", count: postings.length },
            { id: "markdown" as const, label: "Markdown Brief" },
            { id: "notes" as const, label: "Run Notes & JSON", count: runNotes.length },
          ].map((item) => {
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`inline-flex cursor-pointer items-center gap-2 border-b-2 pb-3 text-xs font-medium ${
                  active
                    ? "border-[#F3F76F] text-white"
                    : "border-transparent text-slate-300 hover:text-white"
                }`}
              >
                {item.label}
                {item.count !== undefined ? (
                  <span className="font-mono-num rounded-md bg-[#1A244A] px-1.5 py-0.5 text-[10px] font-medium text-slate-200">
                    {item.count}
                  </span>
                ) : null}
              </button>
            );
          })}
        </div>
      </div>

      {tab === "postings" ? (
        <div>
          <div className="flex flex-wrap items-center justify-between gap-3 bg-[#1A244A]/65 px-5 py-3">
            <div className="relative min-w-[220px] flex-1 sm:max-w-xs">
              <Search className="pointer-events-none absolute top-2.5 left-3 h-3.5 w-3.5 text-slate-300" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Filter title, company, location..."
                className="w-full rounded-lg bg-[#121936] py-1.5 pr-3 pl-8 text-xs text-white placeholder:text-slate-300/70 focus:outline-none focus:ring-2 focus:ring-[#2563FF]"
              />
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setRemoteOnly((v) => !v)}
                className={`cursor-pointer rounded-[10px] px-3 py-1.5 text-xs font-medium transition-colors duration-200 ${
                  remoteOnly
                    ? "bg-[#2563FF] text-white"
                    : "bg-[#121936] text-slate-200 hover:text-white"
                }`}
              >
                Remote only
              </button>
              <button
                type="button"
                onClick={() => setSalaryOnly((v) => !v)}
                className={`cursor-pointer rounded-[10px] px-3 py-1.5 text-xs font-medium transition-colors duration-200 ${
                  salaryOnly
                    ? "bg-[#2563FF] text-white"
                    : "bg-[#121936] text-slate-200 hover:text-white"
                }`}
              >
                Disclosed salary
              </button>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="bg-[#1A244A]/40 text-[11px] font-medium uppercase tracking-wider text-slate-300">
                  <th className="px-5 py-2.5">Role &amp; Company</th>
                  <th className="px-4 py-2.5">Location</th>
                  <th className="px-4 py-2.5">Mode</th>
                  <th className="px-4 py-2.5">Salary</th>
                  <th className="px-4 py-2.5">Publisher</th>
                  <th className="px-4 py-2.5">Posted</th>
                  <th className="px-5 py-2.5 text-right">Apply</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06]">
                {postingsLoading && postings.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="px-5 py-8 text-center text-xs text-slate-200">
                      Loading verified source postings from checkpointer...
                    </td>
                  </tr>
                ) : filtered.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="px-5 py-8 text-center text-xs text-slate-200">
                      {postings.length === 0
                        ? "No postings captured for this search."
                        : "No postings match the active table filters."}
                    </td>
                  </tr>
                ) : (
                  filtered.map((p) => (
                    <tr key={p.id} className="hover:bg-[#1A244A]/45">
                      <td className="max-w-[280px] px-5 py-3">
                        <div className="truncate font-medium text-white" title={p.title}>
                          {p.title}
                        </div>
                        <div className="truncate text-[11px] text-slate-300" title={p.company}>
                          {p.company || "Unknown employer"}
                        </div>
                      </td>
                      <td className="max-w-[180px] truncate px-4 py-3 text-slate-200">
                        {p.location || "—"}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        {p.is_remote === true ? (
                          <StatusPill tone="emerald" dot>
                            Remote
                          </StatusPill>
                        ) : p.is_remote === false ? (
                          <StatusPill tone="neutral" dot>
                            On-site
                          </StatusPill>
                        ) : (
                          <StatusPill tone="neutral" dot>
                            Unspecified
                          </StatusPill>
                        )}
                      </td>
                      <td className="font-mono-num px-4 py-3 whitespace-nowrap text-slate-100">
                        {formatPostingSalary(p)}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap text-slate-200">
                        {p.publisher || "—"}
                      </td>
                      <td className="font-mono-num px-4 py-3 whitespace-nowrap text-slate-300">
                        {formatPostedDate(p.created_at)}
                      </td>
                      <td className="px-5 py-3 text-right whitespace-nowrap">
                        {p.url ? (
                          <a
                            href={p.url}
                            target="_blank"
                            rel="noreferrer"
                            className="btn-pave btn-pave-dark inline-flex items-center gap-1 px-2.5 py-1 text-[11px]"
                          >
                            Link
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        ) : (
                          <span className="text-slate-300">—</span>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between bg-[#1A244A]/55 px-5 py-2.5 text-[11px] text-slate-300">
            <span className="font-mono-num">
              Showing {filtered.length} of {postings.length} postings
            </span>
            {(query || remoteOnly || salaryOnly) && (
              <button
                type="button"
                onClick={() => {
                  setQuery("");
                  setRemoteOnly(false);
                  setSalaryOnly(false);
                }}
                className="cursor-pointer font-medium text-[#72C2FF] underline underline-offset-2 hover:text-white"
              >
                Reset filters
              </button>
            )}
          </div>
        </div>
      ) : tab === "markdown" ? (
        <div className="p-5">
          <div className="mb-3 flex items-center justify-between">
            <span className="text-xs font-medium text-slate-300">
              Export-ready Markdown deliverable
            </span>
            {briefMarkdown ? (
              <button
                type="button"
                onClick={() => handleCopy("md", briefMarkdown)}
                className="btn-pave btn-pave-dark inline-flex h-8 cursor-pointer items-center gap-1.5 px-3 text-xs"
              >
                {copiedTab === "md" ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-[#12D14B]" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5 text-slate-300" />
                    Copy
                  </>
                )}
              </button>
            ) : null}
          </div>
          <pre className="font-mono max-h-[420px] overflow-auto rounded-xl bg-[#1A244A] p-4 text-xs leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere] text-slate-200">
            {briefMarkdown || "No markdown rendered."}
          </pre>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 p-5 lg:grid-cols-2">
          <div className="min-w-0">
            <h3 className="text-xs font-medium uppercase tracking-wider text-slate-300">
              Run Notes ({runNotes.length})
            </h3>
            {runNotes.length === 0 ? (
              <p className="mt-3 text-xs text-slate-200">No run notes recorded.</p>
            ) : (
              <ul className="mt-3 space-y-2">
                {runNotes.map((note, idx) => (
                  <li
                    key={idx}
                    className="rounded-xl bg-[#1A244A] px-3 py-2 text-xs text-slate-200 [overflow-wrap:anywhere]"
                  >
                    {note}
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="min-w-0">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-medium uppercase tracking-wider text-slate-300">
                Structured Brief JSON
              </h3>
              <button
                type="button"
                onClick={() => handleCopy("json", JSON.stringify(briefJson, null, 2))}
                className="btn-pave btn-pave-dark inline-flex h-8 cursor-pointer items-center gap-1.5 px-3 text-xs"
              >
                {copiedTab === "json" ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-[#12D14B]" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5 text-slate-300" />
                    Copy JSON
                  </>
                )}
              </button>
            </div>
            <pre className="font-mono mt-3 max-h-[380px] overflow-auto rounded-xl bg-[#1A244A] p-4 text-[11px] leading-relaxed text-slate-200">
              {JSON.stringify(briefJson, null, 2)}
            </pre>
          </div>
        </div>
      )}
    </section>
  );
}
