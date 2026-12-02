"""办理循环的 HTTP 入口。

- POST /harness/sessions 开始一次办理（默认跑完后返回 JSON；stream=true 则 SSE 推送过程）
- POST /harness/sessions/{id}/messages 继续本次办理
- GET  /harness/sessions/{id} 查看快照
- GET  /harness/sessions/{id}/events 以 SSE 回放已产生的过程事件
- POST /harness/sessions/{id}/confirm-save 分析师确认后追加版本
- POST /harness/sessions/{id}/confirm-baseline 分析师确认后切换基准

保存与切换基准不是模型工具，必须走确认接口。
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from credit_strategy_agent.harness.confirm import (
    ConfirmBaselineRequest,
    ConfirmSaveRequest,
    confirm_baseline,
    confirm_save,
)
from credit_strategy_agent.harness.errors import HarnessError
from credit_strategy_agent.harness.events import format_sse
from credit_strategy_agent.harness.loop import DEFAULT_MAX_ROUNDS, run_session
from credit_strategy_agent.harness.model_client import ModelClient, OpenAICompatibleClient
from credit_strategy_agent.harness.session_store import SessionStore, default_store

router = APIRouter(prefix="/harness", tags=["harness"])


class StartSessionRequest(BaseModel):
    message: str
    stream: bool = False
    max_rounds: int = Field(default=DEFAULT_MAX_ROUNDS, ge=1, le=30)


class ContinueSessionRequest(BaseModel):
    message: str
    stream: bool = False
    max_rounds: int = Field(default=DEFAULT_MAX_ROUNDS, ge=1, le=30)


def get_store() -> SessionStore:
    return default_store


def get_model_client() -> ModelClient:
    return OpenAICompatibleClient()


def _run(
    *,
    message: str,
    session_id: str | None,
    store: SessionStore,
    model: ModelClient,
    max_rounds: int,
    on_event=None,
):
    return run_session(
        message,
        session_id=session_id,
        store=store,
        model=model,
        max_rounds=max_rounds,
        on_event=on_event,
    )


def _sse_running(
    *,
    message: str,
    session_id: str | None,
    store: SessionStore,
    model: ModelClient,
    max_rounds: int,
) -> Iterator[str]:
    events: queue.Queue[dict[str, Any] | None] = queue.Queue()

    def on_event(event: dict[str, Any]) -> None:
        events.put(event)

    def worker() -> None:
        try:
            _run(
                message=message,
                session_id=session_id,
                store=store,
                model=model,
                max_rounds=max_rounds,
                on_event=on_event,
            )
        except HarnessError as exc:
            events.put({"type": "session_failed", "message": exc.message, "error_code": exc.code})
        finally:
            events.put(None)

    threading.Thread(target=worker, daemon=True).start()
    while True:
        item = events.get()
        if item is None:
            break
        yield format_sse(item)


@router.post("/sessions")
def start_session(
    body: StartSessionRequest,
    store: SessionStore = Depends(get_store),
    model: ModelClient = Depends(get_model_client),
):
    """开始一次办理。stream=true 时用 SSE 推送过程更新。"""
    if body.stream:
        return StreamingResponse(
            _sse_running(
                message=body.message,
                session_id=None,
                store=store,
                model=model,
                max_rounds=body.max_rounds,
            ),
            media_type="text/event-stream",
        )
    state = _run(
        message=body.message,
        session_id=None,
        store=store,
        model=model,
        max_rounds=body.max_rounds,
    )
    return state.snapshot()


@router.post("/sessions/{session_id}/messages")
def continue_session(
    session_id: str,
    body: ContinueSessionRequest,
    store: SessionStore = Depends(get_store),
    model: ModelClient = Depends(get_model_client),
):
    """在澄清或确认前补充分析师消息，继续本次办理。"""
    if body.stream:
        return StreamingResponse(
            _sse_running(
                message=body.message,
                session_id=session_id,
                store=store,
                model=model,
                max_rounds=body.max_rounds,
            ),
            media_type="text/event-stream",
        )
    state = _run(
        message=body.message,
        session_id=session_id,
        store=store,
        model=model,
        max_rounds=body.max_rounds,
    )
    return state.snapshot()


@router.get("/sessions/{session_id}")
def get_session(session_id: str, store: SessionStore = Depends(get_store)):
    return store.get(session_id).snapshot()


@router.get("/sessions/{session_id}/events")
def stream_session_events(
    session_id: str,
    store: SessionStore = Depends(get_store),
    last_n: int | None = Query(default=None, ge=1),
):
    """以 SSE 回放该办理已产生的过程事件。"""
    state = store.get(session_id)
    events = list(state.events)
    if last_n is not None:
        events = events[-last_n:]

    def generate() -> Iterator[str]:
        for event in events:
            yield format_sse(event)
        # 便于客户端收尾
        yield format_sse({"type": "stream_end", "message": "已回放完毕。", "id": "stream-end", "ts": ""})

    return StreamingResponse(generate(), media_type="text/event-stream")


@router.post("/sessions/{session_id}/confirm-save")
def http_confirm_save(
    session_id: str,
    body: ConfirmSaveRequest,
    store: SessionStore = Depends(get_store),
):
    """分析师确认后追加一个策略版本。不自动切换基准。"""
    return confirm_save(session_id, body, store=store)


@router.post("/sessions/{session_id}/confirm-baseline")
def http_confirm_baseline(
    session_id: str,
    body: ConfirmBaselineRequest,
    store: SessionStore = Depends(get_store),
):
    """分析师确认后切换基准版本。"""
    return confirm_baseline(session_id, body, store=store)
