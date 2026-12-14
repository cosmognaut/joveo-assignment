from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = ROOT / "samples"
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from langgraph.types import Command  # noqa: E402

from agent.graph import build_graph  # noqa: E402
from agent.markdown import build_brief_json, render_markdown  # noqa: E402
from agent.schemas import ComputedStats, JobPosting, MarketBrief  # noqa: E402


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _extract_interrupt(snapshot: Any) -> dict[str, Any] | None:
    if snapshot is None or not snapshot.next:
        return None
    interrupts = getattr(snapshot, "interrupts", None) or []
    if not interrupts:
        for task in getattr(snapshot, "tasks", None) or []:
            task_interrupts = getattr(task, "interrupts", None) or []
            if task_interrupts:
                interrupts = task_interrupts
                break
    if not interrupts:
        return None
    raw = getattr(interrupts[0], "value", interrupts[0])
    if isinstance(raw, dict):
        return raw
    if hasattr(raw, "model_dump"):
        return raw.model_dump()
    return {"value": raw}


def _stream_run(graph: Any, inputs: Any, thread_id: str) -> tuple[Any, list[str]]:
    cfg = {"configurable": {"thread_id": thread_id}, "max_concurrency": 2}
    trace: list[str] = []
    for chunk in graph.stream(inputs, config=cfg):
        for node in chunk:
            if node == "__interrupt__":
                continue
            trace.append(node)
    snapshot = graph.get_state(cfg)
    return snapshot, trace


def _answer_question(question: str) -> str:
    q = question.lower()
    has_role = any(
        k in q
        for k in (
            "discipline",
            "special",
            "type of engineer",
            "kind of engineer",
            "engineering field",
            "domain",
            "focus",
            "track",
            "role",
            "title",
            "position",
            "function",
            "stack",
        )
    )
    has_loc = any(
        k in q
        for k in (
            "city",
            "metro",
            "location",
            "area",
            "region",
            "statewide",
            "texas",
            "where",
            "geography",
            "market",
        )
    )
    has_sen = any(
        k in q
        for k in (
            "seniority",
            "level",
            "experience",
            "career stage",
            "grade",
            "junior",
            "mid",
            "staff",
            "principal",
        )
    )
    has_mode = any(
        k in q
        for k in (
            "work mode",
            "work-mode",
            "work arrangement",
            "remote",
            "hybrid",
            "onsite",
            "on-site",
            "in-office",
        )
    )
    has_currency = any(k in q for k in ("currency", "usd", "pay unit"))

    parts: list[str] = []
    if has_role and has_sen and not has_loc and not has_mode:
        return "Senior Backend Software Engineer (Senior level)"
    if has_role:
        parts.append("Senior Backend Software Engineer" if not has_sen else "Backend Software Engineer")
    if has_loc:
        parts.append("Austin, TX")
    if has_sen:
        parts.append("Senior")
    if has_mode:
        parts.append("Hybrid")
    if has_currency:
        parts.append("USD")

    if not parts:
        return "Senior Backend Software Engineer in Austin, TX (Hybrid)"
    if len(parts) == 1:
        return parts[0]
    return "; ".join(parts)


def _coerce_stats(raw: Any) -> ComputedStats:
    if isinstance(raw, ComputedStats):
        return raw
    if isinstance(raw, dict):
        return ComputedStats.model_validate(raw)
    raise AssertionError(f"Expected ComputedStats in state, got {type(raw).__name__}")


def _coerce_brief(raw: Any) -> MarketBrief:
    if isinstance(raw, MarketBrief):
        return raw
    if isinstance(raw, dict):
        return MarketBrief.model_validate(raw)
    raise AssertionError(f"Expected MarketBrief in state, got {type(raw).__name__}")


