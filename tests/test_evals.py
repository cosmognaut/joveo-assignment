from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

import pytest

from agent import graph as graph_mod
from agent import tools as tools_mod
from agent.prompts import intake_messages
from agent.schemas import (
    BatchAnalysisResult,
    BriefInsight,
    ComputedStats,
    IntakeAssessment,
    JobPosting,
    MarketBrief,
    PostingAnalysis,
    SearchPlan,
)
from agent.stats import compute_market_stats

ROOT = Path(__file__).resolve().parents[1]
SAMPLES_DIR = ROOT / "samples"
NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)
FX_RATES = {"USD": 1.0, "EUR": 0.9, "INR": 85.0}

SAMPLE_DIRS = sorted(p for p in SAMPLES_DIR.iterdir() if p.is_dir()) if SAMPLES_DIR.is_dir() else []


@pytest.fixture(autouse=True)
def _isolate_eval_cache(monkeypatch, tmp_path):
    monkeypatch.setenv("JSEARCH_CACHE", "false")
    monkeypatch.setattr(tools_mod, "CACHE_DIR", tmp_path / "eval-jsearch-cache")


def _split_sentences(text: str) -> list[str]:
    """
    Split summary text into sentences without tripping on decimal figures (16.7%),
    domain names (Trabajo.org), or common abbreviations (U.S., e.g., i.e.).
    """
    masked = re.sub(r"\b(?:U\.S\.|U\.K\.|e\.g\.|i\.e\.|Inc\.|Dr\.)", "ABBR", text.strip())
    masked = re.sub(r"\.(?=org\b|com\b|io\b)", "_DOT_", masked, flags=re.IGNORECASE)
    parts = re.split(r"(?<!\d)(?<=[.!?])\s+(?=[A-Z$])", masked)
    return [p.strip() for p in parts if p.strip()]


def _posting(**kwargs) -> JobPosting:
    base = {
        "id": "1",
        "title": "Senior Backend Engineer",
        "location": "New York, NY",
        "company": "Acme",
        "created_at": "2026-12-10T00:00:00Z",
        "is_remote": False,
        "employment_types": ["FULLTIME"],
        "salary_min": None,
        "salary_max": None,
        "salary_period": "annual",
        "salary_string": None,
        "currency": "USD",
        "country": "US",
        "currency_inferred": False,
        "salary_extracted_from_text": False,
        "publisher": "LinkedIn",
        "highlights": {"Qualifications": ["Python"]},
        "benefits": [],
        "description": "Senior backend role.",
        "url": "https://example.com/job/1",
    }
    base.update(kwargs)
    return JobPosting.model_validate(base)


# --------------------------------------------------------------------------- #
# 1. Sample-Output Grounding & Parity Evals (against samples/*/)
# --------------------------------------------------------------------------- #
def test_samples_directory_has_clear_and_ambiguous_runs():
    assert len(SAMPLE_DIRS) >= 2, f"Expected at least 2 sample directories under {SAMPLES_DIR}"
    has_clear = any(not (d / "clarification.json").exists() for d in SAMPLE_DIRS)
    has_ambiguous = any((d / "clarification.json").exists() for d in SAMPLE_DIRS)
    assert has_clear, "Expected at least one clear sample directory without clarification.json"
    assert has_ambiguous, "Expected at least one ambiguous sample directory with clarification.json"


