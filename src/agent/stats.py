import re
from statistics import median
from .schemas import ComputedStats, JobPosting, NamedCount, PostingAnalysis, RecencyCounts
from datetime import datetime, timezone

_PERIOD_TO_ANNUAL = {"annual": 1, "monthly": 12, "weekly": 52, "daily": 260,"hourly": 2080} # standard full time employee hours = 40 x 52 weeks, used by sites like Glassdoor. We do flag that as an assumption though. This normalisation is done for a fair computation later.

def _normalize(text: str) -> str:
    """Normalise text to build deduplication keys."""
    return re.sub(r"\s+", " ", (text or "").strip().lower())

def dedupe_postings(existing: list[JobPosting], incoming: list[JobPosting]) -> list[JobPosting]:
    """
    Return a list of deduplicated job postings, with noramlised text.
    """
    seen_ids: set[str] = set()
    seen_tuples: set[tuple[str, str, str]] = set()
    result: list[JobPosting] = []
    for posting in list(existing or []) + list(incoming or []):
        pid = str(posting.id)
        key = (
            _normalize(posting.title),
            _normalize(posting.company),
            _normalize(posting.location),
        )
        if pid and pid in seen_ids:
            continue
        if key in seen_tuples:
            continue
        if pid:
            seen_ids.add(pid)
        seen_tuples.add(key)
        result.append(posting)
    return result

def _prefer_display(current: str | None, candidate: str) -> str:
    """
    Pick the cleaner display label when merging skill variants across postings (e.g. 'SQL' over 'sql', 'Power BI' over 'PowerBI').
    """
    if current is None:
        return candidate
    if current == current.lower() and candidate != candidate.lower():
        return candidate
    if len(candidate.split()) > len(current.split()) and candidate != candidate.lower():
        return candidate
    return current

def _skill_key(skill: str) -> str:
    """
    Fold whitespace, punctuation, and case so formatting variants (e.g. 'Power BI' and 'PowerBI') share one key.
    """
    return re.sub(r"[\s.\-_/]+", "", (skill or "").strip().lower())

def canonicalize_skills(skills: list[str]) -> list[str]:
    """
    Clean and deduplicate skills within a single posting by folded key (see Decision #8; no hardcoded alias table).
    """
    by_key: dict[str, str] = {}
    for skill in skills:
        cleaned = (skill or "").strip()
        key = _skill_key(cleaned)
        if key:
            by_key[key] = _prefer_display(by_key.get(key), cleaned)
    return list(by_key.values())

def _parse_date(value: str | None) -> datetime | None:
    """
    Parse an ISO-8601 timestamp string into a UTC-aware datetime, returning None if missing or invalid.
    """
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _percentile(sorted_vals: list[float], q: float) -> float:
    """
    Compute the q-th percentile (0.0-1.0) using linear interpolation on a non-empty sorted list.
    """
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def _short_id(posting_id: str, limit: int = 24) -> str:
    pid = str(posting_id)
    return pid if len(pid) <= limit else f"{pid[:8]}…{pid[-4:]}"


def _annual_usd(
    posting: JobPosting,
    fx_rates: dict[str, float],
    assumptions: list[str],
) -> float | None:
    """
    Annualize a posting's salary midpoint and convert to USD using fx_rates (1 USD = X currency).
    """
    period = posting.salary_period
    if period not in _PERIOD_TO_ANNUAL:
        return None
    values = [v for v in (posting.salary_min, posting.salary_max) if v is not None]
    if not values:
        return None
    annual = (sum(values) / len(values)) * _PERIOD_TO_ANNUAL[period]
    currency = (posting.currency or "").upper()
    rate = fx_rates.get(currency)
    short_id = _short_id(posting.id)
    if not currency or not rate or rate <= 0:
        assumptions.append(f"No FX rate for {currency or 'unknown'}; posting {short_id} skipped")
        return None
    if posting.currency_inferred:
        assumptions.append(f"Inferred salary currency {currency} for posting {short_id}")
    if period in ("weekly", "daily", "hourly"):
        assumptions.append("Hourly/daily/weekly salaries annualized assuming 40h/week FTE")
    return annual / rate


