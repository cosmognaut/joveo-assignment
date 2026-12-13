from __future__ import annotations

import json
import re
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from agent import graph as graph_mod
from agent import tools as tools_mod
from agent.markdown import build_brief_json, render_markdown
from agent.prompts import (
    INTAKE_SYSTEM,
    analyze_messages,
    broaden_messages,
    intake_messages,
    plan_messages,
)
from agent.schemas import (
    BatchAnalysisResult,
    BriefInsight,
    ComputedStats,
    IntakeAssessment,
    JobPosting,
    MarketBrief,
    NamedCount,
    PostingAnalysis,
    RecencyCounts,
    SearchPlan,
)
from agent.stats import canonicalize_skills, compute_market_stats, dedupe_postings

NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)
FX_RATES = {"USD": 1.0, "INR": 85.0, "EUR": 0.9}


class _FakeStructured:
    def __init__(self, result=None, raise_error=False):
        self._result = result
        self._raise = raise_error

    def invoke(self, messages):
        if self._raise:
            raise RuntimeError("structured output failed")
        return self._result


class _FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {"data": {"jobs": [], "cursor": None}}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("err", request=None, response=self)


@pytest.fixture(autouse=True)
def _isolate_cache(monkeypatch, tmp_path):
    monkeypatch.setenv("JSEARCH_CACHE", "false")
    monkeypatch.setattr(tools_mod, "CACHE_DIR", tmp_path / "jsearch-cache")


def _posting(**kwargs) -> JobPosting:
    base = {
        "id": "1",
        "title": "Python Engineer",
        "location": "Remote",
        "company": "Acme",
        "created_at": "2026-12-10T00:00:00Z",
        "is_remote": True,
        "employment_types": ["FULLTIME"],
        "salary_min": None,
        "salary_max": None,
        "salary_period": "annual",
        "salary_string": None,
        "currency": "USD",
        "country": "US",
        "currency_inferred": False,
        "publisher": "LinkedIn",
        "highlights": {"Qualifications": ["Python"]},
        "benefits": [],
        "description": "Python backend role.",
        "url": "https://example.com/1",
    }
    base.update(kwargs)
    return JobPosting.model_validate(base)


def _job(**kwargs) -> dict:
    base = {
        "job_id": "j1",
        "job_title": "Python Dev",
        "employer_name": "Acme",
        "job_city": "Austin",
        "job_state": "TX",
        "job_country": "US",
        "job_is_remote": True,
        "job_employment_types": ["FULLTIME"],
        "job_posted_at_datetime_utc": "2026-12-01T00:00:00Z",
        "job_min_salary": 100000,
        "job_max_salary": 120000,
        "job_salary_period": "YEAR",
        "job_salary_string": "$100k - $120k a year",
        "job_publisher": "LinkedIn",
        "job_highlights": {"Qualifications": ["Python", "SQL"]},
        "job_benefits": ["health_insurance"],
        "job_description": "Build APIs.",
        "job_apply_link": "https://example.com/apply",
    }
    base.update(kwargs)
    return base


# --------------------------------------------------------------------------- #
# stats.py
# --------------------------------------------------------------------------- #
def test_dedupe_by_id_and_normalized_tuple():
    a = _posting(id="1", title="Python  Engineer", company="Acme", location="Remote")
    dup_id = _posting(id="1", title="Other", company="Other", location="Other")
    dup_tuple = _posting(id="2", title="python engineer", company="acme", location="remote  ")
    other = _posting(id="3", title="Go Dev", company="Other", location="Berlin")
    out = dedupe_postings([a], [dup_id, dup_tuple, other])
    assert [p.id for p in out] == ["1", "3"]


def test_canonicalize_skills_punctuation_and_display_preference():
    assert canonicalize_skills(["power bi", "Power BI", "PowerBI"]) == ["Power BI"]
    assert canonicalize_skills(["sql", "SQL", "Node.js", "NodeJS"]) == ["SQL", "Node.js"]


def test_compute_stats_skill_once_per_posting_and_relevance_filter():
    postings = [_posting(id="1"), _posting(id="2"), _posting(id="3")]
    analyses = [
        PostingAnalysis(id="1", relevant=True, skills=["Python", "power bi", "Power BI"]),
        PostingAnalysis(id="2", relevant=True, skills=["PowerBI"]),
        PostingAnalysis(id="3", relevant=False, skills=["Java"]),
    ]
    stats = compute_market_stats(postings, analyses, FX_RATES, now=NOW)
    assert stats.total_fetched == 3
    assert stats.relevant_count == 2
    top = {s.name: s.count for s in stats.top_skills}
    assert top["Python"] == 1
    assert top["Power BI"] == 2
    assert "Java" not in top


def test_salary_normalization_all_periods_and_fte_assumption():
    postings = [
        _posting(id="1", salary_min=100000, salary_max=120000, salary_period="annual"),
        _posting(id="2", salary_min=5000, salary_max=5000, salary_period="monthly"),
        _posting(id="3", salary_min=1500, salary_max=1500, salary_period="weekly"),
        _posting(id="4", salary_min=400, salary_max=400, salary_period="daily"),
        _posting(id="5", salary_min=50, salary_max=50, salary_period="hourly"),
    ]
    analyses = [PostingAnalysis(id=str(i), relevant=True) for i in range(1, 6)]
    stats = compute_market_stats(postings, analyses, FX_RATES, target_currency="USD", now=NOW)
    # Annualized USD: 110000, 60000, 78000, 104000, 104000 -> sorted [60k, 78k, 104k, 104k, 110k]
    assert stats.disclosed_count == 5
    assert stats.median == 104000.0
    assert stats.p25 == 78000.0
    assert stats.p75 == 104000.0
    assert stats.pay_confidence == "Medium"
    assert any("40h/week FTE" in a for a in stats.assumptions)


def test_fx_conversion_target_currency_and_missing_rate_skip():
    postings = [
        _posting(id="1", salary_min=850000, salary_max=850000, currency="INR", currency_inferred=True),
        _posting(id="2", salary_min=50000, salary_max=50000, currency="ZZZ"),
    ]
    analyses = [PostingAnalysis(id="1", relevant=True), PostingAnalysis(id="2", relevant=True)]
    stats = compute_market_stats(postings, analyses, FX_RATES, target_currency="INR", now=NOW)
    # 850,000 INR / 85 = 10,000 USD * 85 = 850,000 INR; ZZZ skipped
    assert stats.disclosed_count == 1
    assert stats.median == 850000.0
    assert stats.currency_inferred is True
    assert any("ZZZ" in a for a in stats.assumptions)

    eur_stats = compute_market_stats(
        [_posting(id="e1", salary_min=90000, salary_max=90000, currency="EUR")],
        [PostingAnalysis(id="e1", relevant=True)],
        FX_RATES,
        target_currency="USD",
        now=NOW,
    )
    assert eur_stats.median == 100000.0
    assert "Converted non-USD salaries to USD using live FX rates" in eur_stats.assumptions