@pytest.mark.parametrize("sample_dir", SAMPLE_DIRS, ids=[d.name for d in SAMPLE_DIRS])
def test_sample_output_grounding_and_markdown_parity(sample_dir: Path):
    input_path = sample_dir / "input.json"
    brief_json_path = sample_dir / "brief.json"
    brief_md_path = sample_dir / "brief.md"
    clar_path = sample_dir / "clarification.json"

    for required in (input_path, brief_json_path, brief_md_path):
        assert required.is_file(), f"Missing {required}"
        assert required.stat().st_size > 0, f"Empty {required}"

    data = json.loads(brief_json_path.read_text(encoding="utf-8"))
    brief_md = brief_md_path.read_text(encoding="utf-8")

    # Schema integrity
    stats = ComputedStats.model_validate(data["stats"])
    brief = data["brief"]
    expected_brief_keys = {
        "role",
        "location",
        "summary",
        "hiring_outlook",
        "hiring_outlook_reason",
        "insights",
        "recommendations",
        "run_notes",
    }
    assert expected_brief_keys.issubset(brief.keys())

    # No hallucinated sample counts & deterministic confidence integrity
    for insight in brief["insights"]:
        assert 0 <= insight["evidence_count"] <= stats.relevant_count
        expected_conf = stats.pay_confidence if insight["basis"] == "pay" else stats.volume_confidence
        assert insight["confidence"] == expected_conf

    # Format & enum bounds
    assert brief["hiring_outlook"] in {"Favourable", "Competitive", "Hard to fill"}
    assert brief["hiring_outlook_reason"].strip()
    sentences = _split_sentences(brief["summary"])
    assert 2 <= len(sentences) <= 3, f"Expected 2-3 sentences in summary, got {len(sentences)}: {sentences}"

    # Traceable recommendations
    recs = brief["recommendations"]
    top_skill_names = {s.name for s in stats.top_skills}
    publisher_names = {p.name for p in stats.publishers}
    benefit_names = {b.name for b in stats.top_benefits}

    for skill in recs["top_skills"]:
        assert skill in top_skill_names
    for channel in recs["recommended_channels"]:
        assert channel in publisher_names
    for benefit in recs["top_benefits"]:
        assert benefit in benefit_names

    # Salary honesty, provenance & Markdown parity
    if stats.median is None:
        assert "Not disclosed" in recs["salary_band"]
        assert "Not disclosed" in brief_md
    else:
        assert f"{stats.median:,.0f} {stats.target_currency}" in brief_md
        assert f"{stats.disclosure_rate * 100:.1f}%" in brief_md
        if any("Extracted disclosed salary ranges" in n for n in brief["run_notes"]):
            assert any("Extracted disclosed salary ranges from job descriptions" in a for a in stats.assumptions)

    # Ambiguous run audit trail
    if clar_path.exists():
        clar = json.loads(clar_path.read_text(encoding="utf-8"))
        questions = clar.get("questions", [])
        answers = clar.get("answers", [])
        assert 1 <= len(questions) <= 3
        assert len(answers) == len(questions)
        assert all(isinstance(a, str) and a.strip() for a in answers)
        assert "## Run Notes" in brief_md
        joined_notes = "\n".join(str(n) for n in brief["run_notes"])
        for q, a in zip(questions, answers, strict=True):
            assert q in joined_notes
            assert a in joined_notes
            assert q in brief_md
            assert a in brief_md


# --------------------------------------------------------------------------- #
# 2. Scale & Send() Batching Eval (>200 Postings)
# --------------------------------------------------------------------------- #
def test_scale_250_postings_dedupe_and_send_batching(monkeypatch):
    raw_postings: list[dict] = []
    for i in range(235):
        has_salary = i < 35
        raw_postings.append(
            _posting(
                id=f"scale-{i}",
                title=f"Senior Engineer {i}",
                company=f"Company {i % 12}",
                location="New York, NY",
                salary_min=150_000 + i * 1_000 if has_salary else None,
                salary_max=170_000 + i * 1_000 if has_salary else None,
                salary_period="annual" if has_salary else "unknown",
                currency="USD" if has_salary else None,
            ).model_dump()
        )
    # 8 exact ID duplicates
    for i in range(8):
        raw_postings.append(
            _posting(
                id=f"scale-{i}",
                title=f"Different Title Duplicate ID {i}",
                company="Other Co",
                location="Boston, MA",
            ).model_dump()
        )
    # 7 normalized (title, company, location) duplicates with distinct IDs
    for i in range(7):
        idx = 10 + i
        raw_postings.append(
            _posting(
                id=f"dup-tuple-{i}",
                title=f"  senior engineer   {idx} ",
                company=f"  company {idx % 12} ",
                location=" new york, ny ",
            ).model_dump()
        )
    assert len(raw_postings) == 250

    chunk_sizes: list[int] = []
    lock = threading.Lock()

    class FakeBoundLLM:
        def bind_tools(self, tools):
            return self

        def invoke(self, messages):
            return type(
                "AI",
                (),
                {"tool_calls": [{"name": "search_jsearch_jobs", "args": {"query": "senior engineer nyc"}, "id": "t1"}]},
            )()

    def fake_invoke(schema, messages, retries=2):
        if schema is IntakeAssessment:
            return IntakeAssessment(is_ambiguous=False, clarifying_questions=[], assumptions=["Clear scope"])
        if schema is SearchPlan:
            return SearchPlan(
                title_variants=["Senior Engineer"],
                country_code="us",
                local_currency="USD",
                location_query="New York, NY",
                resolved_role="Senior Engineer",
                resolved_location="New York, NY",
                resolved_seniority="Senior",
                resolved_work_mode="any",
            )
        if schema is BatchAnalysisResult:
            ids = re.findall(r"\\?['\"]id\\?['\"]:\s*\\?['\"]([^'\"\\]+)", str(messages))
            with lock:
                chunk_sizes.append(len(ids))
            return BatchAnalysisResult(
                items=[PostingAnalysis(id=pid, relevant=True, skills=["Python", "SQL"]) for pid in ids]
            )
        if schema is MarketBrief:
            return MarketBrief(
                role="Senior Engineer",
                location="New York, NY",
                summary="Active hiring across NYC. Disclosed pay spans 35 postings.",
                recommended_job_title="Senior Engineer",
                insights=[BriefInsight(claim="Strong engineering volume.", basis="volume", evidence_count=999)],
                hiring_outlook="Competitive",
                hiring_outlook_reason="Broad employer demand across 235 postings.",
            )
        raise AssertionError(f"Unexpected schema {schema}")

    monkeypatch.setattr(graph_mod, "get_llm", lambda model=None: FakeBoundLLM())
    monkeypatch.setattr(graph_mod, "invoke_structured", fake_invoke)
    monkeypatch.setattr(graph_mod, "get_fx_rates", lambda: (FX_RATES, []))
    monkeypatch.setattr(tools_mod, "_fetch", lambda params: (raw_postings, None, []))

    graph = graph_mod.build_graph()
    result = graph.invoke(
        {"user_id": "scale-eval", "role": "Senior Engineer", "location": "New York, NY", "work_mode": "any"},
        config={"configurable": {"thread_id": "eval-scale-250"}},
    )

    assert len(result["postings"]) == 235
    assert len(chunk_sizes) == 24
    assert sorted(chunk_sizes, reverse=True) == [10] * 23 + [5]
    assert len(result["batch_results"]) == 235
    assert result["computed_stats"].relevant_count == 235
    assert result["computed_stats"].volume_confidence == "High"
    assert result["computed_stats"].pay_confidence == "High"
    assert result["market_brief"].insights[0].evidence_count == 235


