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


> **Note**: Declaration for generative AI use - [@nooroid](https://github.com/nooroid) is the alias I have given to my personal autonomus coding agent running inside pi. It authored the commits; I reviewed, tested, and corrected every change. An ADR for the project can be found in `DECISION_LOG.md`.


## Table of contents
1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Quick start](#quick-start)
4. [Built with](#built-with)
5. [Known limitations](#known-limitations)

## Overview
vedette (old fr. "scout") is a LangGraph-based hiring market research agent built for Customer Success Managers and recruiting teams. Given a role brief, it clarifies ambiguous scope via human-in-the-loop (`interrupt()`), gathers and deduplicates live job postings, computes compensation and market statistics deterministically in Python, and synthesizes a grounded, client-ready brief with explicit confidence tiers and provenance.

The core problem CSMs face with clients is ambiguity in what their really want, and vedette solves that by using real-world data that acts as an intelligent reference for the client to set their expectations against. It thus provides a way for CSMs to just hand over vedette-generated briefs to their clients.

## Architecture

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
        __start__([<p>__start__</p>]):::first
        intake(intake)
        clarify(clarify)
        plan_search(plan_search)
        approve_plan(approve_plan)
        fetch_postings(fetch_postings)
        broaden_search(broaden_search)
        analyze_batch(analyze_batch)
        aggregate_and_brief(aggregate_and_brief)
        __end__([<p>__end__</p>]):::last
        __start__ --> intake;
        analyze_batch --> aggregate_and_brief;
        approve_plan --> fetch_postings;
        broaden_search --> fetch_postings;
        clarify --> plan_search;
        fetch_postings -.-> aggregate_and_brief;
        fetch_postings -.-> analyze_batch;
        fetch_postings -.-> broaden_search;
        intake -.-> clarify;
        intake -.-> plan_search;
        plan_search -.-> approve_plan;
        plan_search -.-> fetch_postings;
        aggregate_and_brief --> __end__;
        classDef default fill:#f2f0ff,line-height:1.2
        classDef first fill-opacity:0
        classDef last fill:#bfb6fc
```

## Quick start
**Requirements:** Python **3.12+**, Node.js **18+** (for the web UI). Additionally, `uv` for seamless package installation. 
### 1. Configuring the environment
```bash
uv venv
source .venv/bin/activate
uv sync
cp .env.example .env      # add LLM API key + JSEARCH_API_KEY
```

### 2. Running the API
```bash
# start backend server
uvicorn src.api:app --reload --port 8000
```

### 3. Accessing the web console
```bash
cd web
npm install
npm run dev
```
