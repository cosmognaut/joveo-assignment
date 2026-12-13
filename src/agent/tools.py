import os
import re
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

_SALARY_RANGE_RE = re.compile(
    r"(?<![A-Za-z0-9.])"
    r"(?P<curr1>CA\$|A\$|US\$|USD\$?|CAD|AUD|INR|[£€₹$])\s*"
    r"(?P<n1>\d+(?:,\d+)*(?:\.\d+)?)\s*(?P<k1>[kK])?"
    r"(?P<u1>\s*(?:/|per\s+|a\s+)?(?:hours?|hrs?|days?|weeks?|wks?|months?|mos?|years?|yrs?|annually|annual|p\.a\.))?"
    r"\s*(?:[-–—]|\bto\b|\band\b)\s*"
    r"(?:CA\$|A\$|US\$|USD\$?|CAD|AUD|INR|[£€₹$])?\s*"
    r"(?P<n2>\d+(?:,\d+)*(?:\.\d+)?)\s*(?P<k2>[kK])?(?!\d)"
    r"(?P<u2>\s*(?:/|per\s+|a\s+)?(?:hours?|hrs?|hourly|days?|daily|weeks?|wks?|weekly|months?|mos?|monthly|years?|yrs?|yearly|annually|annual|p\.a\.?))?",
    re.IGNORECASE,
)

_NON_SALARY_RE = re.compile(
    r"(?:funding|raised|valuation|revenue|\barr\b|\bseries[\s-]+[a-z0-9]+\b|stipend|bonus|reimbursement|allowance|equity|\brsu\b|\bgrant\b|\b401k\b)",
    re.IGNORECASE,
)
_BASE_PAY_RE = re.compile(
    r"(?:base\s+salary|salary\s+range|pay\s+range|annual\s+salary|base\s+pay|compensation\s+range|per\s+year|annually|per\s+hour|/hr)",
    re.IGNORECASE,
)
_EXPLICIT_BASE_LABEL_RE = re.compile(
    r"(?:base\s+salary|salary\s+range|pay\s+range|annual\s+salary|base\s+pay|compensation\s+range)",
    re.IGNORECASE,
)


def _resolve_currency(token: str, country: str | None) -> str | None:
    norm = token.strip().upper()
    if norm == "£":
        return "GBP"
    if norm == "€":
        return "EUR"
    if norm in ("₹", "INR"):
        return "INR"
    if norm in ("USD", "USD$", "US$"):
        return "USD"
    if norm in ("CAD", "CA$"):
        return "CAD"
    if norm in ("AUD", "A$"):
        return "AUD"
    if norm == "$":
        return "USD" if (country or "").strip().upper() == "US" else None
    return None


def _resolve_period(unit_text: str, low: float) -> str:
    text = unit_text.strip().lower()
    if re.search(r"(?:per\s+hours?|/hrs?|/hours?|\bhourly\b)", text):
        return "hourly"
    if re.search(r"(?:per\s+days?|/days?|\bdaily\b)", text):
        return "daily"
    if re.search(r"(?:per\s+weeks?|/wks?|/weeks?|\bweekly\b)", text):
        return "weekly"
    if re.search(r"(?:per\s+months?|/mos?|/months?|\bmonthly\b)", text):
        return "monthly"
    if re.search(r"(?:per\s+years?|/yrs?|/years?|\bannually\b|\bannual\b|\ba\s+year\b|\bp\.a\.?)", text):
        return "annual"
    return "annual" if low >= 20_000 else "unknown"


def _extract_salary_from_text(
    description: str,
    country: str | None,
) -> tuple[float | None, float | None, str, str | None, str | None]:
    """
    Conservatively extract an explicit monetary pay range from job description text
    when structured JSearch salary fields are null.
    Returns (salary_min, salary_max, salary_period, currency, salary_string).
    """
    if not description:
        return None, None, "unknown", None, None

    for match in _SALARY_RANGE_RE.finditer(description):
        try:
            low = float(match.group("n1").replace(",", "")) * (1000.0 if match.group("k1") else 1.0)
            high = float(match.group("n2").replace(",", "")) * (1000.0 if match.group("k2") else 1.0)
        except ValueError:
            continue

        if low <= 0 or high < low or high > low * 3.0:
            continue

        unit_text = " ".join(
            part for part in (match.group("u1") or "", match.group("u2") or "") if part.strip()
        )
        period = _resolve_period(unit_text, low)
        if period == "unknown":
            continue

        start, end = match.span()
        window = description[max(0, start - 80) : min(len(description), end + 80)]
        if _NON_SALARY_RE.search(window):
            if not _BASE_PAY_RE.search(window):
                continue
            near = description[max(0, start - 25) : min(len(description), end + 25)]
            if _NON_SALARY_RE.search(near) and not _EXPLICIT_BASE_LABEL_RE.search(window):
                continue

        currency = _resolve_currency(match.group("curr1"), country)
        return low, high, period, currency, match.group(0).strip()

    return None, None, "unknown", None, None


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
    Currency is left unset for structured JSearch v2 fields (Decision #12); falls back
    conservatively to description text extraction only when both structured salary bounds are null.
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
    country = job.get("job_country")
    description = job.get("job_description") or ""
    salary_min = _coerce_salary(job.get("job_min_salary"))
    salary_max = _coerce_salary(job.get("job_max_salary"))
    salary_period = _PERIOD_MAP.get(str(job.get("job_salary_period") or "").upper(), "unknown")
    salary_string = job.get("job_salary_string") or None
    currency: str | None = None
    salary_extracted = False

    if salary_min is None and salary_max is None:
        ext_min, ext_max, ext_period, ext_curr, ext_str = _extract_salary_from_text(description, country)
        if ext_min is not None or ext_max is not None:
            salary_min = ext_min
            salary_max = ext_max
            salary_period = ext_period
            currency = ext_curr
            salary_string = ext_str
            salary_extracted = True

    return JobPosting(
        id=str(job.get("job_id") or job.get("job_apply_link") or ""),
        title=job.get("job_title") or "",
        company=job.get("employer_name") or "",
        location=_build_location(job),
        created_at=job.get("job_posted_at_datetime_utc"),
        is_remote=is_remote if isinstance(is_remote, bool) else None,
        employment_types=[str(t) for t in (job.get("job_employment_types") or []) if t],
        salary_min=salary_min,
        salary_max=salary_max,
        salary_period=salary_period,
        salary_string=salary_string,
        currency=currency,
        country=country,
        currency_inferred=False,
        salary_extracted_from_text=salary_extracted,
        publisher=job.get("job_publisher"),
        highlights=highlights,
        benefits=[str(b) for b in (job.get("job_benefits") or []) if b],
        description=description,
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
            postings = []
            for item in cached.get("postings", []):
                if (
                    isinstance(item, dict)
                    and item.get("salary_min") is None
                    and item.get("salary_max") is None
                    and not item.get("salary_extracted_from_text")
                ):
                    ext_min, ext_max, ext_period, ext_curr, ext_str = _extract_salary_from_text(
                        str(item.get("description") or ""),
                        item.get("country"),
                    )
                    if ext_min is not None or ext_max is not None:
                        item = {
                            **item,
                            "salary_min": ext_min,
                            "salary_max": ext_max,
                            "salary_period": ext_period,
                            "currency": ext_curr,
                            "salary_string": ext_str,
                            "salary_extracted_from_text": True,
                        }
                postings.append(item)
            return {
                "postings": postings,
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
