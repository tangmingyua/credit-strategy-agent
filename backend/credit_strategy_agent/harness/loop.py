"""自建的单 Agent 办理循环。

术语：
- 一次模型调用：向模型发一次请求（文本或工具调用）
- 一轮：模型请求工具 → 我们执行 → 把结果回给模型
- 一次循环：重复若干轮，直到模型不再调工具或达到轮数上限
- 一次办理：从接受分析师问题到得出结论，或在澄清 / 确认 / 失败处停下
- 确认后保存等不调用模型的动作，是办理中的一步，不是一轮

本模块是编排者，不口算通过率或坏账率。不得依赖或导入 Pi。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from credit_strategy_agent.harness.errors import HarnessError
from credit_strategy_agent.harness.events import (
    ASSISTANT_MESSAGE,
    CLARIFICATION_NEEDED,
    COMPARISON_READY,
    MODEL_CALL_FINISHED,
    MODEL_CALL_STARTED,
    ROUND_CAP_REACHED,
    SESSION_COMPLETED,
    SESSION_FAILED,
    SESSION_STARTED,
    TOOL_FINISHED,
    TOOL_STARTED,
    USER_MESSAGE,
    WAITING_FOR_CONFIRM,
    make_event,
)
from credit_strategy_agent.harness.model_client import ModelClient, OpenAICompatibleClient
from credit_strategy_agent.harness.prompts import SYSTEM_PROMPT
from credit_strategy_agent.harness.session_store import (
    PendingCandidate,
    SessionState,
    SessionStore,
    default_store,
)
from credit_strategy_agent.harness.tool_dispatch import TOOL_SPECS, dispatch_tool

DEFAULT_MAX_ROUNDS = 8
EventCallback = Callable[[dict[str, Any]], None]


def _touch(session: SessionState) -> None:
    session.updated_at = datetime.now(timezone.utc).isoformat()


def _emit(session: SessionState, event: dict[str, Any], on_event: EventCallback | None) -> dict[str, Any]:
    # 前端以 POST SSE 消费过程事件；浏览器 EventSource 不能发 POST，因此会话 id 必须写进事件载荷。
    if "session_id" not in event:
        event["session_id"] = session.id
    session.events.append(event)
    _touch(session)
    if on_event is not None:
        on_event(event)
    return event


def _remember_candidates(session: SessionState, tool_name: str, arguments: dict[str, Any], result: dict[str, Any]) -> None:
    """把本次办理中出现的策略候选记在内存里，未确认不入库。"""
    if result.get("ok") is False:
        return
    if tool_name == "compile_strategy" and result.get("ok"):
        strategy = arguments.get("strategy")
        if isinstance(strategy, dict):
            candidate_id = str(strategy.get("name") or "compiled")
            session.pending_candidates[candidate_id] = PendingCandidate(
                id=candidate_id,
                strategy=strategy,
                compiled_expression=result.get("compiled_expression"),
                comment=strategy.get("comment"),
                source_tool=tool_name,
            )
        return
    if tool_name == "run_backtest" and not result.get("all_pass"):
        strategy = arguments.get("strategy")
        if isinstance(strategy, dict):
            candidate_id = str(strategy.get("name") or result.get("strategy_name") or "backtested")
            session.pending_candidates[candidate_id] = PendingCandidate(
                id=candidate_id,
                strategy=strategy,
                compiled_expression=result.get("compiled_expression"),
                comment=strategy.get("comment"),
                source_tool=tool_name,
            )
        return
    if tool_name == "propose_candidates":
        for item in result.get("candidates") or []:
            strategy = item.get("strategy") or {}
            candidate_id = str(item.get("id") or strategy.get("name") or f"proposed_{len(session.pending_candidates) + 1}")
            session.pending_candidates[candidate_id] = PendingCandidate(
                id=candidate_id,
                strategy=strategy,
                compiled_expression=item.get("compiled_expression"),
                comment=(strategy or {}).get("comment") if isinstance(strategy, dict) else None,
                source_tool=tool_name,
            )
        return
    if tool_name == "compare_strategies":
        for item in arguments.get("candidates") or []:
            strategy = item.get("strategy") if isinstance(item, dict) else None
            if not isinstance(strategy, dict):
                continue
            candidate_id = str(item.get("id") or strategy.get("name") or "compared")
            session.pending_candidates[candidate_id] = PendingCandidate(
                id=candidate_id,
                strategy=strategy,
                compiled_expression=None,
                comment=strategy.get("comment"),
                source_tool=tool_name,
            )


def _assistant_message(response: Any) -> dict[str, Any]:
    if response.raw_assistant_message:
        return dict(response.raw_assistant_message)
    message: dict[str, Any] = {"role": "assistant", "content": response.content or ""}
    if response.tool_calls:
        message["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            for call in response.tool_calls
        ]
    return message


def run_session(
    message: str | None = None,
    *,
    session_id: str | None = None,
    store: SessionStore | None = None,
    model: ModelClient | None = None,
    max_rounds: int = DEFAULT_MAX_ROUNDS,
    on_event: EventCallback | None = None,
) -> SessionState:
    """开始或继续一次办理，跑完本次循环（或在澄清 / 上限处停下）。"""
    store = store or default_store
    client = model or OpenAICompatibleClient()

    if session_id is None:
        session = store.create()
        session.messages.append({"role": "system", "content": SYSTEM_PROMPT})
        session.status = "running"
        _emit(session, make_event(SESSION_STARTED, "开始一次新的办理。"), on_event)
    else:
        session = store.get(session_id)
        session.status = "running"

    if message:
        session.messages.append({"role": "user", "content": message})
        _emit(session, make_event(USER_MESSAGE, "收到分析师消息。", content=message), on_event)

    if not any(item.get("role") == "user" for item in session.messages):
        raise HarnessError("INVALID_REQUEST", "办理需要一条分析师消息。")

    try:
        for round_no in range(1, max_rounds + 1):
            _emit(
                session,
                make_event(MODEL_CALL_STARTED, f"发起第 {round_no} 次模型调用。", round=round_no),
                on_event,
            )
            response = client.chat(session.messages, tools=TOOL_SPECS)
            _emit(
                session,
                make_event(
                    MODEL_CALL_FINISHED,
                    "模型调用结束。",
                    round=round_no,
                    has_tool_calls=bool(response.tool_calls),
                ),
                on_event,
            )
            session.messages.append(_assistant_message(response))

            if response.tool_calls:
                for call in response.tool_calls:
                    _emit(
                        session,
                        make_event(
                            TOOL_STARTED,
                            f"开始执行工具 {call.name}。",
                            tool=call.name,
                            arguments=call.arguments,
                            tool_call_id=call.id,
                            round=round_no,
                        ),
                        on_event,
                    )
                    result = dispatch_tool(call.name, call.arguments)
                    _remember_candidates(session, call.name, call.arguments or {}, result)
                    _emit(
                        session,
                        make_event(
                            TOOL_FINISHED,
                            f"工具 {call.name} 已返回。",
                            tool=call.name,
                            result=result,
                            tool_call_id=call.id,
                            round=round_no,
                        ),
                        on_event,
                    )
                    if call.name == "compare_strategies" and result.get("ok"):
                        _emit(
                            session,
                            make_event(COMPARISON_READY, "同一母集上的策略对比已就绪。", result=result),
                            on_event,
                        )
                    session.messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.id,
                            "content": json.dumps(result, ensure_ascii=False, default=str),
                        }
                    )
                    if result.get("error_code") == "AMBIGUOUS_UNIT":
                        session.status = "waiting_clarification"
                        _emit(
                            session,
                            make_event(
                                CLARIFICATION_NEEDED,
                                result.get("message")
                                or "目标单位不明确（百分点还是相对变化），已停止回测，请分析师澄清。",
                                error_code="AMBIGUOUS_UNIT",
                                tool=call.name,
                            ),
                            on_event,
                        )
                        return session
                continue

            session.assistant_text = response.content or ""
            _emit(
                session,
                make_event(ASSISTANT_MESSAGE, "模型给出了文字结论。", content=session.assistant_text),
                on_event,
            )
            if session.pending_candidates:
                session.status = "waiting_confirm"
                _emit(
                    session,
                    make_event(
                        WAITING_FOR_CONFIRM,
                        "本次办理有未确认的策略候选。保存或切换基准需分析师明确确认，系统不会自动写入。",
                        candidate_ids=list(session.pending_candidates.keys()),
                    ),
                    on_event,
                )
            else:
                session.status = "completed"
                _emit(session, make_event(SESSION_COMPLETED, "本次办理已得出结论。"), on_event)
            return session

        session.status = "round_capped"
        _emit(
            session,
            make_event(
                ROUND_CAP_REACHED,
                f"已达到单次循环的轮数上限（{max_rounds}），停止继续调用模型。",
                max_rounds=max_rounds,
            ),
            on_event,
        )
        return session
    except HarnessError as exc:
        session.status = "failed"
        _emit(
            session,
            make_event(SESSION_FAILED, exc.message, error_code=exc.code),
            on_event,
        )
        raise
    except Exception as exc:
        session.status = "failed"
        _emit(
            session,
            make_event(SESSION_FAILED, "办理过程出现未预期错误，已中止。", error_code="HARNESS_FAILED"),
            on_event,
        )
        raise HarnessError("HARNESS_FAILED", "办理过程出现未预期错误，已中止。") from exc
