import json
import logging
import os
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import batched, zip_longest
from pathlib import Path
from typing import Any, get_args

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, StateGraph
from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore
from langgraph.types import Send, interrupt
from pydantic import BaseModel, Field

from .prompts import (
    analyze_messages,
    brief_messages,
    broaden_messages,
    intake_messages,
    plan_messages,
)
from .schemas import (
    BatchAnalysisResult,
    Clarification,
    IntakeAssessment,
    JobPosting,
    MarketBrief,
    PostingAnalysis,
    SearchPlan,
    WorkMode,
)
from .state import AgentState
from .stats import canonicalize_skills, compute_market_stats
from .tools import get_fx_rates, search_jsearch_jobs

load_dotenv()
logger = logging.getLogger(__name__)

_VALID_WORK_MODES = frozenset(get_args(WorkMode.__value__))
_JSEARCH_ARG_KEYS = frozenset(search_jsearch_jobs.args)
_DEMO_CACHE_DIR = Path(__file__).resolve().parent / "demo_cache"
_DEMO_CACHE_KEY_RE = re.compile(r"[A-Za-z0-9_-]+")
_LLM_GATE = threading.Lock()
_LLM_NEXT_AT = 0.0

BASE_URL = os.getenv("LLM_BASE_URL")
MODEL = os.getenv("LLM_MODEL")
FALLBACK_MODEL = os.getenv("LLM_FALLBACK_MODEL")
API_KEY= os.getenv("LLM_API_KEY")
THINKING_LEVEL = os.getenv("LLM_THINKING_LEVEL")

def get_llm(model: str | None = None) -> ChatOpenAI:
    """
    Return an interface to the desired model via the configured base url, API keys, and reasoning effort.
    We only comply with OpenAI compatible endpoints here.
    """
    raw_url = (BASE_URL or "").strip()
    base_url = raw_url.rstrip("/").removesuffix("/chat/completions") or None
    thinking = (THINKING_LEVEL or "").strip().lower()
    reasoning_effort = "none" if thinking in ("off", "disabled") else (thinking or None)
    return ChatOpenAI(
        model=model or MODEL,
        api_key=API_KEY,
        temperature=0,
        base_url=base_url,
        reasoning_effort=reasoning_effort,
        timeout=45.0,
        max_retries=0,
    )


def _parse_json_text(text: str) -> str:
    """
    Strip prose or ```json ... ``` markdown fences around the JSON object by slicing from the first { to the last }.
    """
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        text = text[start : end + 1]
    return text

def _invoke_json(schema, llm, messages: list[dict]):
    """
    Append a final user message embedding schema.model_json_schema(), call llm.invoke(...), strips fences and validate the response.
    """
    instruction = {
        "role": "user",
        "content": (
            "Respond with ONLY valid JSON matching this schema (no prose, no markdown fences):\n"
            + json.dumps(schema.model_json_schema())
        ),
    }
    reply = llm.invoke([*messages, instruction])
    return schema.model_validate_json(_parse_json_text(reply.text))


def _is_rate_limit(exc: Exception) -> bool:
    if getattr(exc, "status_code", None) == 429:
        return True
    msg = str(exc).lower()
    return "429" in msg or "too many requests" in msg or "rate limit" in msg


def _is_timeout(exc: Exception) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    msg = str(exc).lower()
    return "timed out" in msg or "timeout" in msg


def _wait_for_llm_slot(min_spacing: float = 0.85) -> None:
    global _LLM_NEXT_AT
    with _LLM_GATE:
        now = time.monotonic()
        scheduled = max(now, _LLM_NEXT_AT)
        _LLM_NEXT_AT = scheduled + min_spacing
    wait = scheduled - now
    if wait > 0:
        time.sleep(wait)


def _push_rate_limit_cooldown(cooldown: float) -> None:
    global _LLM_NEXT_AT
    with _LLM_GATE:
        _LLM_NEXT_AT = max(_LLM_NEXT_AT, time.monotonic() + cooldown)


