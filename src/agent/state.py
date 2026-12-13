import operator
from .stats import dedupe_postings
from typing import Annotated, TypedDict
from .schemas import SearchPlan, ComputedStats, MarketBrief, JobPosting, Clarification, PostingAnalysis, WorkMode

class AgentState(TypedDict, total=False):
    """
    State for the agent. We refer to various schemas from ./schemas.py, so check that out for greater detail into some of the "shapes" for this state.
    """
    user_id: str # in production, this would come from the decoded JWT sub for an authenticated user that saves their perferences and chats
    role: str
    location: str
    seniority: str
    work_mode: WorkMode # check DECISION_LOG, "unspecified" triggers clarify while "any" is an explicit choice
    preferred_currency: str | None
    require_plan_approval: bool
    demo_cache_key: str | None # zero-credit cached demo postings key, see ./graph.py fetch_postings
    is_ambiguous: bool # see enhancemennts/issues
    clarifying_questions: list[str]
    clarifying_answers: list[Clarification]
    search_plan: SearchPlan
    postings: Annotated[list[JobPosting], dedupe_postings]
    retry_count: int
    # operator.add is a reducer, and LangGraph uses it to ensure that the next list[str] in say, executed_queries is added to the existing queries, and doesn't replace them as a whole 
    executed_queries: Annotated[list[str], operator.add]
    batch_results: Annotated[list[PostingAnalysis], operator.add]
    computed_stats: ComputedStats 
    market_brief: MarketBrief
    api_warnings: Annotated[list[str], operator.add]
    run_notes: Annotated[list[str], operator.add]
