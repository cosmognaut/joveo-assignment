<p align="center">
    <img src="./assets/vedette-wordmark.svg" alt="vedette wordmark" />
</p>
<div align="center">
    <h1 align="center">vedette <a href="https://vedette.ishu.foo/"><img src="https://img.shields.io/badge/visit-vedette.ishu.foo-07daf2?labelColor=0d1117" alt="live console" /></a> </h1>
</div>
<p align="center">hiring market research assistant for CSMs and recruiters</p>

<p align="center">
    <img src="./assets/vedette-hero.png" alt="UI screenshot" />
</p>


> **Note**: Declaration for generative AI use - [@nooroid](https://github.com/nooroid) is the alias I have given to my personal autonomous coding agent running inside pi. Commits attributed to it were agent-authored; I have reviewed and tested every change, making corrections along the way. An ADR for the project can be found in [`DECISION_LOG.md`](./DECISION_LOG.md).


## Table of contents
1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Quick start](#quick-start)
4. [Built with](#built-with)
5. [Project structure](#project-structure)
6. [Sample outputs](#sample-outputs)
7. [Testing & offline eval suite](#testing--offline-eval-suite)
8. [Known limitations](#known-limitations)

## Overview
vedette (old fr. "scout") is a LangGraph-based hiring market research agent built for Customer Success Managers and recruiting teams. Given a role brief, it clarifies ambiguous scope and optionally pauses for search-plan review via human-in-the-loop (`interrupt()`), gathers and deduplicates live job postings, computes compensation, FX normalisation, and market statistics deterministically in Python, and synthesizes a grounded, client-ready brief with explicit confidence tiers and provenance.

The core problem CSMs face with clients is ambiguity in what they really want, and vedette solves that by using real-world market data as an objective baseline to calibrate hiring expectations against. It gives CSMs an auditable brief they can share directly with clients (via Markdown, JSON, or a permalinked run).

## Architecture

vedette runs as an explicit LangGraph state machine that separates LLM judgment (scoping, query planning, relevance/skill extraction, prose synthesis) from deterministic Python computation (deduplication, FX normalisation, salary stats, confidence scoring):

```mermaid
flowchart TD
    Start(["Role brief input"]) --> Intake["Intake: triage role, location and work mode"]

    Intake --> Scope{"Ambiguous scope?"}
    Scope -->|Yes| Clarify(["HITL interrupt: clarify scope"])
    Scope -->|No| ClearScope["Scope verified (no HITL needed)"]
    Clarify --> Plan["Plan Search: title variants, country and currency"]
    ClearScope --> Plan

    Plan --> Review{"Review search plan?"}
    Review -->|Yes| Approve(["HITL interrupt: edit and approve plan"])
    Review -->|No| AutoProceed["Auto-proceed with generated plan"]
    Approve --> Fetch["Fetch Postings: JSearch v2 or demo cache"]
    AutoProceed --> Fetch

    Fetch --> Volume{"Raw postings under 15 and retries under 2?"}
    Volume -->|Yes| Broaden["Broaden Search: relax query, location or date (max 2x)"]
    Broaden --> Fetch

    Volume -->|No| HasPosts{"Any postings found?"}
    HasPosts -->|Yes| Analyze["Analyze Batch: parallel relevance and skill extraction (Send chunks of 10)"]
    HasPosts -->|No| SkipAnalysis["Skip batch analysis (0 postings)"]
    Analyze --> Brief["Aggregate and Brief: Python stats, FX and grounded brief"]
    SkipAnalysis --> Brief

    Brief --> Done(["Client-ready brief (UI / Markdown / JSON)"])

    classDef hitl fill:#fef3c7,stroke:#d97706,color:#111827
    classDef step fill:#eff6ff,stroke:#2563eb,color:#111827
    classDef decision fill:#ffffff,stroke:#64748b,color:#111827
    classDef terminal fill:#f3f4f6,stroke:#4b5563,color:#111827

    class Clarify,Approve hitl
    class Intake,ClearScope,Plan,AutoProceed,Fetch,Broaden,Analyze,SkipAnalysis,Brief step
    class Scope,Review,Volume,HasPosts decision
    class Start,Done terminal
```

Every run moves through five pipeline stages surfaced in the UI rail: amber nodes pause execution via LangGraph `interrupt()` for human input (`clarify`, `approve_plan`), thin searches loop automatically up to `2x`, and all compensation, FX, recency, and confidence calculations run deterministically in Python before final synthesis.

## Quick start
**Requirements:** Python **3.13+**, Node.js **18+** (for the web UI), and `uv`.

### 1. Configure the environment
```bash
uv sync
source .venv/bin/activate
cp .env.example .env      # set LLM_API_KEY (+ JSEARCH_API_KEY for live searches)
```

Cached demo presets (`Senior Backend Engineer, New York` and `Engineer, Texas`) load postings from `src/agent/demo_cache/`, so they spend **0** JSearch credits and only require an LLM endpoint.

### 2. Run the API (or interactive CLI)
```bash
# start FastAPI server (--app-dir src is required; keep 1 worker for InMemorySaver checkpoints)
uvicorn api.app:app --app-dir src --reload --port 8000

# or run the interactive terminal agent instead
python scripts/run_cli.py
```

### 3. Start the web console
```bash
cd web
npm install
npm run dev               # connects to http://localhost:8000 by default (override via VITE_API_BASE_URL)
```

## Built with

The core workflow (inside [`src/agent/`](./src/agent/)) was built using **LangGraph** (`StateGraph`, `Send()` fan-out, and `interrupt()` HITL checkpoints backed by `InMemorySaver` and `InMemoryStore`), with structured outputs and contracts enforced in **Pydantic v2** ([`schemas.py`](./src/agent/schemas.py)) and all quantitative compensation, recency, and FX math kept deterministic in Python ([`stats.py`](./src/agent/stats.py)). For inference, vedette works against any OpenAI-compatible endpoint via `langchain-openai`. In production on [vedette.ishu.foo](https://vedette.ishu.foo/) we run `claude-haiku-5-5` (low reasoning effort), while job data is fetched from **JSearch v2** (OpenWebNinja / RapidAPI) with live exchange rates from `open.er-api.com`. More info in [Architecture](#architecture).

The backend server ([`src/api/app.py`](./src/api/app.py)) uses **FastAPI** and **Uvicorn** to expose synchronous endpoints, checkpoint inspection (`GET /runs/{id}`), and Server-Sent Events (`/runs/stream`, `/runs/{id}/resume/stream`) with no external database required. The web console ([`web/`](./web/)) was built using **React 19** + **TypeScript** + **Tailwind CSS v4** with **Vite** as the bundler/build tool, served behind **Nginx** in production.

## Project structure

The repository uses a flat, modular layout separating the LangGraph agent (`src/agent/`), FastAPI server (`src/api/`), React console (`web/`), saved runs (`samples/`), and offline tests (`tests/`):

```text
.
├── src/
│   ├── agent/
│   │   ├── graph.py          # LangGraph workflow, Send() batching, HITL interrupts & retries
│   │   ├── prompts.py        # System/user prompts for intake, plan, broaden, analyze & brief
│   │   ├── schemas.py        # Pydantic v2 contracts (SearchPlan, PostingAnalysis, ComputedStats, MarketBrief)
│   │   ├── state.py          # Typed AgentState with dedupe_postings and list reducers
│   │   ├── stats.py          # Deterministic medians/IQR, outlier filtering, recency & confidence math
│   │   ├── tools.py          # JSearch v2 client, salary-range regex fallback & live FX fetcher
│   │   ├── markdown.py       # Export projections (render_markdown, build_brief_json)
│   │   └── demo_cache/       # Zero-credit cached postings for demo presets
│   └── api/
│       └── app.py            # FastAPI endpoints, SSE streams & run permalink retrieval
├── web/                      # React 19 + TypeScript + Tailwind v4 Vite web console
│   └── src/
│       ├── components/       # BriefCanvas, WorkflowRail, HitlPanel, PostingsTable, Navbar
│       ├── pages/            # LandingPage and WorkbenchPage (/scout)
│       └── lib/api.ts        # SSE client & run state hydration
├── samples/                  # Saved end-to-end sample outputs (NYC clear & Texas HITL)
├── scripts/
│   ├── run_cli.py            # Interactive CLI runner
│   └── generate_samples.py   # Reproducible sample-fixture generator
├── tests/
│   ├── test_agent.py         # Unit, routing & API tests
│   └── test_evals.py         # Offline grounding, >200-posting scale & regression eval suite
└── DECISION_LOG.md           # Architectural decision records
```

## Sample outputs

End-to-end sample artifacts generated by the agent are checked in under [`samples/`](./samples/) for both clear and ambiguous role briefs:

| Scenario | Input | HITL transcript | Rendered brief | Machine JSON |
| --- | --- | --- | --- | --- |
| **1. Clear brief** (`Senior Backend Engineer`, `New York, NY`) | [`input.json`](./samples/01_clear_senior_backend_nyc/input.json) | None *(skipped `clarify`)* | [`brief.md`](./samples/01_clear_senior_backend_nyc/brief.md) | [`brief.json`](./samples/01_clear_senior_backend_nyc/brief.json) |
| **2. Ambiguous brief** (`Engineer`, `Texas`, `unspecified` work mode) | [`input.json`](./samples/02_ambiguous_engineer_texas/input.json) | [`clarification.json`](./samples/02_ambiguous_engineer_texas/clarification.json) | [`brief.md`](./samples/02_ambiguous_engineer_texas/brief.md) | [`brief.json`](./samples/02_ambiguous_engineer_texas/brief.json) |

- **Clear run ([`01_clear_senior_backend_nyc`](./samples/01_clear_senior_backend_nyc/)):** Routes directly past `clarify`, evaluates 44 deduplicated postings (36 relevant, High volume confidence), extracts salary ranges from job descriptions where structured fields are null, and computes a `$208,750 USD` median (`$192,407–$233,125` IQR, Medium pay confidence).
- **Ambiguous run ([`02_ambiguous_engineer_texas`](./samples/02_ambiguous_engineer_texas/)):** Interrupts at `clarify` to ask 3 scoping questions (discipline, Texas metro vs. statewide, seniority/work mode), resumes into `Austin, TX` / `Senior; Hybrid`, filters 39 postings to 17 relevant matches, records the full HITL Q&A audit trail in `Run Notes`, and reports honest Low pay confidence (`n=3` disclosed salaries).

Regenerate these fixtures anytime via:
```bash
python scripts/generate_samples.py
```

## Testing & offline eval suite

All unit tests and deterministic evaluations run completely offline with zero LLM or JSearch API calls. For more details on what these deterministic evals are, refer to the writeup or [`tests/test_evals.py`](./tests/test_evals.py).

```bash
# Backend unit tests + deterministic offline evals (52 passed, 4 skipped by default)
pytest -v

# Frontend TypeScript check & production bundle
cd web && npx tsc --noEmit && npm run build
```

What is covered:
- **Unit & API tests (`tests/test_agent.py`):** Node routing, HITL interrupt/resume contracts, search broadening guards, description salary extraction fallback, null-country currency inference, FastAPI endpoints, SSE streaming, and opaque-ID compaction.
- **Deterministic evals (`tests/test_evals.py`):**
  - **Sample grounding & markdown parity:** Validates saved runs under `samples/` (`01_clear_senior_backend_nyc`, `02_ambiguous_engineer_texas`) for schema integrity, claim `evidence_count <= relevant_count`, deterministic confidence matching (`pay` vs. `volume`), 2–3 sentence summary formatting, traceable skill/channel/benefit recommendations, and HITL Q&A audit trails.
  - **Scale & `Send()` fan-out (>200 postings):** Feeds 250 raw postings (with exact-ID and tuple duplicates) and verifies deduplication to 235 postings, `Send("analyze_batch", ...)` chunking (`23 × 10 + 5`), and confidence/evidence clamping.
  - **Compensation, normalisation & zero-result regressions:** Exercises mixed annual/monthly/weekly/daily/hourly periods, multi-currency FX conversion, Tukey outlier filtering, skill canonicalization (`Power BI`/`powerbi`, `Node.js`/`nodejs`), and 2× broaden retry exhaustion on empty responses.
- **Opt-in live prompt-routing evals:** Re-enable the 4 live `intake` routing checks against your configured LLM endpoint with:
  ```bash
  RUN_LIVE_EVALS=1 pytest -v tests/test_evals.py -k live_intake
  ```

## Known limitations
Some of the known limitations for vedette are listed below. For deeper rationale and architectural tradeoffs behind these design choices, refer to the writeup and [`DECISION_LOG.md`](./DECISION_LOG.md).

- **Binary relevance filtering (`relevant: bool`) variance:** `PostingAnalysis` currently emits a single binary boolean without sub-criteria or rationale, causing run-to-run variance on borderline titles across identical postings (e.g., `25` vs. `36` kept out of `44` cached NYC listings). I can replace this with a 4-point structured rubric (`role`, `seniority`, `work_mode`, `location`) plus a one-line `exclusion_reason` so thresholds are tunable in Python and inspectable in the UI. This would be a high signal addition to the project.
- **Ephemeral in-memory persistence & unauthenticated `user_id`:** `build_graph()` uses LangGraph's `InMemorySaver` and `InMemoryStore`. Active HITL sessions, preference memory, and `?run=<thread_id>` permalinks reset whenever FastAPI restarts, and the API must run with `--workers 1` so `/resume` and `?run=` hit the same process state. We can back both with Postgres/SQLite and derive `user_id` from JWT claims.
- **Auto-broadening inspects raw fetch count, not post-filter relevance:** `route_after_fetch` widens queries (up to 2 retries) only when fewer than `15` raw deduplicated postings are returned. If JSearch returns `≥ 15` postings that later filter down to `0–3` matches (for instance, a narrow HITL clarification), vedette reports `Low` confidence instead of re-querying.
- **Salary disclosure gaps & conservative text fallback:** Job boards frequently omit pay (~15–25% disclosure in typical runs). When structured salary fields are null, `_extract_salary_from_text` extracts explicit base salary *ranges* from descriptions while rejecting funding, equity, or stipend numbers; single-point pay figures or unusual formats are skipped rather than guessed.
- **Demand-side aggregator snapshot (no candidate supply telemetry):** JSearch reflects public employer demand (openings, channels, advertised skills) rather than active candidate supply or ATS funnel conversion, and aggregators occasionally leave `job_country` null on `"Anywhere"` remote listings (inferred when matching the planned country, skipped if currency cannot be verified).
- **LLM burst pacing vs. 1-concurrent providers:** `analyze_batch` fans out chunks of `10` postings via `Send()`, capped at `max_concurrency=2` in `src/api/app.py` with a `0.85s` start-time gate rather than a strict completion semaphore. Providers capped at `1` concurrent request can hit transient HTTP `429`s, mitigated via backoff and `LLM_FALLBACK_MODEL`.
- **External FX lookup:** Cross-currency normalisation calls `open.er-api.com` at synthesis time; if unreachable, non-target currencies without live rates are skipped and flagged in `Run Notes`.