def compute_market_stats(
    postings: list[JobPosting],
    batch_results: list[PostingAnalysis],
    fx_rates: dict[str, float],
    target_currency: str = "USD",
    now: datetime | None = None,
) -> ComputedStats:
    """
    Compute all deterministic market statistics from deduped postings, relevance verdicts, and live FX rates.
    """
    now = now or datetime.now(timezone.utc)
    rates = {k.upper(): float(v) for k, v in fx_rates.items()}
    raw_target = (target_currency or "USD").upper()
    assumptions: list[str] = []

    if raw_target in rates and rates[raw_target] > 0:
        target = raw_target
        target_rate = rates[raw_target]
    elif raw_target == "USD":
        target = "USD"
        target_rate = 1.0
    else:
        target = "USD"
        target_rate = rates.get("USD", 1.0)
        assumptions.append(f"Unsupported target currency '{raw_target}'; fell back to USD")

    # collect verified relevant posting IDs and per-posting canonical skills
    relevant_ids: set[str] = set()
    skills_by_pid: dict[str, dict[str, str]] = {}
    for item in batch_results:
        if not item.relevant:
            continue
        pid = str(item.id)
        relevant_ids.add(pid)
        bucket = skills_by_pid.setdefault(pid, {})
        for skill in canonicalize_skills(item.skills):
            key = _skill_key(skill)
            bucket[key] = _prefer_display(bucket.get(key), skill)

    by_id = {str(p.id): p for p in postings}
    relevant = [p for pid, p in by_id.items() if pid in relevant_ids]

    recency = RecencyCounts()
    employers: dict[str, int] = {}
    publishers: dict[str, int] = {}
    benefits_counts: dict[str, int] = {}
    salary_values: list[float] = []
    disclosed = 0
    inferred_any = False

    for posting in relevant:
        created = _parse_date(posting.created_at)
        if created is None:
            recency.unknown += 1
        else:
            days = max(0, (now - created).days)
            if days <= 7:
                recency.days_0_7 += 1
            elif days <= 14:
                recency.days_8_14 += 1
            elif days <= 30:
                recency.days_15_30 += 1
            else:
                recency.older_than_30d += 1

        employer = posting.company or "Unknown"
        employers[employer] = employers.get(employer, 0) + 1
        publisher = posting.publisher or "Unknown"
        publishers[publisher] = publishers.get(publisher, 0) + 1
        for benefit in {b.strip().lower() for b in posting.benefits if b and b.strip()}:
            benefits_counts[benefit] = benefits_counts.get(benefit, 0) + 1

        usd = _annual_usd(posting, rates, assumptions)
        if usd is None:
            continue
        if (posting.currency or "").upper() != target:
            assumptions.append(f"Converted non-{target} salaries to {target} using live FX rates")
        disclosed += 1
        if posting.currency_inferred:
            inferred_any = True
        # check outlier sanity bounds from JSearch postings in USD before converting to target_currency.
        if usd < 1000 or usd > 2_000_000:
            continue
        if posting.salary_extracted_from_text:
            assumptions.append(
                "Extracted disclosed salary ranges from job descriptions where JSearch structured salary fields were null"
            )
        salary_values.append(usd * target_rate)

    outliers_dropped = disclosed - len(salary_values)
    if len(salary_values) >= 4:
        ordered = sorted(salary_values)
        q1 = _percentile(ordered, 0.25)
        q3 = _percentile(ordered, 0.75)
        iqr = q3 - q1
        if iqr > 0:
            lower = q1 - 1.5 * iqr
            upper = q3 + 1.5 * iqr
            kept = [v for v in ordered if lower <= v <= upper]
            outliers_dropped += len(ordered) - len(kept)
            salary_values = kept

    if salary_values:
        ordered = sorted(salary_values)
        med = round(median(ordered), 2)
        p25 = round(_percentile(ordered, 0.25), 2)
        p75 = round(_percentile(ordered, 0.75), 2)
    else:
        med = p25 = p75 = None
        assumptions.append("No disclosed salaries; compensation stats unavailable")

    total = len(relevant)
    volume_conf = "High" if total >= 30 else "Medium" if total >= 10 else "Low"
    usable = len(salary_values)
    pay_conf = "High" if usable >= 15 else "Medium" if usable >= 5 else "Low"

    # count each skill once per relevant posting, picking the cleanest display casing across postings.
    skill_counts: dict[str, int] = {}
    display_names: dict[str, str] = {}
    for pid in by_id:
        if pid not in relevant_ids:
            continue
        for key, display in skills_by_pid.get(pid, {}).items():
            skill_counts[key] = skill_counts.get(key, 0) + 1
            display_names[key] = _prefer_display(display_names.get(key), display)

    top_employers = [
        NamedCount(name=k, count=v)
        for k, v in sorted(employers.items(), key=lambda x: (-x[1], x[0]))[:5]
    ]
    top_publishers = [
        NamedCount(name=k, count=v)
        for k, v in sorted(publishers.items(), key=lambda x: (-x[1], x[0]))[:5]
    ]
    top_skills = [
        NamedCount(name=display_names.get(k, k), count=v)
        for k, v in sorted(skill_counts.items(), key=lambda x: (-x[1], display_names.get(x[0], x[0])))[:10]
    ]
    top_benefits = [
        NamedCount(name=k.replace("_", " ").title(), count=v)
        for k, v in sorted(benefits_counts.items(), key=lambda x: (-x[1], x[0]))[:10]
    ]

    return ComputedStats(
        total_fetched=len(postings),
        relevant_count=total,
        recency=recency,
        top_employers=top_employers,
        publishers=top_publishers,
        disclosed_count=disclosed,
        disclosure_rate=round(disclosed / total, 3) if total else 0.0,
        median=med,
        p25=p25,
        p75=p75,
        currency_inferred=inferred_any,
        outliers_dropped=outliers_dropped,
        top_skills=top_skills,
        top_benefits=top_benefits,
        volume_confidence=volume_conf,
        pay_confidence=pay_conf,
        target_currency=target,
        assumptions=sorted(set(assumptions)),
    )