def test_unsupported_target_currency_falls_back_to_usd():
    postings = [_posting(id="1", salary_min=100000, salary_max=100000)]
    analyses = [PostingAnalysis(id="1", relevant=True)]
    stats = compute_market_stats(postings, analyses, FX_RATES, target_currency="XYZ", now=NOW)
    assert stats.target_currency == "USD"
    assert stats.median == 100000.0
    assert any("Unsupported target currency 'XYZ'" in a for a in stats.assumptions)


def test_zero_salaries_and_confidence():
    postings = [_posting(id=str(i)) for i in range(5)]
    analyses = [PostingAnalysis(id=str(i), relevant=True) for i in range(5)]
    stats = compute_market_stats(postings, analyses, FX_RATES, now=NOW)
    assert stats.median is None and stats.p25 is None
    assert stats.volume_confidence == "Low"
    assert stats.pay_confidence == "Low"
    assert any("No disclosed salaries" in a for a in stats.assumptions)


def test_outlier_bounds_and_zero_iqr_guard():
    postings = [
        _posting(id="low", salary_min=500, salary_max=500),
        _posting(id="high", salary_min=3_000_000, salary_max=3_000_000),
        _posting(id="1", salary_min=100000, salary_max=100000),
        _posting(id="2", salary_min=100000, salary_max=100000),
        _posting(id="3", salary_min=100000, salary_max=100000),
        _posting(id="4", salary_min=100000, salary_max=100000),
        _posting(id="5", salary_min=120000, salary_max=120000),
    ]
    analyses = [PostingAnalysis(id=p.id, relevant=True) for p in postings]
    stats = compute_market_stats(postings, analyses, FX_RATES, now=NOW)
    # 500 & 3M dropped by USD sanity bounds; remaining 5 have q1==q3==100k (iqr==0) so 120k is kept
    assert stats.outliers_dropped == 2
    assert stats.median == 100000.0


def test_inr_high_nominal_salary_not_dropped_as_outlier():
    postings = [_posting(id="1", salary_min=2_500_000, salary_max=2_500_000, currency="INR")]
    analyses = [PostingAnalysis(id="1", relevant=True)]
    stats = compute_market_stats(postings, analyses, FX_RATES, target_currency="INR", now=NOW)
    assert stats.outliers_dropped == 0
    assert stats.disclosed_count == 1
    assert stats.median == 2_500_000.0


def test_recency_and_top_benefits_aggregation():
    postings = [
        _posting(id="1", created_at="2026-12-10T00:00:00Z", benefits=["health_insurance", "401k"]),
        _posting(id="2", created_at="2025-12-01T00:00:00Z", benefits=["HEALTH_INSURANCE"]),
        _posting(id="3", created_at=None, benefits=[]),
    ]
    analyses = [PostingAnalysis(id=p.id, relevant=True) for p in postings]
    stats = compute_market_stats(postings, analyses, FX_RATES, now=NOW)
    assert stats.recency == RecencyCounts(days_0_7=1, older_than_30d=1, unknown=1)
    assert stats.top_benefits[0] == NamedCount(name="Health Insurance", count=2)


# --------------------------------------------------------------------------- #
# tools.py (/search-v2 + get_fx_rates)
# --------------------------------------------------------------------------- #
def test_tool_maps_v2_fields_and_does_not_infer_currency(monkeypatch, tmp_path):
    monkeypatch.setenv("JSEARCH_PROVIDER", "openwebninja")
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    monkeypatch.setattr(tools_mod, "CACHE_DIR", tmp_path)
    captured = {}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, headers=None, params=None):
            captured["url"] = url
            captured["headers"] = headers
            captured["params"] = params
            return _FakeResponse(200, {"data": {"jobs": [_job()], "cursor": "next123"}})

    monkeypatch.setattr(tools_mod.httpx, "Client", FakeClient)
    result = tools_mod.search_jsearch_jobs.invoke({"query": "python", "country": " US ", "date_posted": " WEEK "})
    assert captured["url"] == "https://api.openwebninja.com/jsearch/search-v2"
    assert captured["headers"]["x-api-key"] == "k"
    assert "work_from_home" not in captured["params"]
    assert captured["params"]["country"] == "us"
    assert captured["params"]["date_posted"] == "week"
    assert result["next_cursor"] == "next123"
    p = result["postings"][0]
    assert p["id"] == "j1"
    assert p["location"] == "Austin, TX, US"
    assert p["is_remote"] is True
    assert p["employment_types"] == ["FULLTIME"]
    assert p["salary_period"] == "annual"
    assert p["currency"] is None
    assert p["currency_inferred"] is False
    assert p["benefits"] == ["health_insurance"]


def test_tool_sends_work_from_home_only_when_true(monkeypatch, tmp_path):
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    monkeypatch.setattr(tools_mod, "CACHE_DIR", tmp_path)
    seen_params = []

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, headers=None, params=None):
            seen_params.append(dict(params))
            return _FakeResponse(200, {"data": {"jobs": [], "cursor": None}})

    monkeypatch.setattr(tools_mod.httpx, "Client", FakeClient)
    tools_mod.search_jsearch_jobs.invoke({"query": "python", "work_from_home": False})
    tools_mod.search_jsearch_jobs.invoke({"query": "python", "work_from_home": True, "cursor": "c1"})
    assert "work_from_home" not in seen_params[0]
    assert seen_params[1]["work_from_home"] == "true"
    assert seen_params[1]["cursor"] == "c1"


def test_tool_rapidapi_headers_and_v2_url(monkeypatch, tmp_path):
    monkeypatch.setenv("JSEARCH_PROVIDER", "rapidapi")
    monkeypatch.setenv("JSEARCH_API_KEY", "rk")
    monkeypatch.setattr(tools_mod, "CACHE_DIR", tmp_path)
    captured = {}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, headers=None, params=None):
            captured["url"] = url
            captured["headers"] = headers
            return _FakeResponse(200, {"data": []})

    monkeypatch.setattr(tools_mod.httpx, "Client", FakeClient)
    tools_mod.search_jsearch_jobs.invoke({"query": "python"})
    assert captured["url"] == "https://jsearch.p.rapidapi.com/search-v2"
    assert captured["headers"]["x-rapidapi-key"] == "rk"
    assert captured["headers"]["x-rapidapi-host"] == "jsearch.p.rapidapi.com"


def test_tool_cache_roundtrip_and_caps_num_pages(monkeypatch, tmp_path):
    monkeypatch.setenv("JSEARCH_CACHE", "true")
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    monkeypatch.setenv("JSEARCH_MAX_PAGES", "2")
    monkeypatch.setattr(tools_mod, "CACHE_DIR", tmp_path)
    seen = {}
    calls = {"n": 0}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, headers=None, params=None):
            calls["n"] += 1
            seen.update(params)
            return _FakeResponse(200, {"data": {"jobs": [_job()], "cursor": "cur1"}})

    monkeypatch.setattr(tools_mod.httpx, "Client", FakeClient)
    first = tools_mod.search_jsearch_jobs.invoke({"query": "python", "num_pages": 10})
    second = tools_mod.search_jsearch_jobs.invoke({"query": "python", "num_pages": 10})
    assert seen["num_pages"] == "2"
    assert first["cached"] is False
    assert second["cached"] is True
    assert second["next_cursor"] == "cur1"
    assert calls["n"] == 1


