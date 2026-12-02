"""模型可调用的工具注册与分发。

只暴露回测与策略库只读查询。保存新版本、切换基准不得注册给模型。
工具结果必须是汇总结构，不得夹带贷款明细行。回测失败不改走临时 SQL。
"""

from __future__ import annotations

import uuid
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from credit_strategy_agent.db.session import SessionLocal
from credit_strategy_agent.strategy.repository import (
    get_strategy,
    list_strategies,
    serialize_strategy,
)
from credit_strategy_agent.tools.contracts import (
    BacktestRequest,
    CompareRequest,
    CompileRequest,
    ProposeRequest,
)
from credit_strategy_agent.tools.errors import ToolError
from credit_strategy_agent.tools.hscredit_backtest import (
    compare_strategies,
    compile_strategy,
    list_datasets,
    propose_candidates,
    run_backtest,
)

_LOAN_ID_KEYS = {"放款编码", "用户编码"}


def _json_schema(model: type[BaseModel] | None) -> dict[str, Any]:
    if model is None:
        return {"type": "object", "properties": {}, "additionalProperties": False}
    schema = model.model_json_schema()
    schema.pop("title", None)
    return schema


def _tool(name: str, description: str, model: type[BaseModel] | None = None) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": _json_schema(model),
        },
    }


TOOL_SPECS: list[dict[str, Any]] = [
    _tool("list_datasets", "列出可用于回测的母集。返回名称、样本量与字段说明，不含逐笔贷款数据。"),
    _tool(
        "compile_strategy",
        "把策略 JSON 编译为 hscredit 表达式。编译失败时不要据此回测。",
        CompileRequest,
    ),
    _tool(
        "run_backtest",
        "在指定母集上回测一条策略，或跑无规则全通过基准。返回通过率、坏账率等汇总指标（0–1）。",
        BacktestRequest,
    ),
    _tool(
        "compare_strategies",
        "在同一母集、同一标签口径下对比基准与候选，直接给出增减幅。不要自己把两次回测结果相减。",
        CompareRequest,
    ),
    _tool(
        "propose_candidates",
        "在明确单位的约束下搜索候选规则并逐条回测。坏账率上限是硬约束。「收紧 5%」若未说明是百分点还是相对变化将被拒绝。",
        ProposeRequest,
    ),
    _tool("list_strategies", "只读列出策略库中已落库的策略对象与版本摘要，不含未确认候选。"),
    _tool(
        "get_strategy",
        "只读读取一个已落库策略及其版本（含规则 JSON）。",
    ),
]
# get_strategy 参数需手写，避免引入仅用于此的请求模型依赖顺序问题
TOOL_SPECS[-1]["function"]["parameters"] = {
    "type": "object",
    "properties": {"strategy_id": {"type": "string", "description": "策略 UUID"}},
    "required": ["strategy_id"],
    "additionalProperties": False,
}


def _dump(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, list):
        return [_dump(item) for item in value]
    return value


def _assert_no_loan_rows(payload: Any) -> None:
    if isinstance(payload, dict):
        if set(payload.keys()) & _LOAN_ID_KEYS:
            raise ToolError("TOOL_OUTPUT_SANITIZED", "工具结果中不得包含贷款明细标识，已中止回传。")
        for item in payload.values():
            _assert_no_loan_rows(item)
    elif isinstance(payload, list):
        for item in payload:
            _assert_no_loan_rows(item)


def _call_list_strategies(_arguments: dict[str, Any]) -> list[dict[str, Any]]:
    session = SessionLocal()
    try:
        items = list_strategies(session)
        return [serialize_strategy(item, include_rules=False) for item in items]
    finally:
        session.close()


def _call_get_strategy(arguments: dict[str, Any]) -> dict[str, Any]:
    raw_id = arguments.get("strategy_id")
    if not raw_id:
        raise ToolError("INVALID_REQUEST", "get_strategy 需要 strategy_id。")
    try:
        strategy_id = uuid.UUID(str(raw_id))
    except ValueError as exc:
        raise ToolError("INVALID_REQUEST", "strategy_id 不是合法 UUID。") from exc
    session = SessionLocal()
    try:
        strategy = get_strategy(session, strategy_id)
        if strategy is None:
            raise ToolError("NOT_FOUND", "策略库中没有这个策略。", details={"strategy_id": str(strategy_id)})
        return serialize_strategy(strategy, include_rules=True)
    finally:
        session.close()


def _call_compile(arguments: dict[str, Any]) -> Any:
    request = CompileRequest.model_validate(arguments)
    return compile_strategy(request.strategy)


def _call_backtest(arguments: dict[str, Any]) -> Any:
    request = BacktestRequest.model_validate(arguments)
    return run_backtest(
        dataset_id=request.dataset_id,
        strategy=request.strategy,
        all_pass=request.all_pass,
        label=request.label,
        score_field=request.score_field,
    )


def _call_compare(arguments: dict[str, Any]) -> Any:
    request = CompareRequest.model_validate(arguments)
    return compare_strategies(
        dataset_id=request.dataset_id,
        baseline=request.baseline,
        candidates=request.candidates,
        label=request.label,
        score_field=request.score_field,
    )


def _call_propose(arguments: dict[str, Any]) -> Any:
    request = ProposeRequest.model_validate(arguments)
    return propose_candidates(
        dataset_id=request.dataset_id,
        baseline=request.baseline,
        constraints=request.constraints,
        search_features=request.search_features,
        label=request.label,
        max_candidates=request.max_candidates,
    )


_HANDLERS: dict[str, Callable[[dict[str, Any]], Any]] = {
    "list_datasets": lambda _args: list_datasets(),
    "compile_strategy": _call_compile,
    "run_backtest": _call_backtest,
    "compare_strategies": _call_compare,
    "propose_candidates": _call_propose,
    "list_strategies": _call_list_strategies,
    "get_strategy": _call_get_strategy,
}


def dispatch_tool(name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
    """执行一个模型点名的工具，返回可 JSON 化的汇总结果。"""
    handler = _HANDLERS.get(name)
    if handler is None:
        return ToolError(
            "UNKNOWN_TOOL",
            f"模型调用了未注册的工具 {name}。保存与切换基准不能由模型自行执行。",
        ).to_dict()
    try:
        result = handler(arguments or {})
        payload = _dump(result)
        if isinstance(payload, dict) and "ok" not in payload:
            # 成功的列表或对象补上 ok，便于办理循环识别
            if not isinstance(payload, list):
                payload = {"ok": True, **payload} if isinstance(payload, dict) else payload
        if isinstance(payload, list):
            payload = {"ok": True, "items": payload}
        _assert_no_loan_rows(payload)
        return payload
    except ValidationError as exc:
        return ToolError("INVALID_REQUEST", "工具参数未通过校验。", details={"errors": exc.errors()}).to_dict()
    except ToolError as exc:
        return exc.to_dict()
