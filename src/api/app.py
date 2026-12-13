from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field, field_validator

from agent.graph import build_graph
from agent.markdown import build_brief_json, render_markdown
from agent.schemas import ComputedStats, MarketBrief, WorkMode

app = FastAPI(title="Talent Market Scout Agent")
logger = logging.getLogger(__name__)
_graph = build_graph()
_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.Lock] = {}

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _thread_lock(thread_id: str) -> threading.Lock:
    with _LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(thread_id)
        if lock is None:
            lock = threading.Lock()
            _THREAD_LOCKS[thread_id] = lock
        return lock

_origins = [o.strip() for o in (os.getenv("CORS_ORIGINS") or "*").split(",") if o.strip()]
_allow_origins = _origins or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allow_origins,
    allow_credentials="*" not in _allow_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


class RunRequest(BaseModel):
    role: str
    location: str
    seniority: str = ""
    work_mode: WorkMode = "unspecified"
    preferred_currency: str | None = None
    require_plan_approval: bool = False
    demo_cache_key: str | None = None
    user_id: str = "default"

    @field_validator("seniority", mode="before")
    @classmethod
    def _coerce_seniority(cls, v: Any) -> str:
        return "" if v is None else str(v)

    @field_validator("work_mode", mode="before")
    @classmethod
    def _coerce_work_mode(cls, v: Any) -> Any:
        return "unspecified" if v is None or v == "" else v


class ResumeRequest(BaseModel):
    resume: Any = Field(default=None, description="Payload passed to Command(resume=...)")


def _dump(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump()
    if isinstance(value, list):
        return [_dump(item) for item in value]
    if isinstance(value, dict):
        return {k: _dump(v) for k, v in value.items()}
    return value


def _json_default(obj: Any) -> Any:
    if isinstance(obj, BaseModel):
        return obj.model_dump()
    return str(obj)


def _snapshot_interrupt(snapshot) -> dict | None:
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


def _brief_and_stats(values: dict) -> tuple[dict | None, str | None, dict | None]:
    raw_brief = values.get("market_brief")
    raw_stats = values.get("computed_stats")
    stats_model = (
        raw_stats
        if isinstance(raw_stats, ComputedStats)
        else ComputedStats.model_validate(raw_stats)
        if isinstance(raw_stats, dict)
        else None
    )
    brief_model = (
        raw_brief
        if isinstance(raw_brief, MarketBrief)
        else MarketBrief.model_validate(raw_brief)
        if isinstance(raw_brief, dict)
        else None
    )
    run_notes = list(dict.fromkeys(values.get("run_notes") or []))
    brief_json = (
        build_brief_json(brief_model, stats_model, run_notes)
        if brief_model is not None
        else None
    )
    brief_markdown = (
        render_markdown(brief_model, stats_model, run_notes)
        if brief_model is not None
        else None
    )
    stats_json = stats_model.model_dump() if stats_model is not None else None
    return brief_json, brief_markdown, stats_json


def _shape_completed(thread_id: str, values: dict, trace: list[str]) -> dict:
    brief_json, brief_markdown, stats_json = _brief_and_stats(values)
    return {
        "thread_id": thread_id,
        "status": "completed",
        "brief_json": brief_json,
        "brief_markdown": brief_markdown,
        "computed_stats": stats_json,
        "trace": trace,
    }


def _final_payload(thread_id: str, values: dict, snapshot, trace: list[str]) -> dict:
    payload = _snapshot_interrupt(snapshot)
    if payload is not None:
        return {"thread_id": thread_id, "status": "interrupted", "interrupt": payload, "trace": trace}
    return _shape_completed(thread_id, values, trace)


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}, "max_concurrency": 2}


def _resume_cmd(resume: Any) -> Command:
    # LangGraph raises on None and treats {} as an empty interrupt-ID map, so coerce both to [].
    return Command(resume=[] if resume is None or resume == {} else resume)


def _drive(inputs, config) -> tuple[dict, list[str]]:
    trace: list[str] = []
    thread_id = str(config.get("configurable", {}).get("thread_id") or "")
    with _thread_lock(thread_id):
        for chunk in _graph.stream(inputs, config=config):
            for node in chunk:
                if node == "__interrupt__":
                    continue
                trace.append(node)
        snapshot = _graph.get_state(config)
    return (snapshot.values if snapshot is not None else {}), trace


def _sse(inputs, thread_id: str):
    cfg = _config(thread_id)
    trace: list[str] = []
    try:
        with _thread_lock(thread_id):
            for chunk in _graph.stream(inputs, config=cfg):
                for node in chunk:
                    if node == "__interrupt__":
                        continue
                    trace.append(node)
                    yield f"data: {json.dumps({'event': 'node', 'node': node})}\n\n"
            snapshot = _graph.get_state(cfg)
            values = snapshot.values if snapshot is not None else {}
        yield f"data: {json.dumps(_final_payload(thread_id, values, snapshot, trace), default=_json_default)}\n\n"
    except Exception as exc:  # noqa: BLE001
        logger.exception("SSE stream failed for thread %s", thread_id)
        yield f"data: {json.dumps({'thread_id': thread_id, 'status': 'error', 'error': str(exc)})}\n\n"


@app.post("/runs")
def create_run(request: RunRequest) -> dict:
    thread_id = uuid.uuid4().hex
    values, trace = _drive(request.model_dump(), _config(thread_id))
    snapshot = _graph.get_state(_config(thread_id))
    return _final_payload(thread_id, values, snapshot, trace)


@app.post("/runs/stream")
def stream_run(request: RunRequest) -> StreamingResponse:
    thread_id = uuid.uuid4().hex
    return StreamingResponse(
        _sse(request.model_dump(), thread_id),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@app.post("/runs/{thread_id}/resume")
def resume_run(thread_id: str, request: ResumeRequest) -> dict:
    snapshot = _graph.get_state(_config(thread_id))
    if snapshot is None or not snapshot.values:
        raise HTTPException(status_code=404, detail="run not found")
    values, trace = _drive(_resume_cmd(request.resume), _config(thread_id))
    return _final_payload(thread_id, values, _graph.get_state(_config(thread_id)), trace)


@app.post("/runs/{thread_id}/resume/stream")
def resume_stream(thread_id: str, request: ResumeRequest) -> StreamingResponse:
    snapshot = _graph.get_state(_config(thread_id))
    if snapshot is None or not snapshot.values:
        raise HTTPException(status_code=404, detail="run not found")
    return StreamingResponse(
        _sse(_resume_cmd(request.resume), thread_id),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@app.get("/runs/{thread_id}")
def get_run(thread_id: str) -> dict:
    snapshot = _graph.get_state(_config(thread_id))
    if snapshot is None or not snapshot.values:
        raise HTTPException(status_code=404, detail="run not found")
    values = snapshot.values
    intr = _snapshot_interrupt(snapshot)
    brief_json, brief_markdown, stats_json = _brief_and_stats(values)
    return {
        "thread_id": thread_id,
        "status": "interrupted" if intr is not None else "completed",
        "interrupt": intr,
        "next": list(snapshot.next),
        "brief_json": brief_json,
        "brief_markdown": brief_markdown,
        "computed_stats": stats_json,
        "postings": _dump(values.get("postings", [])),
        "api_warnings": values.get("api_warnings", []),
        "run_notes": list(dict.fromkeys(values.get("run_notes") or [])),
    }
