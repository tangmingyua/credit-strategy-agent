"""一次办理的内存状态。未确认候选只存在于此，不入库。

v1 为单 Agent，每个 session 同时只跑一次办理。进程内存储即可，不引入外部队列。
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from credit_strategy_agent.harness.errors import HarnessError


@dataclass
class PendingCandidate:
    id: str
    strategy: dict[str, Any]
    compiled_expression: str | None = None
    comment: str | None = None
    source_tool: str | None = None


@dataclass
class SessionState:
    id: str
    status: str = "created"
    messages: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    pending_candidates: dict[str, PendingCandidate] = field(default_factory=dict)
    assistant_text: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def snapshot(self) -> dict[str, Any]:
        return {
            "session_id": self.id,
            "status": self.status,
            "assistant_text": self.assistant_text,
            "events": list(self.events),
            "pending_candidates": [
                {
                    "id": item.id,
                    "strategy": item.strategy,
                    "compiled_expression": item.compiled_expression,
                    "comment": item.comment,
                    "source_tool": item.source_tool,
                }
                for item in self.pending_candidates.values()
            ],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class SessionStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, SessionState] = {}

    def create(self) -> SessionState:
        state = SessionState(id=str(uuid4()))
        with self._lock:
            self._sessions[state.id] = state
        return state

    def get(self, session_id: str) -> SessionState:
        with self._lock:
            state = self._sessions.get(session_id)
        if state is None:
            raise HarnessError("SESSION_NOT_FOUND", "找不到该次办理。", details={"session_id": session_id})
        return state


# 进程内默认仓库；测试可另建实例注入
default_store = SessionStore()