def invoke_structured[T: BaseModel](schema: type[T], messages: list[dict], retries: int = 3) -> T:
    """
    Call the primary (and optional fallback) model and return a validated instance of schema.
    Prefers direct JSON schema extraction on ChatOpenAI endpoints (significantly faster than tool-calling
    on OpenAI-compatible inference gateways) and backs off with shared cross-thread jitter on HTTP 429.
    """
    primary = MODEL
    fallback = FALLBACK_MODEL or MODEL
    models = list(dict.fromkeys([primary, fallback]))
    last_error: Exception | None = None

    for model_idx, model in enumerate(models):
        llm = get_llm(model)
        prefer_json = isinstance(llm, ChatOpenAI)
        pace_calls = type(llm) is ChatOpenAI
        attempt = 0
        rate_limit_hits = 0
        max_rate_limits = 6
        while attempt < retries:
            steps = (
                (
                    ("json", lambda: _invoke_json(schema, llm, messages)),
                    ("structured", lambda: llm.with_structured_output(schema).invoke(messages)),
                )
                if prefer_json
                else (
                    ("structured", lambda: llm.with_structured_output(schema).invoke(messages)),
                    ("json", lambda: _invoke_json(schema, llm, messages)),
                )
            )
            hit_rate_limit = False
            for mode, fn in steps:
                try:
                    if pace_calls:
                        _wait_for_llm_slot()
                    if (result := fn()) is not None:
                        return result
                    last_error = ValueError("returned None")
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                    if _is_rate_limit(exc):
                        rate_limit_hits += 1
                        has_more = (rate_limit_hits <= max_rate_limits) or (model_idx + 1 < len(models))
                        if has_more and rate_limit_hits <= max_rate_limits:
                            delay = min(2.5 * rate_limit_hits, 12.0) + random.uniform(0.3, 1.3)
                            if pace_calls:
                                _push_rate_limit_cooldown(delay)
                            logger.warning(
                                "rate limited on %s (%s, %s, rl %d/%d); backing off %.2fs",
                                schema.__name__,
                                model,
                                mode,
                                rate_limit_hits,
                                max_rate_limits,
                                delay,
                            )
                            time.sleep(delay)
                            hit_rate_limit = True
                        elif model_idx + 1 < len(models):
                            attempt = retries
                        else:
                            attempt = retries
                        break
                    if _is_timeout(exc):
                        logger.warning(
                            "timed out on %s (%s, %s, attempt %d): %s",
                            schema.__name__,
                            model,
                            mode,
                            attempt + 1,
                            exc,
                        )
                        break
                logger.warning(
                    "structured output %s fallback for %s (%s, attempt %d): %s",
                    mode,
                    schema.__name__,
                    model,
                    attempt + 1,
                    last_error,
                )
            if not hit_rate_limit:
                attempt += 1

    raise RuntimeError(f"structured output failed for {schema.__name__}: {last_error}")


def _ensure_plan(raw: Any) -> SearchPlan:
    """
    Normalise raw search_plan state (SearchPlan instance, dict, or None) into a validated SearchPlan.
    """
    if isinstance(raw, SearchPlan):
        return raw
    if isinstance(raw, dict):
        return SearchPlan.model_validate(raw)
    return SearchPlan()


def intake(state: AgentState, *, store: BaseStore) -> dict:
    """
    Triage the user's request for ambiguity, load saved currency preferences if unset, and seed assumptions when clear.
    A maximum of 3 clarifying questions are allowed.
    """
    assessment = invoke_structured(
        IntakeAssessment,
        intake_messages(
            state.get("role", ""),
            state.get("location", ""),
            state.get("seniority", ""),
            state.get("work_mode", "unspecified"),
        ),
    )
    updates: dict[str, Any] = {
        "is_ambiguous": assessment.is_ambiguous,
        "clarifying_questions": assessment.clarifying_questions[:3],
    }
    user_id = state.get("user_id") or "default"
    if currency := str(state.get("preferred_currency") or "").strip().upper():
        updates["preferred_currency"] = currency
        store.put(("prefs", user_id), "defaults", {"currency": currency})
    elif (item := store.get(("prefs", user_id), "defaults")) and (
        saved := item.value.get("currency")
    ):
        updates["preferred_currency"] = saved
    if not assessment.is_ambiguous and assessment.assumptions:
        updates["run_notes"] = assessment.assumptions
    return updates


def route_after_intake(state: AgentState) -> str:
    """
    Route ambiguous requests with clarifying questions to clarify, otherwise proceed directly to plan_search.
    """
    return "clarify" if state.get("is_ambiguous") and state.get("clarifying_questions") else "plan_search"


