"""把策略 JSON 编译成 hscredit Rule 可用的 pandas eval 表达式。

结构化 JSON 是可执行准绳；人工备注 comment 不参与编译。
执行语义：规则按文档顺序先命中先生效；未命中任何规则时默认通过
（与无规则全通过基准一致）。pass / limit / pricing 视为自动通过，
reject 为拒绝，manual 为转人工（不计入自动通过率）。

编译得到的 compiled_expression 表示「自动通过」，用于精确重放。
编译失败时返回结构化错误，不进入回测。
"""

from __future__ import annotations

from typing import Any

from credit_strategy_agent.strategy.schema import (
    Condition,
    ConditionOperator,
    StrategyDocument,
    StrategyRule,
    TreatmentType,
)
from credit_strategy_agent.tools.contracts import CompileResult
from credit_strategy_agent.tools.errors import ToolError

THROUGH_TREATMENTS = {TreatmentType.PASS, TreatmentType.LIMIT, TreatmentType.PRICING}


def quote_field(name: str) -> str:
    if not name or not str(name).strip():
        raise ToolError("COMPILE_FAILED", "条件字段名不能为空。")
    if "`" in name or "\n" in name:
        raise ToolError("COMPILE_FAILED", "字段名包含非法字符。", details={"field": name})
    return f"`{name}`"


def _literal(value: Any) -> str:
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return repr(value)
    if isinstance(value, str):
        return repr(value)
    raise ToolError("COMPILE_FAILED", "条件取值类型不受支持。", details={"value_type": type(value).__name__})


def compile_condition(condition: Condition) -> str:
    field = quote_field(condition.field)
    op = condition.operator
    if op is ConditionOperator.IS_NULL:
        return f"{field}.isna()"
    if op is ConditionOperator.IS_NOT_NULL:
        return f"{field}.notna()"
    if op is ConditionOperator.IN:
        if not isinstance(condition.value, (list, tuple)) or len(condition.value) == 0:
            raise ToolError("COMPILE_FAILED", "in 条件的取值必须是非空列表。", details={"field": condition.field})
        items = ", ".join(_literal(item) for item in condition.value)
        return f"{field} in [{items}]"
    if op is ConditionOperator.NOT_IN:
        if not isinstance(condition.value, (list, tuple)) or len(condition.value) == 0:
            raise ToolError("COMPILE_FAILED", "not_in 条件的取值必须是非空列表。", details={"field": condition.field})
        items = ", ".join(_literal(item) for item in condition.value)
        return f"{field} not in [{items}]"
    if op is ConditionOperator.BETWEEN:
        if not isinstance(condition.value, (list, tuple)) or len(condition.value) != 2:
            raise ToolError(
                "COMPILE_FAILED",
                "between 条件的取值必须是长度为 2 的列表 [下限, 上限]。",
                details={"field": condition.field},
            )
        low, high = condition.value
        return f"({field} >= {_literal(low)}) & ({field} <= {_literal(high)})"
    if condition.value is None:
        raise ToolError("COMPILE_FAILED", f"运算符 {op.value} 需要提供取值。", details={"field": condition.field})
    symbols = {
        ConditionOperator.EQ: "==",
        ConditionOperator.NE: "!=",
        ConditionOperator.GT: ">",
        ConditionOperator.GTE: ">=",
        ConditionOperator.LT: "<",
        ConditionOperator.LTE: "<=",
    }
    return f"{field} {symbols[op]} {_literal(condition.value)}"


def compile_rule_condition(rule: StrategyRule) -> str:
    if not rule.conditions:
        return "True"
    parts = [f"({compile_condition(item)})" for item in rule.conditions]
    joiner = " & " if rule.match == "all" else " | "
    expr = joiner.join(parts)
    return expr if len(parts) == 1 else f"({expr})"


def _or_join(parts: list[str]) -> str | None:
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    return " | ".join(f"({item})" for item in parts)


def _and_not(base: str, extra: str) -> str:
    return f"({base}) & (~({extra}))" if extra else base


def compile_document(strategy: StrategyDocument) -> tuple[str, str | None, str | None]:
    """返回 (自动通过表达式, 拒绝表达式, 转人工表达式)。"""
    if not strategy.rules:
        return "True", None, None

    already_hit = "False"
    reject_parts: list[str] = []
    manual_parts: list[str] = []
    for rule in strategy.rules:
        condition = compile_rule_condition(rule)
        first_hit = condition if already_hit == "False" else f"(~({already_hit})) & ({condition})"
        if rule.treatment.type is TreatmentType.REJECT:
            reject_parts.append(first_hit)
        elif rule.treatment.type is TreatmentType.MANUAL:
            manual_parts.append(first_hit)
        already_hit = condition if already_hit == "False" else f"({already_hit}) | ({condition})"

    reject_expr = _or_join(reject_parts)
    manual_expr = _or_join(manual_parts)
    blocked = _or_join([part for part in (reject_expr, manual_expr) if part])
    through_expr = f"~({blocked})" if blocked else "True"
    return through_expr, reject_expr, manual_expr


def _validate_with_hscredit(expression: str) -> list[str]:
    """用官方 Rule / get_columns_from_query 校验表达式，不在此执行回测。"""
    try:
        from hscredit.core.rules import Rule, get_columns_from_query
    except ImportError as exc:
        raise ToolError(
            "HSCREDIT_UNAVAILABLE",
            "未安装 hscredit，无法校验编译结果。请先安装 .[hscredit]。",
        ) from exc

    try:
        Rule(expression, name="compiled_through", n_jobs=1)
        columns = list(get_columns_from_query(expression)) if expression != "True" else []
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError(
            "COMPILE_FAILED",
            "编译结果无法作为 hscredit Rule 表达式使用。",
            details={"reason": type(exc).__name__},
        ) from exc
    return columns


def compile_strategy(strategy: StrategyDocument) -> CompileResult:
    """编译策略文档。失败时 ok=False，调用方不得据此进入回测。"""
    try:
        through_expr, reject_expr, manual_expr = compile_document(strategy)
        columns = _validate_with_hscredit(through_expr)
        if reject_expr:
            _validate_with_hscredit(reject_expr)
        if manual_expr:
            _validate_with_hscredit(manual_expr)
    except ToolError as exc:
        return CompileResult(ok=False, error_code=exc.code, message=exc.message, strategy_name=strategy.name)
    return CompileResult(
        ok=True,
        compiled_expression=through_expr,
        reject_expression=reject_expr,
        manual_expression=manual_expr,
        referenced_columns=sorted(set(columns)),
        strategy_name=strategy.name,
    )
