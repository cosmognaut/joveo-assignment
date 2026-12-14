#show link: underline
#set page(
  paper: "us-letter",
  margin: (x: 1.25cm, top: 0.95cm, bottom: 0.90cm),
)
#set text(
  font: "New Computer Modern",
  size: 9.4pt,
)
#set par(
  justify: true,
  leading: 0.60em,
  spacing: 0.60em,
)
#set list(spacing: 0.55em, tight: true)
#set enum(spacing: 0.50em, tight: true)
#show heading.where(level: 1): set text(size: 11.2pt)
#show heading.where(level: 1): set block(above: 1.05em, below: 0.50em)

#align(center)[
  #text(size: 15pt, weight: "bold")[vedette] \
  #text(size: 10.8pt, weight: "medium", style: "italic")[Architecture and Design Write-Up]
]

= Summary
Customer Success Managers often receive underspecified hiring briefs ("Engineer in Texas") and need an objective, client-ready market baseline fast. _vedette_ is a LangGraph market research agent that clarifies ambiguous scope, gathers and deduplicates live postings, computes compensation and market statistics deterministically in Python, and synthesizes an auditable brief.

*Live console:* #link("https://vedette.ishu.foo/")\; *Repo:* #link("https://github.com/cosmognaut/joveo-assignment")[github.com/cosmognaut/joveo-assignment]

= 1. Architecture (graph, state & data source)

_vedette_ uses an explicit LangGraph `StateGraph` separating *LLM judgment* (scoping, query planning, relevance/skill extraction, prose synthesis) from *deterministic Python computation* (deduplication, FX normalization, salary percentiles, confidence scoring).

- *Pipeline:* Five stages: `intake` → conditional `clarify` → `plan_search` → optional `approve_plan` → `fetch_postings` → conditional `broaden_search` loop (up to 2 retries if raw deduplicated postings `< 15`) → parallel `analyze_batch` fan-out via LangGraph `Send()` (chunks of 10) → `aggregate_and_brief`.

- *State and contracts:* All node contracts are typed in Pydantic, with custom reducers (including `dedupe_postings`) on `AgentState` and msgpack allowlisting on `InMemorySaver`. `MarketBrief` holds only LLM judgment; `ComputedStats` holds deterministic numbers. Derived Markdown (`brief_markdown`) stays out of graph state and is projected on demand at API/CLI boundaries so checkpoints stay minimal. Cross-run currency preferences live in a namespaced `InMemoryStore` (`user_id`, extendable to JWT claims).

- *Data source:* While Adzuna is a reasonable default, its free API limits made JSearch v2 (OpenWebNinja) a better fit: public API across 166 countries with cursor pagination, `fields=` projection, and zero scraping, paired with daily-cached live FX (`open.er-api.com`) and LLM-inferred `local_currency` instead of static currency tables.

- *Math and confidence:* Pay across 5 periods (`annual`, `monthly`, `weekly`, `daily`, `hourly`) is 40h/week FTE-annualized, FX-converted, and two-stage filtered (USD \$1k--\$2M bounds, then Tukey 1.5x IQR for `n >= 4`). Python computes `volume_confidence` (High `>= 30`, Med `>= 10`, Low `< 10` relevant) and `pay_confidence` (High `>= 15`, Med `>= 5`, Low `< 5` usable salaries); `BriefInsight` emits only `basis: "volume" | "pay"` so Python resolves tiers and clamps `evidence_count <= relevant_count` without trusting LLM math.

- *Evals:* LLM outputs are evaluated via 52 offline unit/eval checks (`tests/test_agent.py`, `tests/test_evals.py`) plus 4 opt-in live routing checks (`RUN_LIVE_EVALS=1`). Saved `samples/` briefs are validated for schema conformance, 2--3 sentence summary bounds, `evidence_count` clamping against `relevant_count`, deterministic confidence parity, and allowlisted skill/channel/benefit provenance against `ComputedStats`, alongside 250-posting `Send()` batching, outlier/FX regressions, and live ambiguity routing.

= 2. Human-in-the-Loop (pause and resume flow)

Ambiguity is modeled structurally: omitted request fields stay explicit sentinels (`work_mode="unspecified"`, `seniority=""`) rather than silently defaulting to `"any"`.

- _Where it pauses:_
  + `clarify` (conditional): `route_after_intake` pauses via LangGraph `interrupt()` only when `is_ambiguous` is true and concrete questions exist (e.g., asking discipline, Texas metro vs. statewide, and seniority/work mode for "Engineer, Texas"). Clear briefs skip directly to `plan_search`. (Try the "Engineer, Texas" sample to test this flow.)
  + `approve_plan` (optional second pause): users can toggle `require_plan_approval` to inspect or edit generated queries before spending JSearch credits.

- _How resuming works:_ Each run binds to a `thread_id` in `InMemorySaver`. When `interrupt()` fires, FastAPI emits a structured SSE pause event with the interrupt payload. Submitting answers calls `/runs/{id}/resume/stream`, invoking `Command(resume=...)` on the same `thread_id` to restore checkpointed state without re-running completed nodes and logging the Q&A transcript in `Run Notes`.

= 3. Known limitations
The current version has some limitations that it would be dishonest not to mention:
- `PostingAnalysis` uses a single `relevant: bool` without sub-criteria. Across identical cached NYC postings, borderline titles cause run-to-run drift (e.g., 25 vs. 36 kept of 44), introducing non-determinism across similar runs (see Next steps 1).

- `route_after_fetch` checks raw deduplicated count (`< 15`), not post-filter relevance. If a narrow HITL brief fetches 20 noisy postings that filter down to 3 matches, _vedette_ reports honest Low confidence instead of re-querying.

- JSearch v2 often leaves structured salary fields null despite statutory NYC ranges in text. A conservative regex fallback (`_extract_salary_from_text`) extracts bounded base ranges when structured fields are null (with \~80-char funding/equity/bonus guards) and logs `assumptions`, skipping single-point guesses (more a workaround than a clean fix).

- State is ephemeral, and public boards are demand-skewed: `InMemorySaver` and `InMemoryStore` require `--workers 1` and reset on restart, while job postings reflect employer demand rather than candidate supply.

= 4. Next steps
Near-term enhancements planned for the project:
+ _4-point relevance rubric:_ replace binary `relevant: bool` with structured sub-scores (`role`, `seniority`, `work_mode`, `location`) plus a one-line `exclusion_reason` so thresholds are tunable in Python and auditable in the UI.
+ _Post-filter auto-broadening:_ trigger broadening when post-filter relevant count falls below threshold, not just raw fetch count.
+ _Durable checkpoints & auth:_ swap in-memory checkpointer/store for Postgres and derive `user_id` from verified JWT claims.
+ _Supply-side telemetry:_ combine job-board demand with ATS funnel or candidate-supply signals for sharper hiring outlooks.

Architectural decisions are logged in `DECISION_LOG.md`; see `README.md` for setup and full details.