def _normalize_clarifications(answers: Any, questions: list[str]) -> list[Clarification]:
    """
    Normalise arbitrary resume payloads (dict, list, str, or None) into aligned question/answer pairs.
    """
    raw = answers.get("answers", []) if isinstance(answers, dict) else answers
    items = raw if isinstance(raw, list) else ([] if raw in (None, "") else [raw])
    normalized: list[Clarification] = []
    for item, default_q in zip_longest(items, questions):
        fallback_q = default_q or "Clarification"
        if isinstance(item, dict):
            q = str(item.get("question") or fallback_q)
            val = item.get("answer")
        else:
            q, val = fallback_q, item
        normalized.append({"question": q, "answer": "" if val is None else str(val)})
    return normalized


def clarify(state: AgentState, *, store: BaseStore) -> dict:
    """
    Interrupt the run to gather user clarifications, apply optional overrides, and persist currency preferences.
    """
    questions = state.get("clarifying_questions", [])
    answers = interrupt({"type": "clarification", "questions": questions})
    normalized = _normalize_clarifications(answers, questions)
    notes = [
        f"Q: {qa['question']} | A: {qa['answer'].strip() or '(skipped; proceeding with assumptions)'}"
        for qa in normalized
    ]
    updates: dict[str, Any] = {"clarifying_answers": normalized, "run_notes": notes}
    if isinstance(answers, dict):
        for key in ("role", "location", "seniority"):
            if isinstance(val := answers.get(key), str) and val.strip():
                updates[key] = val.strip()
        if isinstance(raw_mode := answers.get("work_mode"), str) and (
            mode := raw_mode.strip().lower()
        ) in _VALID_WORK_MODES:
            updates["work_mode"] = mode
        if currency := str(answers.get("preferred_currency") or "").strip().upper():
            updates["preferred_currency"] = currency
            store.put(("prefs", state.get("user_id") or "default"), "defaults", {"currency": currency})
            notes.append(f"Saved preferred currency {currency}")
    return updates


def plan_search(state: AgentState) -> dict:
    """
    Generate a SearchPlan from state and clarifications, sync resolved fields back to state, and derive work_from_home in code.
    """
    work_mode: WorkMode = state.get("work_mode", "unspecified")
    plan = invoke_structured(
        SearchPlan,
        plan_messages(
            state.get("role", ""),
            state.get("location", ""),
            state.get("seniority", ""),
            state.get("run_notes", []),
            work_mode,
            state.get("clarifying_answers", []),
        ),
    )
    updates: dict[str, Any] = {}
    for key, val in (
        ("role", plan.resolved_role),
        ("location", plan.resolved_location),
        ("seniority", plan.resolved_seniority),
    ):
        if val.strip():
            updates[key] = val.strip()
    if plan.resolved_work_mode != "unspecified":
        work_mode = plan.resolved_work_mode
        updates["work_mode"] = work_mode
    updates["search_plan"] = plan.model_copy(update={"work_from_home": work_mode == "remote"})
    return updates


def route_after_plan(state: AgentState) -> str:
    """
    Route to approve_plan when plan approval is requested, otherwise proceed directly to fetch_postings.
    """
    return "approve_plan" if state.get("require_plan_approval") else "fetch_postings"


def approve_plan(state: AgentState) -> dict:
    """
    Interrupt for human review/editing of the SearchPlan, revalidate patched fields, and keep work_from_home aligned with work_mode.
    """
    plan = _ensure_plan(state.get("search_plan"))
    edited = interrupt({"type": "plan_approval", "plan": plan.model_dump()})
    if isinstance(edited, dict) and isinstance(patch := edited.get("plan", edited), dict):
        plan = SearchPlan.model_validate(
            {**plan.model_dump(), **{k: v for k, v in patch.items() if v is not None}}
        )
    updates: dict[str, Any] = {}
    for key, val in (
        ("role", plan.resolved_role),
        ("location", plan.resolved_location),
        ("seniority", plan.resolved_seniority),
    ):
        if val.strip():
            updates[key] = val.strip()
    work_mode: WorkMode = (
        plan.resolved_work_mode
        if plan.resolved_work_mode != "unspecified"
        else state.get("work_mode", "unspecified")
    )
    updates["work_mode"] = work_mode
    updates["search_plan"] = plan.model_copy(update={"work_from_home": work_mode == "remote"})
    return updates


