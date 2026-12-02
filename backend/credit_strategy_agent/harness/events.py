"""办理过程事件。供内存记录与 SSE 推送，载荷用中文说明即可。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

# 事件类型：一次办理中的过程节点。工具执行、澄清、等待确认都不是「一轮」，
# 一轮是指「模型发起工具调用 → 我们执行并回传结果」。
SESSION_STARTED = "session_started"
USER_MESSAGE = "user_message"
MODEL_CALL_STARTED = "model_call_started"
MODEL_CALL_FINISHED = "model_call_finished"
TOOL_STARTED = "tool_started"
TOOL_FINISHED = "tool_finished"
CLARIFICATION_NEEDED = "clarification_needed"
COMPARISON_READY = "comparison_ready"
WAITING_FOR_CONFIRM = "waiting_for_confirm"
ASSISTANT_MESSAGE = "assistant_message"
ROUND_CAP_REACHED = "round_cap_reached"
SESSION_COMPLETED = "session_completed"
SESSION_FAILED = "session_failed"
VERSION_SAVED = "version_saved"
BASELINE_SWITCHED = "baseline_switched"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_event(event_type: str, message: str, **payload: Any) -> dict[str, Any]:
    event: dict[str, Any] = {
        "id": str(uuid4()),
        "type": event_type,
        "message": message,
        "ts": utc_now(),
    }
    event.update(payload)
    return event


def format_sse(event: dict[str, Any]) -> str:
    data = json.dumps(event, ensure_ascii=False, default=str)
    return f"event: {event['type']}\ndata: {data}\n\n"