# --------------------------------------------------------------------------- #
# 3. Messy Compensation, Skill Normalization & Failure-Mode Regressions
# --------------------------------------------------------------------------- #
def test_mixed_period_currency_outliers_and_provenance():
    postings = [
        _posting(id="p-annual-usd", salary_min=90_000, salary_max=110_000, salary_period="annual", currency="USD"),
        _posting(id="p-monthly-eur", salary_min=8_250, salary_max=8_250, salary_period="monthly", currency="EUR"),
        _posting(id="p-weekly-usd", salary_min=2_300, salary_max=2_300, salary_period="weekly", currency="USD"),
        _posting(id="p-daily-usd", salary_min=500, salary_max=500, salary_period="daily", currency="USD"),
        _posting(id="p-hourly-usd", salary_min=70, salary_max=70, salary_period="hourly", currency="USD"),
        _posting(id="p-annual-inr", salary_min=10_200_000, salary_max=10_200_000, salary_period="annual", currency="INR"),
        _posting(
            id="p-extracted",
            salary_min=135_000,
            salary_max=145_000,
            salary_period="annual",
            currency="USD",
            salary_extracted_from_text=True,
        ),
        _posting(id="p-missing-curr", salary_min=100_000, salary_max=100_000, salary_period="annual", currency=None),
        _posting(id="p-junk-low", salary_min=500, salary_max=500, salary_period="annual", currency="USD"),
        _posting(id="p-junk-high", salary_min=3_000_000, salary_max=3_000_000, salary_period="annual", currency="USD"),
        _posting(id="p-tukey-high", salary_min=350_000, salary_max=350_000, salary_period="annual", currency="USD"),
    ]
    analyses = [PostingAnalysis(id=p.id, relevant=True, skills=["Python"]) for p in postings]

    stats = compute_market_stats(postings, analyses, FX_RATES, target_currency="USD", now=NOW)
    assert stats.disclosed_count == 10
    assert stats.outliers_dropped == 3
    assert stats.median == 120_000.0
    assert stats.p25 == 114_800.0
    assert stats.p75 == 135_000.0
    assert "Hourly/daily/weekly salaries annualized assuming 40h/week FTE" in stats.assumptions
    assert "Converted non-USD salaries to USD using live FX rates" in stats.assumptions
    assert (
        "Extracted disclosed salary ranges from job descriptions where JSearch structured salary fields were null"
        in stats.assumptions
    )
    assert "No FX rate for unknown; posting p-missing-curr skipped" in stats.assumptions


