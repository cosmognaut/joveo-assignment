import os
import json
import time
import httpx
import hashlib
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.tools import tool

from .schemas import JobPosting

load_dotenv()

CACHE_DIR = Path(".cache/jsearch")

_OPENWEB_BASE = "https://api.openwebninja.com/jsearch/search-v2"
_RAPID_BASE = "https://jsearch.p.rapidapi.com/search-v2"
_FX_URL = "https://open.er-api.com/v6/latest/USD"

_PERIOD_MAP = {
    "YEAR": "annual",
    "YEARLY": "annual",
    "MONTH": "monthly",
    "MONTHLY": "monthly",
    "WEEK": "weekly",
    "WEEKLY": "weekly",
    "DAY": "daily",
    "DAILY": "daily",
    "HOUR": "hourly",
    "HOURLY": "hourly",
}

_JSEARCH_FIELDS = ",".join(
    [
        "job_id",
        "job_title",
        "employer_name",
        "job_publisher",
        "job_apply_link",
        "job_posted_at_datetime_utc",
        "job_location",
        "job_city",
        "job_state",
        "job_country",
        "job_is_remote",
        "job_employment_types",
        "job_min_salary",
        "job_max_salary",
        "job_salary_period",
        "job_salary_string",
        "job_highlights",
        "job_description",
        "job_benefits",
    ]
)


def _cache_path(params: dict[str, Any]) -> Path:
    key = json.dumps(params, sort_keys=True, default=str)
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return CACHE_DIR / f"{digest}.json"

def _max_pages() -> int:
    try:
        return max(1, int(os.getenv("JSEARCH_MAX_PAGES") or "3"))
    except (TypeError, ValueError):
        return 3

def _build_location(job: dict[str, Any]) -> str:
    parts = [job.get(k) for k in ("job_city", "job_state", "job_country")]
    joined = ", ".join(p for p in parts if p)
    return joined or (job.get("job_location") or "")