class _JSearchCall(BaseModel):
    """
    Schema describing a single search_jsearch_jobs invocation when planning tool calls via JSON fallback.
    """
    query: str
    country: str = "us"
    date_posted: str = "month"
    cursor: str | None = None
    num_pages: int = 3
    work_from_home: bool | None = None


class _PlannedCalls(BaseModel):
    """
    Container schema wrapping 1-2 planned JSearch tool calls.
    """
    calls: list[_JSearchCall] = Field(default_factory=list)


def _invoke_single_jsearch(args: dict[str, Any]) -> tuple[str, dict | None, str | None]:
    """
    Execute one search_jsearch_jobs call safely inside a worker thread, returning (query, result, error).
    """
    q = str(args.get("query") or "")
    try:
        return q, search_jsearch_jobs.invoke(args), None
    except Exception as exc:  # noqa: BLE001
        return q, None, f"Query '{q}': tool error: {exc}"


def _execute_tool_calls(state: AgentState) -> tuple[list[dict], list[str], list[str], list[str]]:
    """
    Plan 1-2 non-repeating JSearch tool calls (via bind_tools with JSON fallback), enforce work_from_home, and run them concurrently.
    """
    plan = _ensure_plan(state.get("search_plan"))
    messages = [
        {
            "role": "system",
            "content": (
                "Plan 1-2 JSearch tool calls using short natural search phrases "
                "(e.g. 'Senior Backend Engineer in Austin, TX' or 'Backend Engineer Austin TX'): "
                "one title per call, no boolean OR or quotes, max 2 calls, and do not repeat executed queries."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Plan: {plan.model_dump()}. Role: {state.get('role')}. "
                f"Location: {state.get('location')}. Already executed queries: {state.get('executed_queries', [])}."
            ),
        },
    ]

    notes: list[str] = []
    raw_calls: list[dict[str, Any]] = []
    llm = get_llm()
    if not isinstance(llm, ChatOpenAI):
        try:
            ai = llm.bind_tools([search_jsearch_jobs]).invoke(messages)
            raw_calls = [
                call["args"]
                for call in (getattr(ai, "tool_calls", None) or [])[:2]
                if call.get("name") == search_jsearch_jobs.name and isinstance(call.get("args"), dict)
            ]
        except Exception as exc:  # noqa: BLE001
            notes.append(f"Tool-calling unsupported ({exc}); planning via JSON")

    if not raw_calls:
        try:
            planned = invoke_structured(_PlannedCalls, messages)
            raw_calls = [c.model_dump(exclude_none=True) for c in planned.calls[:2]]
        except Exception as exc:  # noqa: BLE001
            return [], [], [*notes, f"LLM tool planning failed ({exc}); no postings fetched"], []

    seen = {q.strip().lower() for q in state.get("executed_queries", []) if q}
    prepared: list[dict[str, Any]] = []
    for raw in raw_calls:
        args = {k: v for k, v in raw.items() if k in _JSEARCH_ARG_KEYS}
        query_key = str(args.get("query") or "").strip().lower()
        if query_key and query_key not in seen:
            seen.add(query_key)
            args["work_from_home"] = True if plan.work_from_home else None
            prepared.append(args)

    if not prepared:
        return [], [], notes, []

    with ThreadPoolExecutor(max_workers=min(2, len(prepared))) as executor:
        results = list(executor.map(_invoke_single_jsearch, prepared))

    postings, warnings, queries = [], [], []
    for q, result, err in results:
        if q:
            queries.append(q)
        if err is not None:
            warnings.append(err)
            continue
        assert result is not None
        batch = result.get("postings", [])
        postings.extend(batch)
        warnings.extend(result.get("warnings", []))
        notes.append(f"Query '{q}': fetched {len(batch)} postings (cached={result.get('cached')})")

    return postings, warnings, notes, queries