def test_tool_retries_429_timeout_and_skips_failed_cache(monkeypatch, tmp_path):
    monkeypatch.setenv("JSEARCH_CACHE", "true")
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    monkeypatch.setattr(tools_mod, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(tools_mod.time, "sleep", lambda *_: None)
    seq = [_FakeResponse(429), httpx.TimeoutException("timeout"), _FakeResponse(200, {"data": [_job()]})]
    calls = {"n": 0}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, *a, **k):
            item = seq[calls["n"]]
            calls["n"] += 1
            if isinstance(item, Exception):
                raise item
            return item

    monkeypatch.setattr(tools_mod.httpx, "Client", FakeClient)
    r = tools_mod.search_jsearch_jobs.invoke({"query": "python"})
    assert len(r["postings"]) == 1
    assert calls["n"] == 3


def test_tool_missing_api_key_and_failed_call_not_cached(monkeypatch, tmp_path):
    monkeypatch.delenv("JSEARCH_API_KEY", raising=False)
    res = tools_mod.search_jsearch_jobs.invoke({"query": "python"})
    assert res["postings"] == []
    assert "JSEARCH_API_KEY is not configured" in res["warnings"]

    monkeypatch.setenv("JSEARCH_CACHE", "true")
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    monkeypatch.setattr(tools_mod, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(tools_mod.time, "sleep", lambda *_: None)

    class FailClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, *a, **k):
            return _FakeResponse(503)

    monkeypatch.setattr(tools_mod.httpx, "Client", FailClient)
    failed = tools_mod.search_jsearch_jobs.invoke({"query": "python"})
    assert failed["postings"] == [] and failed["warnings"]
    assert list(tmp_path.glob("*.json")) == []


def test_tool_extended_period_map(monkeypatch, tmp_path):
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    monkeypatch.setattr(tools_mod, "CACHE_DIR", tmp_path)
    periods = {"YEARLY": "annual", "MONTHLY": "monthly", "WEEKLY": "weekly", "DAILY": "daily", "HOURLY": "hourly"}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, headers=None, params=None):
            return _FakeResponse(200, {"data": [dict(_job(), job_id=k, job_salary_period=k) for k in periods]})

    monkeypatch.setattr(tools_mod.httpx, "Client", FakeClient)
    r = tools_mod.search_jsearch_jobs.invoke({"query": "python"})
    assert {p["id"]: p["salary_period"] for p in r["postings"]} == periods


def test_tool_null_and_zero_num_pages(monkeypatch, tmp_path):
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    monkeypatch.setenv("JSEARCH_MAX_PAGES", "3")
    monkeypatch.setattr(tools_mod, "CACHE_DIR", tmp_path)
    seen = []

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, headers=None, params=None):
            seen.append(params["num_pages"])
            return _FakeResponse(200, {"data": []})

    monkeypatch.setattr(tools_mod.httpx, "Client", FakeClient)
    tools_mod.search_jsearch_jobs.invoke({"query": "python", "num_pages": None})
    tools_mod.search_jsearch_jobs.invoke({"query": "python2", "num_pages": 0})
    assert seen == ["3", "3"]


def test_get_fx_rates_fetches_caches_and_degrades(monkeypatch, tmp_path):
    cache_dir = tmp_path / "jsearch"
    cache_dir.mkdir(parents=True)
    monkeypatch.setattr(tools_mod, "CACHE_DIR", cache_dir)
    calls = {"n": 0}

    class FxClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url):
            calls["n"] += 1
            return _FakeResponse(200, {"result": "success", "rates": {"USD": 1.0, "INR": 86.0}})

    monkeypatch.setattr(tools_mod.httpx, "Client", FxClient)
    rates1, warn1 = tools_mod.get_fx_rates()
    rates2, warn2 = tools_mod.get_fx_rates()
    assert rates1 == {"USD": 1.0, "INR": 86.0} and warn1 == []
    assert rates2 == rates1 and warn2 == []
    assert calls["n"] == 1

    # Expired cache + broken network -> degrades gracefully to USD-only with warning
    (tmp_path / "fx_rates.json").unlink()

    class BrokenFxClient(FxClient):
        def get(self, url):
            raise httpx.ConnectError("offline")

    monkeypatch.setattr(tools_mod.httpx, "Client", BrokenFxClient)
    rates3, warn3 = tools_mod.get_fx_rates()
    assert rates3 == {"USD": 1.0}
    assert warn3 and "offline" in warn3[0]


def test_description_salary_fallback_positive_cases():
    cases = [
        ("The salary range for this role is $195,000 - $230,000 per year.", "US", 195000.0, 230000.0, "annual", "USD"),
        ("Compensation Range: $220K - $260K", "US", 220000.0, 260000.0, "annual", "USD"),
        ("Pay rates are between $165,000 and $180,000 per year.", "US", 165000.0, 180000.0, "annual", "USD"),
        ("New York Pay Range: $150,567.28 - $225,850.92", "US", 150567.28, 225850.92, "annual", "USD"),
        ("Contract rate: $75 - $95 per hour.", "US", 75.0, 95.0, "hourly", "USD"),
        ("Hourly rate: $70/hr - $90/hr W2.", "US", 70.0, 90.0, "hourly", "USD"),
        ("Base package: £80,000 - £100,000", "GB", 80000.0, 100000.0, "annual", "GBP"),
        ("Compensation: €75,000 - €95,000", "DE", 75000.0, 95000.0, "annual", "EUR"),
        ("Target range: USD 150,000 - 180,000", None, 150000.0, 180000.0, "annual", "USD"),
        ("Salary: $120,000 - $150,000 CAD", "CA", 120000.0, 150000.0, "annual", None),
    ]
    for text, country, exp_min, exp_max, exp_period, exp_curr in cases:
        s_min, s_max, s_period, s_curr, s_str = tools_mod._extract_salary_from_text(text, country)
        assert s_min == exp_min, text
        assert s_max == exp_max, text
        assert s_period == exp_period, text
        assert s_curr == exp_curr, text
        assert s_str is not None, text


