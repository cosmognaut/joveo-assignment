#!/usr/bin/env python
"""Interactive CLI for the Talent Market Scout Agent."""
from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path
from typing import Any, get_args

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from langgraph.types import Command  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from agent.graph import build_graph  # noqa: E402
from agent.markdown import build_brief_json, render_markdown  # noqa: E402
from agent.schemas import ComputedStats, MarketBrief, WorkMode  # noqa: E402

_VALID_WORK_MODES = frozenset(get_args(getattr(WorkMode, "__value__", WorkMode)))


def _dump(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump()
    if isinstance(value, list):
        return [_dump(item) for item in value]
    if isinstance(value, dict):
        return {k: _dump(v) for k, v in value.items()}
    return value


def _prompt_work_mode() -> WorkMode:
    raw = input("Work mode [remote/hybrid/onsite/any] (blank=unspecified) > ").strip().lower()
    if not raw:
        return "unspecified"
    if raw in _VALID_WORK_MODES:
        return raw  # type: ignore[return-value]
    print(f"  Unknown work mode '{raw}'; using 'unspecified'.")
    return "unspecified"


def _prompt_answers(payload: dict) -> dict:
    print("\nClarification needed:")
    answers = []
    for question in payload.get("questions", []):
        answer = input(f"  {question}\n  > ").strip()
        answers.append({"question": question, "answer": answer})
    return {"answers": answers}


def _prompt_plan(payload: dict) -> dict:
    plan = dict(payload.get("plan", {}))
    print("\nProposed search plan:")
    print(json.dumps(plan, indent=2))
    decision = input("Approve plan? [Y/edit] > ").strip().lower()
    if decision.startswith("e"):
        patch = dict(plan)
        title = input("Override title variants (comma separated, blank=keep) > ").strip()
        if title:
            patch["title_variants"] = [t.strip() for t in title.split(",") if t.strip()]
        location = input("Override location_query (blank=keep) > ").strip()
        if location:
            patch["location_query"] = location
        return {"plan": patch}
    return {"plan": plan}


def _interrupt_of(snapshot) -> dict | None:
    if snapshot is None or not snapshot.next:
        return None
    interrupts = snapshot.interrupts
    if not interrupts:
        for task in snapshot.tasks or []:
            if task.interrupts:
                interrupts = task.interrupts
                break
    if not interrupts:
        return None
    return _dump(getattr(interrupts[0], "value", interrupts[0]))


def _stream(graph, current_input, config) -> None:
    last = time.perf_counter()
    for chunk in graph.stream(current_input, config=config):
        for node in chunk:
            if node == "__interrupt__":
                continue
            now = time.perf_counter()
            print(f"[{node}] {now - last:.1f}s")
            last = now


def run() -> None:
    role = input("Target role > ").strip()
    location = input("Location > ").strip()
    seniority = input("Seniority (blank=unspecified) > ").strip()
    work_mode = _prompt_work_mode()
    currency = input("Preferred currency (blank=default) > ").strip().upper() or None
    approval = input("Require plan approval? [y/N] > ").strip().lower().startswith("y")

    graph = build_graph()
    thread_id = uuid.uuid4().hex
    config = {"configurable": {"thread_id": thread_id}, "max_concurrency": 5}
    current_input: Any = {
        "user_id": "cli",
        "role": role,
        "location": location,
        "seniority": seniority,
        "work_mode": work_mode,
        "preferred_currency": currency,
        "require_plan_approval": approval,
    }

    while True:
        _stream(graph, current_input, config)
        snapshot = graph.get_state(config)
        payload = _interrupt_of(snapshot)
        if not payload:
            break
        if payload.get("type") == "clarification":
            current_input = Command(resume=_prompt_answers(payload))
        elif payload.get("type") == "plan_approval":
            current_input = Command(resume=_prompt_plan(payload))
        else:
            current_input = Command(resume=[])

    values = graph.get_state(config).values
    raw_brief = values.get("market_brief")
    raw_stats = values.get("computed_stats")
    brief = (
        raw_brief
        if isinstance(raw_brief, MarketBrief)
        else MarketBrief.model_validate(raw_brief)
        if isinstance(raw_brief, dict)
        else None
    )
    stats = (
        raw_stats
        if isinstance(raw_stats, ComputedStats)
        else ComputedStats.model_validate(raw_stats)
        if isinstance(raw_stats, dict)
        else None
    )
    run_notes = list(dict.fromkeys(values.get("run_notes") or []))

    if brief is None:
        print("\nRun ended without generating a market brief.")
        return

    brief_json = build_brief_json(brief, stats, run_notes)
    markdown = render_markdown(brief, stats, run_notes)
    print("\n" + markdown)

    out_dir = Path("outputs")
    out_dir.mkdir(exist_ok=True)
    (out_dir / f"brief_{thread_id}.json").write_text(
        json.dumps(
            {
                "brief": brief_json,
                "stats": stats.model_dump() if stats is not None else None,
            },
            indent=2,
            default=str,
        )
    )
    (out_dir / f"brief_{thread_id}.md").write_text(markdown)
    print(f"\nSaved outputs to {out_dir}/brief_{thread_id}.json and .md")


if __name__ == "__main__":
    run()