def _export_run(out_dir: Path, values: dict[str, Any], trace: list[str]) -> tuple[ComputedStats, MarketBrief]:
    stats = _coerce_stats(values.get("computed_stats"))
    brief = _coerce_brief(values.get("market_brief"))
    run_notes = list(dict.fromkeys(str(n) for n in (values.get("run_notes") or []) if str(n).strip()))
    api_warnings = list(dict.fromkeys(str(w) for w in (values.get("api_warnings") or []) if str(w).strip()))

    brief_payload = {
        "brief": build_brief_json(brief, stats, run_notes),
        "stats": stats.model_dump(),
        "run_notes": run_notes,
        "api_warnings": api_warnings,
        "trace": trace,
    }
    brief_md = render_markdown(brief, stats, run_notes)

    _write_json(out_dir / "brief.json", brief_payload)
    (out_dir / "brief.md").write_text(brief_md, encoding="utf-8")
    return stats, brief


def _inspect_salaries(values: dict[str, Any]) -> None:
    postings = [
        p if isinstance(p, JobPosting) else JobPosting.model_validate(p)
        for p in (values.get("postings") or [])
    ]
    plan = values.get("search_plan")
    print(f"Inspecting {len(postings)} postings for salary fields (plan={plan}):")
    for p in postings[:20]:
        print(
            f"  - id={p.id!r} title={p.title!r} country={p.country!r} "
            f"currency={p.currency!r} inferred={p.currency_inferred} "
            f"min={p.salary_min} max={p.salary_max} period={p.salary_period} raw={p.salary_string!r}"
        )


DEMO_CACHE_DIR = ROOT / "src" / "agent" / "demo_cache"


def _sync_demo_cache(key: str, values: dict[str, Any]) -> int:
    postings = [
        (p if isinstance(p, JobPosting) else JobPosting.model_validate(p)).model_dump()
        for p in (values.get("postings") or [])
    ]
    _write_json(DEMO_CACHE_DIR / f"{key}.json", {"postings": postings})
    return len(postings)


def run_sample_1(graph: Any) -> tuple[ComputedStats, MarketBrief, dict[str, Any]]:
    out_dir = SAMPLES_DIR / "01_clear_senior_backend_nyc"
    thread_id = "sample-01-clear-senior-backend-nyc"
    input_data = {
        "user_id": "sample-1",
        "role": "Senior Backend Engineer",
        "location": "New York, NY",
        "seniority": "Senior",
        "work_mode": "any",
        "preferred_currency": "USD",
        "require_plan_approval": False,
    }
    _write_json(out_dir / "input.json", input_data)

    print("[Sample 1] Running clear fast-path: Senior Backend Engineer in New York, NY (work_mode='any')...")
    snapshot, trace = _stream_run(graph, input_data, thread_id)
    intr = _extract_interrupt(snapshot)
    if intr is not None or "clarify" in trace or (snapshot is not None and snapshot.next):
        raise AssertionError(f"Sample 1 unexpectedly interrupted/paused: trace={trace}, intr={intr}, next={getattr(snapshot, 'next', None)}")

    values = snapshot.values
    stats, brief = _export_run(out_dir, values, trace)
    n_demo = _sync_demo_cache("senior_backend_nyc", values)
    print(f"[Sample 1] Completed. trace={trace} (synced {n_demo} postings to demo_cache/senior_backend_nyc.json)")
    return stats, brief, values