def test_description_salary_fallback_negative_cases_and_precedence():
    negatives = [
        ("Raised $150,000 - $200,000 in seed funding last quarter.", "US"),
        ("Eligible for a $5,000 - $10,000 sign-on bonus upon joining.", "US"),
        ("Receive $50,000 - $80,000 equity grant per year.", "US"),
        ("Range is $50,000 - $300,000 depending on track.", "US"),  # high > 3 * low
        ("Team budget $50 - $75 for snacks.", "US"),  # < 20k without explicit period
    ]
    for text, country in negatives:
        s_min, s_max, s_period, s_curr, s_str = tools_mod._extract_salary_from_text(text, country)
        assert (s_min, s_max, s_period, s_curr, s_str) == (None, None, "unknown", None, None), text

    # Structured JSearch salary fields always take precedence over description text
    raw = _job(
        job_min_salary=140000,
        job_max_salary=160000,
        job_salary_period="YEAR",
        job_salary_string="$140k - $160k",
        job_description="Salary range: $195,000 - $230,000 per year.",
    )
    mapped = tools_mod._map_posting(raw)
    assert mapped.salary_min == 140000.0
    assert mapped.salary_max == 160000.0
    assert mapped.salary_extracted_from_text is False

    # Null structured salary falls back to description text
    raw_null = _job(
        job_min_salary=None,
        job_max_salary=None,
        job_salary_period=None,
        job_salary_string=None,
        job_description="The salary range for this role is $195,000 - $230,000 per year.",
    )
    mapped_fallback = tools_mod._map_posting(raw_null)
    assert mapped_fallback.salary_min == 195000.0
    assert mapped_fallback.salary_max == 230000.0
    assert mapped_fallback.salary_period == "annual"
    assert mapped_fallback.currency == "USD"
    assert mapped_fallback.salary_extracted_from_text is True


def test_compute_stats_logs_salary_text_extraction_provenance():
    p = _posting(
        id="ext-1",
        salary_min=195000.0,
        salary_max=230000.0,
        salary_period="annual",
        currency="USD",
        salary_extracted_from_text=True,
    )
    stats = compute_market_stats([p], [PostingAnalysis(id="ext-1", relevant=True)], FX_RATES, now=NOW)
    assert stats.disclosed_count == 1
    assert stats.median == 212500.0
    assert (
        "Extracted disclosed salary ranges from job descriptions where JSearch structured salary fields were null"
        in stats.assumptions
    )



# --------------------------------------------------------------------------- #
# prompts.py & markdown.py
# --------------------------------------------------------------------------- #
def test_prompts_contracts():
    assert 'work_mode="any" is an explicit choice' in INTAKE_SYSTEM
    im = intake_messages("Engineer", "Texas", "", "unspecified")
    assert "Seniority: unspecified" in im[-1]["content"]

    pm = plan_messages("Engineer", "Texas", "", [], "remote", [{"question": "City?", "answer": "Austin"}])
    assert "Austin" in pm[-1]["content"]
    assert "Work mode: remote" in pm[-1]["content"]

    bm = broaden_messages("Python", "Remote", SearchPlan(title_variants=["Python"]), retry_count=1, executed_queries=["q1"])
    assert "executed_queries: ['q1']" in bm[-1]["content"]

    am_hi = analyze_messages("Python", "Remote", [_posting(highlights={"Qualifications": ["SQL"]}, description="x" * 900)], "hybrid", "Senior")
    assert "'highlights':" in am_hi[-1]["content"]
    assert len(am_hi[-1]["content"]) < 900


def test_markdown_and_build_brief_json():
    brief = MarketBrief(
        role="Python Engineer",
        location="Bengaluru",
        summary="Healthy market.",
        recommended_job_title="Senior Python Engineer",
        insights=[
            BriefInsight(claim="High skill demand.", basis="volume", evidence_count=12),
            BriefInsight(claim="Clear salary spread.", basis="pay", evidence_count=6),
        ],
        hiring_outlook="Competitive",
        hiring_outlook_reason="Multiple employers bidding.",
    )
    stats = ComputedStats(
        total_fetched=20,
        relevant_count=15,
        disclosed_count=6,
        disclosure_rate=0.4,
        median=2_400_000,
        p25=2_000_000,
        p75=2_800_000,
        target_currency="INR",
        volume_confidence="Medium",
        pay_confidence="Medium",
        top_skills=[NamedCount(name="Python", count=14)],
        publishers=[NamedCount(name="LinkedIn", count=10)],
        top_benefits=[NamedCount(name="Health Insurance", count=5)],
    )
    notes = ["Inferred currency INR"]
    payload = build_brief_json(brief, stats, notes)
    assert payload["insights"][0]["confidence"] == "Medium"
    assert payload["recommendations"]["salary_band"] == "2,000,000-2,800,000 INR"
    assert payload["recommendations"]["top_benefits"] == ["Health Insurance"]
    assert payload["run_notes"] == notes

    md = render_markdown(brief, stats, notes)
    assert "40.0%" in md
    assert "2,400,000 INR (middle 50%: 2,000,000-2,800,000 INR)" in md
    assert "## Run Notes" in md

    md_empty = render_markdown(brief, None)
    assert "Not disclosed (insufficient salary data)" in md_empty


# --------------------------------------------------------------------------- #
# graph.py (LLM wrappers, HITL, tool planning, broadening, fanout, brief)
# --------------------------------------------------------------------------- #
def test_get_llm_config_and_thinking_level(monkeypatch):
    captured = {}

    def fake_chat_openai(**kwargs):
        captured.clear()
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(graph_mod, "ChatOpenAI", fake_chat_openai)
    monkeypatch.setattr(graph_mod, "API_KEY", "secret")
    monkeypatch.setattr(graph_mod, "BASE_URL", "https://ai.example/v1/chat/completions/")
    monkeypatch.setattr(graph_mod, "MODEL", "custom-model")

    monkeypatch.setattr(graph_mod, "THINKING_LEVEL", "low")
    graph_mod.get_llm()
    assert captured["api_key"] == "secret"
    assert captured["base_url"] == "https://ai.example/v1"
    assert captured["model"] == "custom-model"
    assert captured["reasoning_effort"] == "low"

    monkeypatch.setattr(graph_mod, "THINKING_LEVEL", "off")
    graph_mod.get_llm()
    assert captured["reasoning_effort"] == "none"

    monkeypatch.setattr(graph_mod, "THINKING_LEVEL", None)
    graph_mod.get_llm()
    assert captured["reasoning_effort"] is None
    assert captured["timeout"] == 45.0
    assert captured["max_retries"] == 0