def _load_demo_cache(raw_key: Any) -> tuple[list[JobPosting], str] | None:
    """
    Resolve, validate, and load a demo cache file inside _DEMO_CACHE_DIR, returning postings and the safe key or None.
    """
    if not raw_key:
        return None
    key = str(raw_key)
    if _DEMO_CACHE_KEY_RE.fullmatch(key) is None:
        logger.warning("Ignoring invalid demo_cache_key: %r", key)
        return None
    base = _DEMO_CACHE_DIR.resolve()
    candidate = (_DEMO_CACHE_DIR / f"{key}.json").resolve()
    if not candidate.is_relative_to(base) or not candidate.is_file():
        logger.warning("Ignoring demo_cache_key outside cache or missing: %r", key)
        return None
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8"))
        raw_postings = payload["postings"] if isinstance(payload, dict) else payload
        postings = [JobPosting.model_validate(p) for p in raw_postings]
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to load demo cache %r: %s", key, exc)
        return None
    return postings, key


def fetch_postings(state: AgentState) -> dict:
    """
    Load zero-credit demo cache postings when a valid key is set, otherwise fetch via planned JSearch calls.
    """
    if loaded := _load_demo_cache(state.get("demo_cache_key")):
        postings, key = loaded
        return {
            "postings": postings,
            "run_notes": [f"Demo cache '{key}': loaded {len(postings)} cached postings (0 JSearch credits spent)"],
        }
    raw_postings, warnings, notes, queries = _execute_tool_calls(state)
    updates: dict[str, Any] = {
        "postings": [p if isinstance(p, JobPosting) else JobPosting.model_validate(p) for p in raw_postings]
    }
    for key, val in (("api_warnings", warnings), ("run_notes", notes), ("executed_queries", queries)):
        if val:
            updates[key] = val
    return updates


def route_after_fetch(state: AgentState):
    """
    Broaden thin searches up to two retries, short-circuit to brief when empty, or fan out chunks of 10 to analyze_batch.
    """
    postings = state.get("postings", [])
    retry_count = state.get("retry_count", 0)
    if len(postings) < 15 and retry_count < 2:
        return "broaden_search"
    if not postings:
        return "aggregate_and_brief"
    return [
        Send(
            "analyze_batch",
            {
                "batch": list(chunk),
                "role": state.get("role", ""),
                "location": state.get("location", ""),
                "work_mode": state.get("work_mode", "unspecified"),
                "seniority": state.get("seniority", ""),
            },
        )
        for chunk in batched(postings, 10)
    ]


def broaden_search(state: AgentState) -> dict:
    """
    Widen the SearchPlan after thin results while avoiding executed queries and preserving Python-derived work_from_home.
    """
    prev_retries = state.get("retry_count", 0)
    next_retry = min(prev_retries + 1, 2)
    plan = invoke_structured(
        SearchPlan,
        broaden_messages(
            state.get("role", ""),
            state.get("location", ""),
            _ensure_plan(state.get("search_plan")),
            retry_count=prev_retries,
            posting_count=len(state.get("postings", [])),
            executed_queries=state.get("executed_queries", []),
        ),
    )
    work_mode: WorkMode = state.get("work_mode", "unspecified")
    return {
        "retry_count": next_retry,
        "search_plan": plan.model_copy(update={"work_from_home": work_mode == "remote"}),
        "run_notes": [f"Broadened search (attempt {next_retry})"],
    }


def analyze_batch(batch_state: dict) -> dict:
    """
    Score relevance and extract canonicalized skills for a single chunk of postings in parallel.
    Aliases long opaque posting IDs to compact 1..N keys during inference to cut output tokens and prevent truncation.
    """
    raw_batch = batch_state.get("batch", [])
    batch = [p if isinstance(p, JobPosting) else JobPosting.model_validate(p) for p in raw_batch]
    alias_to_id = {str(i + 1): p.id for i, p in enumerate(batch)}
    aliased_batch = [p.model_copy(update={"id": str(i + 1)}) for i, p in enumerate(batch)]
    result = invoke_structured(
        BatchAnalysisResult,
        analyze_messages(
            batch_state.get("role", ""),
            batch_state.get("location", ""),
            aliased_batch,
            batch_state.get("work_mode", "unspecified"),
            batch_state.get("seniority", ""),
        ),
    )
    return {
        "batch_results": [
            item.model_copy(
                update={
                    "id": alias_to_id.get(item.id, item.id),
                    "skills": canonicalize_skills(item.skills) if item.relevant else [],
                }
            )
            for item in result.items
        ]
    }