def test_skill_deduplication_and_display_casing_invariant():
    postings = [_posting(id="s1"), _posting(id="s2"), _posting(id="s3")]
    analyses = [
        PostingAnalysis(id="s1", relevant=True, skills=["Power BI", "powerbi", "Node.js", "nodejs"]),
        PostingAnalysis(id="s2", relevant=True, skills=["powerbi", "nodejs"]),
        PostingAnalysis(id="s3", relevant=True, skills=["Power BI"]),
    ]
    stats = compute_market_stats(postings, analyses, FX_RATES, target_currency="USD", now=NOW)
    counts = {item.name: item.count for item in stats.top_skills}
    assert counts == {"Power BI": 3, "Node.js": 2}


def test_zero_posting_retry_exhaustion_eval(monkeypatch):
    class FakeBoundLLM:
        def bind_tools(self, tools):
            return self

        def invoke(self, messages):
            return type(
                "AI",
                (),
                {"tool_calls": [{"name": "search_jsearch_jobs", "args": {"query": "rare niche role"}, "id": "t1"}]},
            )()

    call_idx = {"n": 0}

    def fake_invoke(schema, messages, retries=2):
        if schema is IntakeAssessment:
            return IntakeAssessment(is_ambiguous=False, clarifying_questions=[], assumptions=[])
        if schema is SearchPlan:
            call_idx["n"] += 1
            return SearchPlan(
                title_variants=[f"Niche Role {call_idx['n']}"],
                country_code="us",
                local_currency="USD",
                location_query="Austin, TX",
            )
        if schema is MarketBrief:
            return MarketBrief(
                role="Niche Role",
                location="Austin, TX",
                summary="Zero relevant postings returned across search retries. Market conditions remain inconclusive.",
                recommended_job_title="Niche Role",
                insights=[BriefInsight(claim="No postings matched search queries.", basis="volume", evidence_count=0)],
                hiring_outlook="Hard to fill",
                hiring_outlook_reason="Search returned zero postings after two broaden attempts.",
            )
        raise AssertionError(f"Unexpected schema {schema}")

    monkeypatch.setattr(graph_mod, "get_llm", lambda model=None: FakeBoundLLM())
    monkeypatch.setattr(graph_mod, "invoke_structured", fake_invoke)
    monkeypatch.setattr(graph_mod, "get_fx_rates", lambda: (FX_RATES, []))
    monkeypatch.setattr(tools_mod, "_fetch", lambda params: ([], None, ["JSearch returned empty results"]))

    # Ensure each retry generates a distinct query string so duplicate-query guard allows broadening
    queries = iter(["niche role q1", "niche role q2", "niche role q3"])

    class MultiQueryLLM(FakeBoundLLM):
        def invoke(self, messages):
            q = next(queries)
            return type(
                "AI",
                (),
                {"tool_calls": [{"name": "search_jsearch_jobs", "args": {"query": q}, "id": q}]},
            )()

    monkeypatch.setattr(graph_mod, "get_llm", lambda model=None: MultiQueryLLM())

    graph = graph_mod.build_graph()
    result = graph.invoke(
        {"user_id": "zero-eval", "role": "Niche Role", "location": "Austin, TX", "work_mode": "any"},
        config={"configurable": {"thread_id": "eval-zero-postings"}},
    )

    assert result["retry_count"] == 2
    assert result["market_brief"] is not None
    assert result["computed_stats"].relevant_count == 0
    assert result["computed_stats"].volume_confidence == "Low"
    assert result["computed_stats"].pay_confidence == "Low"
    assert "JSearch returned empty results" in result["api_warnings"]
    assert any("Search retries exhausted (2/2) with only 0 postings" in n for n in result["run_notes"])


# --------------------------------------------------------------------------- #
# 4. Opt-In Live Prompt-Routing Eval (Skipped Offline by Default)
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not os.getenv("RUN_LIVE_EVALS"), reason="Set RUN_LIVE_EVALS=1 to run live LLM routing evals")
@pytest.mark.parametrize(
    ("role", "location", "seniority", "work_mode", "expected_ambiguous"),
    [
        ("Engineer", "Texas", "", "unspecified", True),
        ("Manager", "India", "", "unspecified", True),
        ("Senior Backend Engineer", "New York, NY", "Senior", "any", False),
        ("Data Analyst", "Bangalore, India", "Mid-level", "hybrid", False),
    ],
)
def test_live_intake_routing(role: str, location: str, seniority: str, work_mode: str, expected_ambiguous: bool):
    assessment = graph_mod.invoke_structured(
        IntakeAssessment,
        intake_messages(role, location, seniority, work_mode),
    )
    assert assessment.is_ambiguous is expected_ambiguous
    if expected_ambiguous:
        assert 1 <= len(assessment.clarifying_questions) <= 3