def test_invoke_structured_json_fallback_and_model_fallback(monkeypatch):
    class FakeJsonLLM:
        def __init__(self, payload, raise_structured=False):
            self.payload = payload
            self.raise_structured = raise_structured

        def with_structured_output(self, schema):
            return _FakeStructured(None, raise_error=self.raise_structured)

        def invoke(self, messages):
            return AIMessage(content=self.payload)

    monkeypatch.setattr(graph_mod, "MODEL", "primary")
    monkeypatch.setattr(graph_mod, "FALLBACK_MODEL", "primary")
    monkeypatch.setattr(
        graph_mod,
        "get_llm",
        lambda model=None: FakeJsonLLM('Here:\n```json\n{"title_variants": ["From JSON"], "country_code": "us"}\n```'),
    )
    assert graph_mod.invoke_structured(SearchPlan, [{"role": "user", "content": "hi"}]).title_variants == ["From JSON"]

    monkeypatch.setattr(
        graph_mod,
        "get_llm",
        lambda model=None: FakeJsonLLM('{"title_variants": ["After Error"], "country_code": "us"}', raise_structured=True),
    )
    assert graph_mod.invoke_structured(SearchPlan, [{"role": "user", "content": "hi"}]).title_variants == ["After Error"]

    calls = []

    class FallbackLLM:
        def __init__(self, model):
            self.model = model

        def with_structured_output(self, schema):
            return self

        def invoke(self, messages):
            calls.append(self.model)
            if self.model == "primary":
                raise ValueError("boom")
            return SearchPlan(title_variants=["Fallback"], country_code="us")

    monkeypatch.setattr(graph_mod, "FALLBACK_MODEL", "fallback")
    monkeypatch.setattr(graph_mod, "get_llm", lambda model=None: FallbackLLM(model))
    assert graph_mod.invoke_structured(SearchPlan, [{"role": "user", "content": "hi"}]).title_variants == ["Fallback"]
    assert "fallback" in calls


def test_invoke_structured_prefers_json_for_chat_openai_and_backs_off_429(monkeypatch):
    class FakeChatOpenAI(graph_mod.ChatOpenAI):
        pass

    events = []
    sleeps = []
    fake_llm = FakeChatOpenAI(model="primary", api_key="k")

    def fake_invoke_json(schema, llm, messages):
        events.append("json")
        if len(events) == 1:
            err = RuntimeError("Error code: 429 - Too Many Requests")
            err.status_code = 429
            raise err
        return SearchPlan(title_variants=["Fast JSON"], country_code="us")

    def boom_structured(self, schema):
        events.append("structured")
        raise AssertionError("with_structured_output should not be called on 429 or when JSON succeeds")

    monkeypatch.setattr(graph_mod, "MODEL", "primary")
    monkeypatch.setattr(graph_mod, "FALLBACK_MODEL", "primary")
    monkeypatch.setattr(graph_mod, "get_llm", lambda model=None: fake_llm)
    monkeypatch.setattr(graph_mod, "_invoke_json", fake_invoke_json)
    monkeypatch.setattr(FakeChatOpenAI, "with_structured_output", boom_structured)
    monkeypatch.setattr(graph_mod.time, "sleep", lambda s: sleeps.append(s))

    res = graph_mod.invoke_structured(SearchPlan, [{"role": "user", "content": "hi"}])
    assert res.title_variants == ["Fast JSON"]
    assert events == ["json", "json"]
    assert len(sleeps) == 1
    assert 2.8 <= sleeps[0] <= 3.8


def _fake_invoke(monkeypatch, *, ambiguous=False, questions=None, work_mode="unspecified", batch_skills=None):
    def fake(schema, messages, retries=2):
        if schema is IntakeAssessment:
            flag = ambiguous() if callable(ambiguous) else ambiguous
            qs = questions if questions is not None else (["Which city?"] if flag else [])
            return IntakeAssessment(is_ambiguous=flag, clarifying_questions=qs, assumptions=["Assuming mid-level"])
        if schema is SearchPlan:
            return SearchPlan(
                title_variants=["Python Engineer"],
                country_code="in",
                local_currency="INR",
                location_query="Bengaluru",
                target_count=20,
                work_from_home=False,
                resolved_role="Python Engineer",
                resolved_location="Bengaluru",
                resolved_seniority="Senior",
                resolved_work_mode=work_mode,
            )
        if schema is BatchAnalysisResult:
            ids = re.findall(r"\\?['\"]id\\?['\"]:\s*\\?['\"]([^'\"\\]+)", str(messages))
            skills = batch_skills or ["Python", "power bi", "Power BI"]
            return BatchAnalysisResult(items=[PostingAnalysis(id=i, relevant=True, skills=list(skills)) for i in ids])
        if schema is MarketBrief:
            return MarketBrief(
                role="Python Engineer",
                location="Bengaluru",
                summary="Solid market.",
                recommended_job_title="Senior Python Engineer",
                insights=[BriefInsight(claim="Python leads.", basis="volume", evidence_count=999)],
                hiring_outlook="Favourable",
                hiring_outlook_reason="Steady supply.",
            )
        raise AssertionError(schema)

    monkeypatch.setattr(graph_mod, "invoke_structured", fake)
    monkeypatch.setattr(graph_mod, "get_fx_rates", lambda: (FX_RATES, []))


def _fake_llm_for_tools(monkeypatch, queries=None):
    queries = queries or ["python engineer"]
    idx = {"n": 0}

    class FakeBound:
        def invoke(self, messages):
            i = idx["n"]
            idx["n"] += 1
            q = queries[min(i, len(queries) - 1)]
            return AIMessage(
                content="",
                tool_calls=[{"name": "search_jsearch_jobs", "args": {"query": q, "page": 99}, "id": "c1"}],
            )

    class FakeLLM:
        def bind_tools(self, tools):
            return FakeBound()

    monkeypatch.setattr(graph_mod, "get_llm", lambda model=None: FakeLLM())


def _many_raw_postings(n=21, country="US", currency=None, salary_min=None) -> list[dict]:
    return [
        _posting(
            id=f"p-{i}",
            title=f"Python Engineer {i}",
            company=f"Co{i % 5}",
            location="Bengaluru",
            country=country,
            currency=currency,
            salary_min=salary_min,
            salary_max=salary_min,
        ).model_dump()
        for i in range(n)
    ]


def test_graph_happy_path_strict_msgpack_and_chunk10_fanout(monkeypatch):
    monkeypatch.setenv("LANGGRAPH_STRICT_MSGPACK", "true")
    _fake_invoke(monkeypatch, work_mode="remote")
    _fake_llm_for_tools(monkeypatch)
    captured_params = []

    def fake_fetch(params):
        captured_params.append(dict(params))
        return _many_raw_postings(21, country="IN", salary_min=2_500_000), None, []

    monkeypatch.setattr(tools_mod, "_fetch", fake_fetch)
    g = graph_mod.build_graph()
    result = g.invoke(
        {"user_id": "u1", "role": "Python", "location": "Bengaluru", "work_mode": "remote"},
        config={"configurable": {"thread_id": "t-happy"}},
    )
    assert len(captured_params) == 1
    assert captured_params[0]["work_from_home"] is True
    assert len(result["postings"]) == 21
    assert len(result["batch_results"]) == 21
    assert "brief_markdown" not in result
    assert result["computed_stats"].relevant_count == 21
    assert result["computed_stats"].currency_inferred is True
    assert result["computed_stats"].target_currency == "INR"
    assert result["market_brief"].insights[0].evidence_count == 21
    assert dict((s.name, s.count) for s in result["computed_stats"].top_skills)["Power BI"] == 21