def run_sample_2(graph: Any) -> tuple[ComputedStats, MarketBrief, list[str], list[str]]:
    out_dir = SAMPLES_DIR / "02_ambiguous_engineer_texas"
    thread_id = "sample-02-ambiguous-engineer-texas"
    input_data = {
        "user_id": "sample-2",
        "role": "Engineer",
        "location": "Texas",
        "seniority": "",
        "work_mode": "unspecified",
        "preferred_currency": None,
        "require_plan_approval": False,
    }
    _write_json(out_dir / "input.json", input_data)

    print("[Sample 2] Running ambiguous HITL path: Engineer in Texas...")
    snapshot, trace_initial = _stream_run(graph, input_data, thread_id)
    intr = _extract_interrupt(snapshot)
    if intr is None or intr.get("type") != "clarification":
        raise AssertionError(f"Sample 2 expected clarification interrupt, got trace={trace_initial}, intr={intr}")

    questions = [str(q) for q in (intr.get("questions") or [])]
    if not questions:
        raise AssertionError(f"Sample 2 clarification interrupt returned empty questions: {intr}")

    answers = [_answer_question(q) for q in questions]
    resume_payload = {
        "answers": [{"question": q, "answer": a} for q, a in zip(questions, answers, strict=True)],
        "role": "Senior Backend Software Engineer",
        "location": "Austin, TX",
        "seniority": "Senior",
        "work_mode": "hybrid",
    }
    _write_json(
        out_dir / "clarification.json",
        {
            "questions": questions,
            "answers": answers,
            "resume_payload": resume_payload,
        },
    )

    print("[Sample 2] Resuming on same thread_id with contextual answers...")
    resumed_snapshot, trace_resumed = _stream_run(graph, Command(resume=resume_payload), thread_id)
    intr_after = _extract_interrupt(resumed_snapshot)
    if intr_after is not None or (resumed_snapshot is not None and resumed_snapshot.next):
        raise AssertionError(
            f"Sample 2 did not finish after resume: trace={trace_resumed}, intr={intr_after}, next={getattr(resumed_snapshot, 'next', None)}"
        )

    full_trace = [*trace_initial, *trace_resumed]
    values = resumed_snapshot.values
    stats, brief = _export_run(out_dir, values, full_trace)
    n_demo = _sync_demo_cache("engineer_texas", values)

    run_notes = values.get("run_notes") or []
    brief_md = (out_dir / "brief.md").read_text(encoding="utf-8")
    if not any(str(n).startswith("Q:") for n in run_notes):
        raise AssertionError(f"Sample 2 run_notes missing clarification Q&A: {run_notes}")
    if "## Run Notes" not in brief_md:
        raise AssertionError("Sample 2 brief.md missing '## Run Notes' section")

    print(f"[Sample 2] Completed. trace={full_trace} (synced {n_demo} postings to demo_cache/engineer_texas.json)")
    return stats, brief, questions, answers


def _fmt_money(val: float | None, currency: str) -> str:
    return f"{val:,.0f} {currency}" if val is not None else "N/A"


def main() -> int:
    graph = build_graph()
    s1_stats, s1_brief, s1_values = run_sample_1(graph)
    s2_stats, s2_brief, s2_questions, s2_answers = run_sample_2(graph)

    print("\n=== Summary ===")
    rows = [
        ("01_clear_senior_backend_nyc", s1_stats, s1_brief),
        ("02_ambiguous_engineer_texas", s2_stats, s2_brief),
    ]
    header = (
        f"{'Sample':<30} {'Fetched':>7} {'Rel':>5} {'Disc':>5} {'Rate':>7} "
        f"{'Median':>12} {'P25':>12} {'P75':>12} {'Curr':>5} {'VolConf':>8} {'PayConf':>8} {'Outlook':<12}"
    )
    print(header)
    print("-" * len(header))
    for name, st, br in rows:
        print(
            f"{name:<30} {st.total_fetched:>7} {st.relevant_count:>5} {st.disclosed_count:>5} "
            f"{st.disclosure_rate * 100:>6.1f}% "
            f"{_fmt_money(st.median, st.target_currency):>12} "
            f"{_fmt_money(st.p25, st.target_currency):>12} "
            f"{_fmt_money(st.p75, st.target_currency):>12} "
            f"{st.target_currency:>5} {st.volume_confidence:>8} {st.pay_confidence:>8} {br.hiring_outlook:<12}"
        )

    print("\n=== Sample 2 Clarification Q&A ===")
    for i, (q, a) in enumerate(zip(s2_questions, s2_answers, strict=True), start=1):
        print(f"  Q{i}: {q}")
        print(f"  A{i}: {a}")

    if s1_stats.disclosed_count == 0 or s1_stats.median is None:
        print("\n[WARNING] Sample 1 had disclosed_count == 0 or median is None; inspecting postings:")
        _inspect_salaries(s1_values)
        return 2

    print("\nSalary sanity check PASSED: Sample 1 returned disclosed salaries and non-null median.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