def aggregate_and_brief(state: AgentState) -> dict:
    """
    Fetch FX rates, infer local salary currency when matching country_code, compute deterministic stats, and generate the MarketBrief.
    """
    plan = _ensure_plan(state.get("search_plan"))
    postings = [
        p if isinstance(p, JobPosting) else JobPosting.model_validate(p)
        for p in state.get("postings", [])
    ]
    batch_results = [
        r if isinstance(r, PostingAnalysis) else PostingAnalysis.model_validate(r)
        for r in state.get("batch_results", [])
    ]
    fx_rates, fx_warnings = get_fx_rates()

    plan_country = plan.country_code.strip().upper()
    local_currency = plan.local_currency.strip().upper()
    inferred_postings = [
        p.model_copy(update={"currency": local_currency, "currency_inferred": True})
        if (p.salary_min is not None or p.salary_max is not None)
        and not p.currency
        and local_currency
        and plan_country
        and (not (p.country or "").strip() or (p.country or "").strip().upper() == plan_country)
        else p
        for p in postings
    ]

    target_currency = (state.get("preferred_currency") or local_currency or "USD").strip().upper()
    stats = compute_market_stats(
        inferred_postings,
        batch_results,
        fx_rates,
        target_currency=target_currency,
    )

    existing_notes = state.get("run_notes", [])
    candidates = list(stats.assumptions)
    if state.get("retry_count", 0) >= 2 and len(postings) < 15:
        candidates.append(
            f"Search retries exhausted (2/2) with only {len(postings)} postings; "
            "proceeding with limited sample."
        )
    seen_notes = set(existing_notes)
    new_notes = [n for n in dict.fromkeys(candidates) if n not in seen_notes]
    notes = [*existing_notes, *new_notes]
    warnings = list(dict.fromkeys([*state.get("api_warnings", []), *fx_warnings]))

    brief = invoke_structured(
        MarketBrief,
        brief_messages(
            state.get("role", ""),
            state.get("location", ""),
            stats,
            notes,
            warnings,
        ),
    )
    clamped = [
        ins.model_copy(update={"evidence_count": max(0, min(ins.evidence_count, stats.relevant_count))})
        for ins in brief.insights
    ]
    brief = brief.model_copy(update={"insights": clamped})

    updates: dict[str, Any] = {
        "computed_stats": stats,
        "market_brief": brief,
        "run_notes": new_notes,
    }
    if fx_warnings:
        updates["api_warnings"] = fx_warnings
    return updates


def build_graph(checkpointer=None, store=None):
    """
    Assemble and compile the Talent Market Scout LangGraph with HITL checkpoints and schema msgpack allowlisting.
    """
    builder = StateGraph(AgentState)
    for node in (
        intake,
        clarify,
        plan_search,
        approve_plan,
        fetch_postings,
        broaden_search,
        analyze_batch,
        aggregate_and_brief,
    ):
        builder.add_node(node)

    builder.set_entry_point("intake")
    builder.add_conditional_edges("intake", route_after_intake, {"clarify": "clarify", "plan_search": "plan_search"})
    builder.add_edge("clarify", "plan_search")
    builder.add_conditional_edges("plan_search", route_after_plan, {"approve_plan": "approve_plan", "fetch_postings": "fetch_postings"})
    builder.add_edge("approve_plan", "fetch_postings")
    builder.add_conditional_edges(
        "fetch_postings",
        route_after_fetch,
        path_map=["broaden_search", "aggregate_and_brief", "analyze_batch"],
    )
    builder.add_edge("broaden_search", "fetch_postings")
    builder.add_edge("analyze_batch", "aggregate_and_brief")
    builder.add_edge("aggregate_and_brief", END)

    if checkpointer is None:
        serde = JsonPlusSerializer(
            allowed_msgpack_modules=[
                ("agent.schemas", "SearchPlan"),
                ("agent.schemas", "JobPosting"),
                ("agent.schemas", "PostingAnalysis"),
                ("agent.schemas", "ComputedStats"),
                ("agent.schemas", "MarketBrief"),
            ]
        )
        checkpointer = InMemorySaver(serde=serde)
    return builder.compile(checkpointer=checkpointer, store=store or InMemoryStore())