def test_graph_empty_clarifying_questions_skips_clarify(monkeypatch):
    _fake_invoke(monkeypatch, ambiguous=True, questions=[])
    _fake_llm_for_tools(monkeypatch)
    monkeypatch.setattr(tools_mod, "_fetch", lambda params: (_many_raw_postings(15), None, []))
    g = graph_mod.build_graph()
    result = g.invoke({"user_id": "u", "role": "Python", "location": "Remote"}, config={"configurable": {"thread_id": "t-eq"}})
    assert "__interrupt__" not in result
    assert result["market_brief"] is not None


def test_graph_ambiguous_clarify_modes_and_store_persistence(monkeypatch):
    store = InMemoryStore()
    _fake_invoke(monkeypatch, ambiguous=True, questions=["Which city?", "Which work mode?"])
    _fake_llm_for_tools(monkeypatch)
    monkeypatch.setattr(tools_mod, "_fetch", lambda params: (_many_raw_postings(16), None, []))
    g = graph_mod.build_graph(store=store)

    cfg1 = {"configurable": {"thread_id": "t-clarify-1"}}
    r1 = g.invoke({"user_id": "same", "role": "Engineer", "location": ""}, config=cfg1)
    assert r1["__interrupt__"][0].value["type"] == "clarification"
    assert "Assuming mid-level" not in r1.get("run_notes", [])

    r1 = g.invoke(Command(resume={"answers": ["Bengaluru"], "work_mode": "REMOTE", "preferred_currency": "eur"}), config=cfg1)
    assert r1["preferred_currency"] == "EUR"
    assert r1["work_mode"] == "remote"
    assert r1["clarifying_answers"] == [
        {"question": "Which city?", "answer": "Bengaluru"},
        {"question": "Which work mode?", "answer": ""},
    ]
    assert any("(skipped; proceeding with assumptions)" in n for n in r1["run_notes"])

    # Second run for same user inherits EUR currency from store
    _fake_invoke(monkeypatch, ambiguous=False)
    cfg2 = {"configurable": {"thread_id": "t-clarify-2"}}
    r2 = g.invoke({"user_id": "same", "role": "Python", "location": "Bengaluru"}, config=cfg2)
    assert r2["preferred_currency"] == "EUR"


def test_graph_clear_run_persists_preferred_currency(monkeypatch):
    store = InMemoryStore()
    _fake_invoke(monkeypatch, ambiguous=False)
    _fake_llm_for_tools(monkeypatch)
    monkeypatch.setattr(tools_mod, "_fetch", lambda params: (_many_raw_postings(16), None, []))
    g = graph_mod.build_graph(store=store)

    r1 = g.invoke(
        {"user_id": "clear-user", "role": "Python", "location": "Toronto", "preferred_currency": "cad"},
        config={"configurable": {"thread_id": "t-clear-1"}},
    )
    assert r1["preferred_currency"] == "CAD"

    r2 = g.invoke(
        {"user_id": "clear-user", "role": "Python", "location": "Toronto", "preferred_currency": None},
        config={"configurable": {"thread_id": "t-clear-2"}},
    )
    assert r2["preferred_currency"] == "CAD"


def test_graph_plan_approval_override_and_wfh_sync(monkeypatch):
    _fake_invoke(monkeypatch, work_mode="onsite")
    _fake_llm_for_tools(monkeypatch)
    monkeypatch.setattr(tools_mod, "_fetch", lambda params: (_many_raw_postings(16), None, []))
    g = graph_mod.build_graph()
    cfg = {"configurable": {"thread_id": "t-approve"}}
    r = g.invoke(
        {"user_id": "u", "role": "Python", "location": "Bengaluru", "require_plan_approval": True},
        config=cfg,
    )
    payload = r["__interrupt__"][0].value
    assert payload["type"] == "plan_approval"
    assert payload["plan"]["work_from_home"] is False

    resumed = g.invoke(
        Command(
            resume={
                "plan": {
                    "title_variants": ["Backend Engineer"],
                    "resolved_role": "Staff Backend Engineer",
                    "resolved_location": "Hyderabad, India",
                    "resolved_seniority": "Staff",
                    "resolved_work_mode": "remote",
                }
            }
        ),
        config=cfg,
    )
    assert resumed["search_plan"].title_variants == ["Backend Engineer"]
    assert resumed["search_plan"].work_from_home is True
    assert resumed["work_mode"] == "remote"
    assert resumed["role"] == "Staff Backend Engineer"
    assert resumed["location"] == "Hyderabad, India"
    assert resumed["seniority"] == "Staff"


def test_graph_broaden_and_duplicate_query_guard(monkeypatch):
    _fake_invoke(monkeypatch)
    # LLM repeats the exact same query on attempt 2; query_key guard blocks second HTTP call
    _fake_llm_for_tools(monkeypatch, queries=["python bengaluru", "python bengaluru"])
    calls = {"n": 0}

    def fetch(params):
        calls["n"] += 1
        return _many_raw_postings(3), None, ["thin"]

    monkeypatch.setattr(tools_mod, "_fetch", fetch)
    g = graph_mod.build_graph()
    result = g.invoke(
        {"user_id": "u", "role": "Python", "location": "Bengaluru"},
        config={"configurable": {"thread_id": "t-broaden"}},
    )
    assert result["retry_count"] == 2
    assert calls["n"] == 1
    assert any("Search retries exhausted (2/2) with only 3 postings" in n for n in result["run_notes"])
    assert "thin" in result["api_warnings"]


def test_graph_zero_postings_still_briefs_and_keeps_fx_warning(monkeypatch):
    _fake_invoke(monkeypatch)
    _fake_llm_for_tools(monkeypatch, queries=["q1", "q2", "q3"])
    monkeypatch.setattr(tools_mod, "_fetch", lambda params: ([], None, ["none"]))
    monkeypatch.setattr(graph_mod, "get_fx_rates", lambda: ({"USD": 1.0}, ["FX unavailable"]))
    g = graph_mod.build_graph()
    result = g.invoke(
        {"user_id": "u", "role": "Python", "location": "Remote"},
        config={"configurable": {"thread_id": "t-zero"}},
    )
    assert result["retry_count"] == 2
    assert result["computed_stats"].relevant_count == 0
    assert "FX unavailable" in result["api_warnings"]