def _coerce_salary(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None

def _map_posting(job: dict[str, Any]) -> JobPosting:
    """
    Normalize a raw JSearch v2 job dict into a typed JobPosting.
    Currency is left unset here (v2 omits job_salary_currency; see Decision #12).
    """
    raw_highlights = job.get("job_highlights")
    highlights: dict[str, list[str]] = {}
    if isinstance(raw_highlights, dict):
        highlights = {
            str(k): [str(v) for v in vals]
            for k, vals in raw_highlights.items()
            if isinstance(vals, list)
        }
    is_remote = job.get("job_is_remote")
    return JobPosting(
        id=str(job.get("job_id") or job.get("job_apply_link") or ""),
        title=job.get("job_title") or "",
        company=job.get("employer_name") or "",
        location=_build_location(job),
        created_at=job.get("job_posted_at_datetime_utc"),
        is_remote=is_remote if isinstance(is_remote, bool) else None,
        employment_types=[str(t) for t in (job.get("job_employment_types") or []) if t],
        salary_min=_coerce_salary(job.get("job_min_salary")),
        salary_max=_coerce_salary(job.get("job_max_salary")),
        salary_period=_PERIOD_MAP.get(str(job.get("job_salary_period") or "").upper(), "unknown"),
        salary_string=job.get("job_salary_string") or None,
        currency=None,
        country=job.get("job_country"),
        currency_inferred=False,
        publisher=job.get("job_publisher"),
        highlights=highlights,
        benefits=[str(b) for b in (job.get("job_benefits") or []) if b],
        description=job.get("job_description") or "",
        url=job.get("job_apply_link"),
    )

def _fetch(params: dict[str, Any]) -> tuple[list[dict], str | None, list[str]]:
    provider = params["provider"]
    api_key = os.getenv("JSEARCH_API_KEY", "")
    if not api_key:
        return [], None, ["JSEARCH_API_KEY is not configured"]
    if provider == "rapidapi":
        url = _RAPID_BASE
        headers = {"x-rapidapi-key": api_key, "x-rapidapi-host": "jsearch.p.rapidapi.com"}
    else:
        url = _OPENWEB_BASE
        headers = {"x-api-key": api_key}
    query: dict[str, str] = {
        "query": params["query"],
        "country": params["country"],
        "date_posted": params["date_posted"],
        "num_pages": str(params["num_pages"]),
        "fields": _JSEARCH_FIELDS,
    }
    if params.get("cursor"):
        query["cursor"] = str(params["cursor"])
    if params.get("work_from_home") is True:
        query["work_from_home"] = "true"

    last_error = "unknown error"
    with httpx.Client(timeout=30.0) as client:
        for attempt in range(3):
            try:
                resp = client.get(url, headers=headers, params=query)
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_error = f"HTTP {resp.status_code}"
                    if attempt < 2:
                        time.sleep(2**attempt)
                    continue
                resp.raise_for_status()
                raw_data = resp.json().get("data")
                if isinstance(raw_data, dict):
                    jobs = raw_data.get("jobs") or []
                    next_cursor = raw_data.get("cursor")
                else:
                    jobs = raw_data or []
                    next_cursor = None
                return [_map_posting(j).model_dump() for j in jobs], next_cursor, []
            except (httpx.TimeoutException, httpx.RequestError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                if attempt < 2:
                    time.sleep(2**attempt)
            except httpx.HTTPStatusError as exc:
                last_error = f"HTTP {exc.response.status_code}"
                break
            except (ValueError, json.JSONDecodeError) as exc:
                last_error = f"invalid JSON: {exc}"
                break
    return [], None, [f"JSearch request failed after retries: {last_error}"]

def get_fx_rates(ttl_seconds: int = 86400) -> tuple[dict[str, float], list[str]]:
    """
    Fetch USD-based exchange rates (1 USD = X currency) with a 24h disk cache (Decision #9).
    Falls back to USD-only if unreachable so no stale non-USD constants are ever used.
    """
    fx_path = CACHE_DIR.parent / "fx_rates.json"
    if fx_path.exists():
        try:
            age = time.time() - fx_path.stat().st_mtime
            if age < ttl_seconds:
                cached = json.loads(fx_path.read_text())
                if isinstance(cached, dict) and cached:
                    return {str(k).upper(): float(v) for k, v in cached.items()}, []
        except (OSError, ValueError):
            pass

    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(_FX_URL)
            resp.raise_for_status()
            payload = resp.json()
        if payload.get("result") != "success" or not isinstance(payload.get("rates"), dict):
            raise ValueError("unexpected FX payload")
        rates = {str(k).upper(): float(v) for k, v in payload["rates"].items()}
        rates.setdefault("USD", 1.0)
        try:
            fx_path.parent.mkdir(parents=True, exist_ok=True)
            fx_path.write_text(json.dumps(rates))
        except OSError:
            pass
        return rates, []
    except Exception as exc:  # noqa: BLE001
        return {"USD": 1.0}, [f"FX rate fetch failed ({exc}); non-USD salaries skipped"]

@tool
def search_jsearch_jobs(
    query: str,
    country: str = "us",
    date_posted: str = "month",
    cursor: str | None = None,
    num_pages: int | None = 3,
    work_from_home: bool | None = None,
) -> dict:
    """
    Search JSearch v2 for job postings and return structured postings.
    """
    provider = (os.getenv("JSEARCH_PROVIDER") or "openwebninja").strip().lower()
    num_pages = max(1, min(int(num_pages or 3), _max_pages()))
    params = {
        "provider": provider,
        "query": query.strip(),
        "country": (country or "us").strip().lower(),
        "date_posted": (date_posted or "month").strip().lower(),
        "cursor": cursor,
        "num_pages": num_pages,
        "work_from_home": work_from_home,
    }
    use_cache = (os.getenv("JSEARCH_CACHE") or "true").strip().lower() == "true"
    path = _cache_path(params)
    if use_cache and path.exists():
        try:
            cached = json.loads(path.read_text())
            return {
                "postings": cached.get("postings", []),
                "next_cursor": cached.get("next_cursor"),
                "warnings": [],
                "cached": True,
            }
        except (ValueError, OSError):
            pass

    postings, next_cursor, warnings = _fetch(params)
    if use_cache and postings:
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"postings": postings, "next_cursor": next_cursor}))
        except OSError:
            pass
    return {"postings": postings, "next_cursor": next_cursor, "warnings": warnings, "cached": False}
