# Decision Log

> **Note:** Every architectural decision documented here is my own. [@nooroid](https://github.com/nooroid) automatically appended entries to this log during development as decisions were made.

## 1. `user_id` is a store namespace, not authentication

- `user_id` scopes remembered currency preferences inside `InMemoryStore` so one user's preference cannot leak into another user's run.
- It is currently read from `RunRequest.user_id` (defaulting to `"default"`). In production, this should be derived from a verified JWT `sub` claim rather than a client-supplied request field.

## 2. Work mode and seniority use an `"unspecified"` sentinel instead of `None` or silent `"any"`

- `work_mode` is typed as `Literal["remote", "hybrid", "onsite", "any", "unspecified"]` (defaulting to `"unspecified"` on `RunRequest`), and `seniority` is a `str` defaulting to `""` rather than `None`.
- Keeping missing inputs as `"unspecified"` and `""` lets partial briefs (such as `"Engineer, Texas"`) pass FastAPI validation without 422 errors and trigger `intake` clarification, while reserving `"any"` strictly for an explicit user choice.

## 3. `work_from_home` is derived from `work_mode`, never guessed by the LLM

- `work_mode` on graph state is the user-owned source of truth. `SearchPlan.work_from_home` is only its JSearch filter projection, computed deterministically in Python rather than predicted by the model.
- Under JSearch's API spec, `work_from_home` defaults to `false` (meaning "do not restrict to remote-only", not "onsite-only"). As a result, `remote` maps to `true`, while `onsite`, `hybrid`, `any`, and `unspecified` map to `false` (or are omitted), leaving onsite and hybrid filtering to `analyze_batch`.

## 4. `search_plan` holds a typed `SearchPlan`, not a raw dict

- `AgentState.search_plan` is typed as `SearchPlan` from `schemas.py`, keeping the contract self-documenting and statically checkable instead of relying on loose `.get()` lookups.
- Because `InMemorySaver` serializes checkpoints with `JsonPlusSerializer` (msgpack), `build_graph()` registers the five Pydantic schema models in `allowed_msgpack_modules` to satisfy strict deserialization without warnings. If swapped to a plain-JSON checkpointer later, switch to `model_dump()` dicts.

## 5. Every known contract is modeled explicitly in `schemas.py`

- `computed_stats` uses a dedicated `ComputedStats` model rather than an untyped dict, so the brief generator, Markdown renderer, and LLM prompts all read typed fields.
- Any payload with an established contract (state, search plan, computed stats, market brief) is defined in `schemas.py`. Explicit contracts prevent ambiguous dicts from drifting across node boundaries.

## 6. Insight confidence is resolved deterministically via `basis`

- Because `stats.py` already computes `volume_confidence` and `pay_confidence` deterministically from sample counts, the LLM is never asked to emit `"High"`, `"Medium"`, or `"Low"` on `BriefInsight`.
- Instead, `BriefInsight` outputs `basis: Literal["volume", "pay"]`, and Python resolves the matching confidence label from `ComputedStats` at render and export time.

## 7. `MarketBrief` holds only LLM judgment; `ComputedStats` owns all deterministic outputs

- Rather than maintaining separate draft and final brief schemas, `MarketBrief` contains only LLM-synthesized judgment (`role`, `location`, `summary`, `recommended_job_title`, `insights` with `basis` and `evidence_count`, `hiring_outlook`, and `hiring_outlook_reason`).
- Deterministic outputs (`salary_band`, `top_skills`, `recommended_channels`, `top_benefits`, confidence tiers) remain on `ComputedStats`, and `run_notes` stays on `AgentState`. `render_markdown` and `build_brief_json` assemble the combined deliverable at export boundaries.
- `brief_markdown` is deliberately omitted from `AgentState` and rendered on demand alongside `brief_json` in `app.py` and `run_cli.py`, keeping derived presentation text out of graph checkpoints.

## 8. Prompt normalization plus punctuation-folded merging over a hardcoded `_SKILL_ALIASES` map

- Instead of maintaining a static `_SKILL_ALIASES` table (which inherently skews toward software engineering roles), `ANALYZE_SYSTEM` instructs the LLM to output standard industry skill names rather than abbreviations across any domain.
- `stats.py` merges skills deterministically by folding whitespace, punctuation, and case (`re.sub(r"[\s.\-_/]+", "", skill.lower())`) and preserves clean display casing with `_prefer_display`.

## 9. Live daily-cached FX rates injected from `tools.py` instead of a hardcoded table

- `stats.py` remains pure math without hardcoded `_FX_TO_USD` constants or static fallback tables, receiving `fx_rates` explicitly as a parameter (and allowing unit tests to pass deterministic mock rates).
- `tools.py` fetches live rates from a free, keyless endpoint (`open.er-api.com/v6/latest/USD`) with a 24-hour disk cache. If the endpoint is unreachable, FX-dependent conversions degrade transparently via `assumptions` instead of falling back to stale constants.

## 10. All JSearch salary periods are supported with logged FTE annualization

- `JobPosting.salary_period` and `_PERIOD_TO_ANNUAL` support all five JSearch OpenAPI periods (`annual: 1`, `monthly: 12`, `weekly: 52`, `daily: 260`, `hourly: 2080`).
- Because JSearch has no `hours_per_week` field, non-annual rates assume standard 40-hour/week FTE schedules and log an explicit note in `ComputedStats.assumptions` whenever annualization is applied.

## 11. Two-stage salary outlier filtering (USD sanity bounds plus Tukey 1.5x IQR)

- Stage 1 applies USD-equivalent sanity bounds (`1,000` to `2,000,000` USD) for any sample size to drop scraped noise and mis-tagged pay periods before converting to `target_currency`.
- Stage 2 runs when `n >= 4`, applying Tukey's `1.5 * IQR` fence (`[p25 - 1.5*IQR, p75 + 1.5*IQR]`, guarded by `if iqr > 0:`) to remove role-relative anomalies instead of mean +/- standard deviation, which extreme tails skew.

## 12. LLM-inferred `SearchPlan.local_currency` over a hardcoded `_COUNTRY_CURRENCY` map

- Rather than maintaining a static `_COUNTRY_CURRENCY` map, `SearchPlan.local_currency` supplies the ISO-4217 currency code for `country_code` (validated against live `fx_rates` in `stats.py`), covering all 166 countries without manual upkeep.
- Because JSearch `/search-v2` omits `job_salary_currency`, `aggregate_and_brief` infers `local_currency` for postings with salary numbers whose `country` matches `country_code` or is omitted (`None`/empty, such as `"Anywhere"` remote listings), logging `currency_inferred=True` in `assumptions`.

## 13. JSearch `/search-v2` with `fields=` projection, `top_benefits`, and `employment_types` over `/search`

- `tools.py` targets JSearch `/search-v2` over the deprecated `/search` endpoint for cursor pagination and `fields=` projection, stripping UI, geo, and O*NET payload bloat (as well as `job_salary_currency`) while keeping `job_highlights`, `job_is_remote`, `job_salary_string`, `job_employment_types`, and `job_benefits`.
- `stats.py` aggregates `job_benefits` across relevant postings into `ComputedStats.top_benefits` (`list[NamedCount]`), while `JobPosting.employment_types` preserves contract, full-time, and intern signals for downstream analysis.

## 14. Code-level guardrails on LLM tool calls, query deduplication, and routing

- `_execute_tool_calls` runs 1 to 2 tool calls concurrently via `ThreadPoolExecutor`, strips unknown or hallucinated arguments against `search_jsearch_jobs.args`, enforces Python-derived `work_from_home`, and skips duplicate or previously executed queries (`executed_queries`) using `query_key` rather than relying on prompt compliance alone.
- `route_after_intake` routes to `clarify` only when both `is_ambiguous` is true and `clarifying_questions` is non-empty, preventing empty clarification interrupts.

## 15. Conservative deterministic salary-range fallback from descriptions with provenance

- Empirically, OpenWebNinja JSearch `/search-v2` often leaves structured salary fields (`job_min_salary`, `job_max_salary`, `job_salary_period`, `job_salary_string`) `null` even when job descriptions contain explicit statutory pay bands (such as NYC pay-transparency postings).
- `tools._extract_salary_from_text` runs purely via deterministic regex in Python **only** when both `job_min_salary` and `job_max_salary` are `None`. It enforces a bounded range (`high <= 3 * low`), explicit currency and period markers, and roughly 80-character non-salary guards (`funding`, `raised`, `bonus`, `stipend`, `equity`, `401k`, etc.) unless overridden by adjacent base-pay phrasing.
- Postings populated through this fallback set `JobPosting.salary_extracted_from_text = True`, and `stats.compute_market_stats` records the provenance assumption whenever text-extracted salaries contribute to the reported pay distribution.