def test_execute_tool_calls_json_fallback_and_parallel(monkeypatch):
    class BadToolLLM:
        def bind_tools(self, tools):
            raise RuntimeError("tools unsupported")

    monkeypatch.setattr(graph_mod, "get_llm", lambda model=None: BadToolLLM())
    monkeypatch.setattr(
        graph_mod,
        "invoke_structured",
        lambda schema, messages, retries=2: graph_mod._PlannedCalls(
            calls=[
                graph_mod._JSearchCall(query="alpha", country="de"),
                graph_mod._JSearchCall(query="beta", country="de"),
            ]
        ),
    )
    monkeypatch.setattr(tools_mod, "_fetch", lambda params: (_many_raw_postings(2), None, []))
    postings, warnings, notes, queries = graph_mod._execute_tool_calls(
        {"role": "Python", "location": "Berlin", "search_plan": SearchPlan(title_variants=["x"])}
    )
    assert queries == ["alpha", "beta"]
    assert any("Tool-calling unsupported" in n for n in notes)
    assert "Query 'alpha': fetched 2 postings (cached=False)" in notes
    assert "Query 'beta': fetched 2 postings (cached=False)" in notes
    assert len(postings) == 4 and warnings == []

    # Executed queries filter out repeats while still running the new one
    postings2, _, _, queries2 = graph_mod._execute_tool_calls(
        {
            "role": "Python",
            "location": "Berlin",
            "search_plan": SearchPlan(title_variants=["x"]),
            "executed_queries": ["ALPHA"],
        }
    )
    assert queries2 == ["beta"]
    assert len(postings2) == 2


def test_mermaid_structure():
    mermaid = graph_mod.build_graph().get_graph().draw_mermaid()
    assert "fetch_postings" in mermaid
    assert "broaden_search" in mermaid
    assert "analyze_batch" in mermaid


# --------------------------------------------------------------------------- #
# api/app.py
# --------------------------------------------------------------------------- #
def _client(monkeypatch, *, ambiguous=False, postings=None):
    from api import app as api_mod

    _fake_invoke(monkeypatch, ambiguous=ambiguous)
    _fake_llm_for_tools(monkeypatch)
    monkeypatch.setattr(
        tools_mod,
        "_fetch",
        lambda params: (_many_raw_postings(16) if postings is None else postings, None, []),
    )
    api_mod._graph = graph_mod.build_graph()
    return TestClient(api_mod.app)


