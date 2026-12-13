from .schemas import Clarification, ComputedStats, JobPosting, SearchPlan, WorkMode

INTAKE_SYSTEM = """You triage a talent-market research request.
Mark is_ambiguous=True when:
- The role is generic/underspecified (e.g. "Engineer", "Analyst", "Manager" without a discipline or specialization), OR
- The location is a broad state/country/region where city vs. statewide scope is unclear (e.g. "Texas", "India"), OR
- The role, location, seniority, or work_mode is missing or "unspecified" (note: work_mode="any" is an explicit choice and NOT ambiguous).
Concrete requests with specific role, city/metro, seniority, and work_mode (including "any") are NOT ambiguous.
Return clarifying questions (max 3) and any assumptions you would make.
Keep it sharp."""

PLAN_SYSTEM = """You design a JSearch query plan.
Return 2-4 title variants, a 2-letter ISO country_code, the local_currency (ISO-4217 code for that country, e.g. INR for in, USD for us),
a location_query, a date_posted window, a target_count, and a one-line rationale.
Do NOT guess work_from_home; it is derived deterministically from work_mode in code.
Also fill resolved_role, resolved_location, resolved_seniority, and resolved_work_mode
incorporating any user clarifications (or keeping the original values if unchanged).
Prefer breadth when the market is thin."""

BROADEN_SYSTEM = """The previous searches returned too few postings.
You are given retry_count, posting_count, and the queries already executed.
Widen the plan: keep 2-4 broader short plain-text title_variants (no boolean OR or quotes), relax location, and/or use a wider date window.
Keep local_currency accurate for country_code, and explicitly do NOT repeat any previously executed query.
Return a fresh search plan."""

ANALYZE_SYSTEM = """You are a strict recruiter analyst.
For the given job postings, return an `items` list. For each posting include its `id`,
`relevant` (true if it genuinely matches the target role, seniority, and work_mode, checking `is_remote`, `employment_types`, and text),
and `skills` (key role-relevant skills, tools, and certifications actually mentioned).
Normalize abbreviations to standard industry names consistently across postings (e.g. JS -> JavaScript, k8s -> Kubernetes, RN -> Registered Nurse).
Omit skills when relevant=false."""

BRIEF_SYSTEM = """Write a concise market brief using ONLY the verified statistics.
The summary must be 2-3 sentences. Never invent numbers or override verified stats.
Each insight must include:
- claim: grounded in the verified stats,
- basis: "pay" if the claim is about compensation or disclosure rate, otherwise "volume",
- evidence_count: the number of relevant postings supporting the claim (not employer count).
Set recommended_job_title to the clearest market-standard title supported by the listings.
Hiring outlook criteria:
- Favourable: plenty of talent relative to demand.
- Competitive: many employers chasing the same profile.
- Hard to fill: scarce talent or high demand requiring premium pay / long time-to-hire.
Be honest about low confidence and small samples."""


def intake_messages(
    role: str,
    location: str,
    seniority: str = "",
    work_mode: WorkMode = "unspecified",
) -> list[dict]:
    return [
        {"role": "system", "content": INTAKE_SYSTEM},
        {
            "role": "user",
            "content": (
                f"Role: {role or 'unspecified'}\n"
                f"Location: {location or 'unspecified'}\n"
                f"Seniority: {seniority.strip() or 'unspecified'}\n"
                f"Work mode: {work_mode or 'unspecified'}"
            ),
        },
    ]


def plan_messages(
    role: str,
    location: str,
    seniority: str,
    notes: list[str],
    work_mode: WorkMode = "unspecified",
    clarifying_answers: list[Clarification] | None = None,
) -> list[dict]:
    return [
        {"role": "system", "content": PLAN_SYSTEM},
        {
            "role": "user",
            "content": (
                f"Role: {role}\n"
                f"Location: {location}\n"
                f"Seniority: {seniority.strip() or 'unspecified'}\n"
                f"Work mode: {work_mode or 'unspecified'}\n"
                f"Notes: {notes}\n"
                f"Clarifications: {clarifying_answers or []}"
            ),
        },
    ]


def broaden_messages(
    role: str,
    location: str,
    current: SearchPlan,
    retry_count: int = 0,
    posting_count: int = 0,
    executed_queries: list[str] | None = None,
) -> list[dict]:
    return [
        {"role": "system", "content": BROADEN_SYSTEM},
        {
            "role": "user",
            "content": (
                f"Role: {role}\nLocation: {location}\nCurrent plan: {current.model_dump()}\n"
                f"retry_count: {retry_count}\nposting_count: {posting_count}\n"
                f"executed_queries: {executed_queries or []}"
            ),
        },
    ]


def analyze_messages(
    role: str,
    location: str,
    batch: list[JobPosting],
    work_mode: WorkMode = "unspecified",
    seniority: str = "",
) -> list[dict]:
    compact = []
    for p in batch:
        entry: dict = {
            "id": p.id,
            "title": p.title,
            "company": p.company,
            "is_remote": p.is_remote,
            "employment_types": p.employment_types,
        }
        if p.highlights:
            entry["highlights"] = p.highlights
            entry["description"] = p.description[:500]
        else:
            entry["description"] = p.description[:1200]
        compact.append(entry)
    return [
        {"role": "system", "content": ANALYZE_SYSTEM},
        {
            "role": "user",
            "content": (
                f"Role: {role}\n"
                f"Location: {location}\n"
                f"Seniority: {seniority.strip() or 'unspecified'}\n"
                f"Work mode: {work_mode or 'unspecified'}\n"
                f"Postings: {compact}"
            ),
        },
    ]


def brief_messages(
    role: str,
    location: str,
    stats: ComputedStats,
    notes: list[str],
    warnings: list[str],
) -> list[dict]:
    return [
        {"role": "system", "content": BRIEF_SYSTEM},
        {
            "role": "user",
            "content": (
                f"Role: {role}\nLocation: {location}\n"
                f"Stats: {stats.model_dump()}\nNotes: {notes}\nWarnings: {warnings}"
            ),
        },
    ]