def test_api_run_request_validation_and_get(monkeypatch):
    client = _client(monkeypatch)
    bad = client.post("/runs", json={"role": "Python", "location": "Remote", "work_mode": "invalid"})
    assert bad.status_code == 422

    resp = client.post(
        "/runs",
        json={"role": "Python", "location": "Remote", "seniority": None, "work_mode": None},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "completed"
    assert body["brief_markdown"].startswith("# Talent Market Brief")
    assert body["brief_json"]["recommendations"]["suggested_job_title"] == "Senior Python Engineer"

    got = client.get(f"/runs/{body['thread_id']}")
    assert got.status_code == 200
    assert got.json()["status"] == "completed"
    assert got.json()["interrupt"] is None
    assert got.json()["brief_markdown"] == body["brief_markdown"]
    assert client.get("/runs/missing").status_code == 404


def test_api_interrupt_none_resume_and_streams(monkeypatch):
    client = _client(monkeypatch, ambiguous=True)
    resp = client.post("/runs", json={"role": "Engineer", "location": ""})
    body = resp.json()
    assert body["status"] == "interrupted"
    assert body["interrupt"]["type"] == "clarification"
    tid = body["thread_id"]

    paused = client.get(f"/runs/{tid}").json()
    assert paused["status"] == "interrupted"
    assert paused["interrupt"]["type"] == "clarification"

    resumed = client.post(f"/runs/{tid}/resume", json={"resume": None})
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "completed"

    # Empty dict {} must also resume rather than re-interrupting on LangGraph 1.x
    r_empty = client.post("/runs", json={"role": "Engineer", "location": ""}).json()
    resumed_empty = client.post(f"/runs/{r_empty['thread_id']}/resume", json={"resume": {}})
    assert resumed_empty.status_code == 200
    assert resumed_empty.json()["status"] == "completed"

    with client.stream("POST", "/runs/stream", json={"role": "Engineer", "location": ""}) as s:
        assert s.headers.get("cache-control") == "no-cache"
        assert s.headers.get("x-accel-buffering") == "no"
        events = [json.loads(line[6:]) for line in s.iter_lines() if line.startswith("data: ")]
    assert events[-1]["status"] == "interrupted"
    assert "brief_json" not in events[-1]

    tid2 = events[-1]["thread_id"]
    with client.stream(
        "POST",
        f"/runs/{tid2}/resume/stream",
        json={"resume": {"answers": [{"answer": "Berlin"}], "preferred_currency": "EUR"}},
    ) as s2:
        assert s2.headers.get("cache-control") == "no-cache"
        assert s2.headers.get("x-accel-buffering") == "no"
        events2 = [json.loads(line[6:]) for line in s2.iter_lines() if line.startswith("data: ")]
    assert events2[-1]["status"] == "completed"
    assert events2[-1]["brief_json"] is not None
    assert events2[-1]["brief_markdown"]

    assert client.post("/runs/missing/resume", json={"resume": {}}).status_code == 404
    assert client.post("/runs/missing/resume/stream", json={"resume": {}}).status_code == 404


def test_api_sse_emits_structured_error_on_stream_failure(monkeypatch):
    from api import app as api_mod

    class FailingGraph:
        def stream(self, inputs, config=None):
            yield {"intake": {}}
            raise RuntimeError("rate limit exhausted")

        def get_state(self, config):
            return None

    api_mod._graph = FailingGraph()
    client = TestClient(api_mod.app)
    with client.stream("POST", "/runs/stream", json={"role": "Engineer", "location": "Austin"}) as s:
        assert s.status_code == 200
        events = [json.loads(line[6:]) for line in s.iter_lines() if line.startswith("data: ")]
    assert events[0] == {"event": "node", "node": "intake"}
    assert events[-1]["status"] == "error"
    assert "rate limit exhausted" in events[-1]["error"]


def test_execute_tool_calls_uses_structured_planner_for_chat_openai(monkeypatch):
    class FakeChatOpenAI(graph_mod.ChatOpenAI):
        def bind_tools(self, tools):
            raise AssertionError("bind_tools should be bypassed for ChatOpenAI endpoints")

    monkeypatch.setattr(graph_mod, "get_llm", lambda model=None: FakeChatOpenAI(model="m", api_key="k"))
    monkeypatch.setattr(
        graph_mod,
        "invoke_structured",
        lambda schema, messages, retries=3: graph_mod._PlannedCalls(
            calls=[graph_mod._JSearchCall(query="backend engineer austin", country="us")]
        ),
    )
    monkeypatch.setattr(tools_mod, "_fetch", lambda params: (_many_raw_postings(2), None, []))
    postings, warnings, notes, queries = graph_mod._execute_tool_calls(
        {"role": "Backend Engineer", "location": "Austin, TX", "search_plan": SearchPlan(title_variants=["Backend Engineer"])}
    )
    assert queries == ["backend engineer austin"]
    assert len(postings) == 2 and warnings == []
    assert any("backend engineer austin" in n for n in notes)


def test_cli_run_exports_json_and_markdown(monkeypatch, tmp_path):
    import importlib.util
    from pathlib import Path

    _fake_invoke(monkeypatch, ambiguous=True, work_mode="hybrid")
    _fake_llm_for_tools(monkeypatch)
    monkeypatch.setattr(tools_mod, "_fetch", lambda params: (_many_raw_postings(16), None, []))

    cli_path = Path(__file__).resolve().parents[1] / "scripts" / "run_cli.py"
    spec = importlib.util.spec_from_file_location("run_cli", cli_path)
    cli_mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(cli_mod)

    answers = iter(["Python", "India", "Senior", "hybrid", "INR", "y", "Bengaluru", "y"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))
    monkeypatch.chdir(tmp_path)

    cli_mod.run()

    out_files = list((tmp_path / "outputs").glob("brief_*"))
    json_file = next(p for p in out_files if p.suffix == ".json")
    md_file = next(p for p in out_files if p.suffix == ".md")
    exported = json.loads(json_file.read_text())
    assert exported["brief"]["recommendations"]["suggested_job_title"] == "Senior Python Engineer"
    assert exported["stats"]["relevant_count"] == 16
    assert md_file.read_text().startswith("# Talent Market Brief")


# --------------------------------------------------------------------------- #
# demo_cache (zero-credit cached demos)
# --------------------------------------------------------------------------- #
def _forbid_fetch(monkeypatch):
    def boom(params):
        raise AssertionError("JSearch _fetch must not be called for a demo cache run")

    monkeypatch.setattr(tools_mod, "_fetch", boom)


def test_demo_cache_senior_backend_nyc_end_to_end(monkeypatch):
    _fake_invoke(monkeypatch, ambiguous=False)
    _forbid_fetch(monkeypatch)
    g = graph_mod.build_graph()
    result = g.invoke(
        {
            "user_id": "demo",
            "role": "Senior Backend Engineer",
            "location": "New York, NY",
            "work_mode": "any",
            "preferred_currency": "USD",
            "demo_cache_key": "senior_backend_nyc",
        },
        config={"configurable": {"thread_id": "t-demo-nyc"}},
    )
    assert len(result["postings"]) == 44
    assert len(result["batch_results"]) == 44
    assert result["computed_stats"].total_fetched == 44
    assert result["computed_stats"].disclosed_count > 0
    assert result["market_brief"] is not None
    assert "Demo cache 'senior_backend_nyc': loaded 44 cached postings (0 JSearch credits spent)" in result["run_notes"]
    assert not any("Query '" in n for n in result["run_notes"])


def test_demo_cache_engineer_texas_via_hitl_clarify_and_api(monkeypatch):
    from api import app as api_mod

    _fake_invoke(monkeypatch, ambiguous=True, questions=["Which city?"])
    _forbid_fetch(monkeypatch)

    g = graph_mod.build_graph()
    cfg = {"configurable": {"thread_id": "t-demo-tx"}}
    paused = g.invoke(
        {"user_id": "demo", "role": "Senior Backend Engineer", "location": "", "demo_cache_key": "engineer_texas"},
        config=cfg,
    )
    assert paused["__interrupt__"][0].value["type"] == "clarification"
    assert not paused.get("postings")
    resumed = g.invoke(Command(resume={"answers": ["Austin, TX"], "location": "Austin, TX"}), config=cfg)
    assert len(resumed["postings"]) == 39
    assert len(resumed["batch_results"]) == 39
    assert "Demo cache 'engineer_texas': loaded 39 cached postings (0 JSearch credits spent)" in resumed["run_notes"]

    # FastAPI path loads the cache without spending credits too
    _fake_invoke(monkeypatch, ambiguous=False)
    api_mod._graph = graph_mod.build_graph()
    client = TestClient(api_mod.app)
    body = client.post(
        "/runs",
        json={"role": "Senior Backend Engineer", "location": "Austin, TX", "demo_cache_key": "engineer_texas"},
    ).json()
    assert body["status"] == "completed"
    assert body["brief_json"] is not None
    assert body["brief_markdown"].startswith("# Talent Market Brief")
    got = client.get(f"/runs/{body['thread_id']}").json()
    assert len(got["postings"]) == 39
    assert any("engineer_texas" in n for n in got["run_notes"])


def test_demo_cache_path_traversal_and_missing_fall_back(monkeypatch):
    _fake_invoke(monkeypatch, ambiguous=False)
    _fake_llm_for_tools(monkeypatch)
    calls = {"n": 0}

    def fake_fetch(params):
        calls["n"] += 1
        return _many_raw_postings(16), None, []

    monkeypatch.setattr(tools_mod, "_fetch", fake_fetch)
    g = graph_mod.build_graph()

    for bad_key in ("../secrets", "../../etc/passwd", "senior_backend_nyc/../../x", "does_not_exist"):
        calls["n"] = 0
        result = g.invoke(
            {"user_id": "u", "role": "Python", "location": "Remote", "demo_cache_key": bad_key},
            config={"configurable": {"thread_id": f"t-trav-{bad_key or 'empty'}"}},
        )
        assert calls["n"] == 1, f"expected JSearch fallback for {bad_key!r}"
        assert len(result["postings"]) == 16
        assert not any("Demo cache" in n for n in result["run_notes"])

    # No key at all behaves exactly like the original flow
    calls["n"] = 0
    g.invoke(
        {"user_id": "u", "role": "Python", "location": "Remote"},
        config={"configurable": {"thread_id": "t-no-key"}},
    )
    assert calls["n"] == 1


def test_null_country_currency_inference_and_short_assumption_ids(monkeypatch):
    long_id = "bXZVWUNIcDN2VHFnV3g1N0FBQUFBQT09OkVzd0JDb3dCUVVSRVlsZGxXWG90"
    postings = [
        _posting(
            id=long_id,
            title="Remote Backend Engineer",
            location="Anywhere",
            country=None,
            currency=None,
            salary_min=125_000,
            salary_max=155_000,
            salary_period="annual",
        ),
        _posting(
            id="foreign-ca-1",
            title="Canadian Backend Engineer",
            location="Toronto, ON",
            country="CA",
            currency=None,
            salary_min=130_000,
            salary_max=130_000,
            salary_period="annual",
        ),
    ]
    analyses = [PostingAnalysis(id=p.id, relevant=True) for p in postings]

    _fake_invoke(monkeypatch)
    monkeypatch.setattr(graph_mod, "get_fx_rates", lambda: (FX_RATES, []))
    out = graph_mod.aggregate_and_brief(
        {
            "role": "Backend Engineer",
            "location": "Austin, TX",
            "search_plan": SearchPlan(country_code="us", local_currency="USD"),
            "postings": postings,
            "batch_results": analyses,
            "run_notes": [],
            "api_warnings": [],
        }
    )
    stats = out["computed_stats"]
    assert stats.disclosed_count == 1
    assert stats.median == 140_000.0
    assert stats.currency_inferred is True
    assert f"Inferred salary currency USD for posting {long_id[:8]}…{long_id[-4:]}" in stats.assumptions
    assert "No FX rate for unknown; posting foreign-ca-1 skipped" in stats.assumptions
    assert all(long_id not in a for a in stats.assumptions)

