"""进程内 hscredit 回测工具（不是 MCP）。

对外五个工具：
- list_datasets
- compile_strategy
- run_backtest
- compare_strategies
- propose_candidates

数字必须来自对本母集的回测，不能由启发式或模型口算代替。
回测只读；失败时不退回临时 SQL。输出只含汇总指标，不含贷款明细行。
"""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

from credit_strategy_agent.strategy.schema import (
    Condition,
    ConditionOperator,
    RuleTreatment,
    StrategyDocument,
    StrategyRule,
    TreatmentType,
)
from credit_strategy_agent.tools.compiler import compile_strategy
from credit_strategy_agent.tools.contracts import (
    DEFAULT_DATASET_ID,
    RATE_UNIT_NOTE,
    BacktestMetrics,
    CompareResult,
    ComparisonRow,
    CompileResult,
    DatasetInfo,
    LabelSpec,
    NamedStrategy,
    PassRateChange,
    ProposedCandidate,
    ProposeConstraints,
    ProposeResult,
    RateValue,
)
from credit_strategy_agent.tools.dataset import (
    KEY_COLUMNS,
    list_available_columns,
    list_datasets as _list_datasets,
    load_projected_frame,
    resolve_dataset_id,
)
from credit_strategy_agent.tools.errors import ToolError

# 自然语言里仅写「收紧 5%」时，无法区分百分点与相对变化
_AMBIGUOUS_UNIT_RE = re.compile(
    r"(收紧|放宽|放松|提升|下降|降低|提高).{0,8}(\d+(\.\d+)?)\s*%",
)


def list_datasets() -> list[DatasetInfo]:
    return _list_datasets()


def _all_pass_document(name: str = "全通过基准") -> StrategyDocument:
    return StrategyDocument(name=name, rules=[], comment="无规则，全部自动通过。备注不可执行。")


def _resolve_strategy(strategy: StrategyDocument | None, all_pass: bool) -> StrategyDocument:
    if all_pass or strategy is None or len(strategy.rules) == 0:
        return strategy if strategy is not None and strategy.name else _all_pass_document()
    return strategy


def apply_label(frame: pd.DataFrame, label: LabelSpec) -> tuple[pd.Series, pd.Series]:
    """返回 (有效样本掩码, 坏样本掩码)。坏样本掩码在无效行上为 False。"""
    if label.overdue_field not in frame.columns:
        raise ToolError(
            "COLUMN_NOT_FOUND",
            f"标签字段 {label.overdue_field!r} 不在已加载的母集列中。",
        )
    days = frame[label.overdue_field]
    valid = days.notna() & (days >= 0)
    compare = {
        "gt": days.gt(label.threshold),
        "gte": days.ge(label.threshold),
        "lt": days.lt(label.threshold),
        "lte": days.le(label.threshold),
    }[label.operator]
    bad = valid & compare
    return valid, bad


def _predict_mask(expression: str | None, frame: pd.DataFrame) -> pd.Series:
    if not expression:
        return pd.Series(False, index=frame.index)
    if expression == "True":
        return pd.Series(True, index=frame.index)
    if expression == "False":
        return pd.Series(False, index=frame.index)
    try:
        from hscredit.core.rules import Rule
    except ImportError as exc:
        raise ToolError("HSCREDIT_UNAVAILABLE", "未安装 hscredit，无法执行规则。") from exc
    try:
        # 官方规则引擎：pandas eval 表达式，predict 返回逐行布尔命中
        hit = Rule(expression, n_jobs=1).predict(frame)
    except Exception as exc:
        raise ToolError(
            "HSCREDIT_FAILED",
            "hscredit 规则执行失败，已中止回测，不会改用临时 SQL。",
            details={"reason": type(exc).__name__},
        ) from exc
    return hit.reindex(frame.index).fillna(False).astype(bool)


def _ks(y_true: pd.Series, scores: pd.Series) -> float | None:
    usable = y_true.notna() & scores.notna()
    if int(usable.sum()) < 10 or y_true.loc[usable].nunique() < 2:
        return None
    try:
        from hscredit.core.metrics.classification import ks

        return float(ks(y_true.loc[usable], scores.loc[usable]))
    except Exception:
        return None


def _needed_columns(
    compiled: CompileResult,
    label: LabelSpec,
    score_field: str | None = None,
    extra: list[str] | None = None,
) -> list[str]:
    names = list(KEY_COLUMNS)
    names.append(label.overdue_field)
    names.extend(compiled.referenced_columns)
    if score_field:
        names.append(score_field)
    if extra:
        names.extend(extra)
    # 从通过/拒绝表达式再解析一遍，避免漏列
    try:
        from hscredit.core.rules import get_columns_from_query
    except ImportError:
        get_columns_from_query = None
    if get_columns_from_query:
        for expr in (compiled.compiled_expression, compiled.reject_expression, compiled.manual_expression):
            if expr and expr not in {"True", "False"}:
                names.extend(get_columns_from_query(expr))
    return list(dict.fromkeys(names))


def _metrics_from_masks(
    *,
    dataset_id: str,
    frame: pd.DataFrame,
    valid: pd.Series,
    bad: pd.Series,
    through: pd.Series,
    reject: pd.Series,
    manual: pd.Series,
    label: LabelSpec,
    compiled: CompileResult,
    score_field: str | None,
    all_pass: bool,
) -> BacktestMetrics:
    sample = valid.fillna(False)
    through_v = sample & through.fillna(False)
    reject_v = sample & reject.fillna(False)
    manual_v = sample & manual.fillna(False)
    sample_size = int(sample.sum())
    through_count = int(through_v.sum())
    reject_count = int(reject_v.sum())
    manual_count = int(manual_v.sum())
    if sample_size != through_count + reject_count + manual_count:
        # 先命中先生效后，三类处置应穷尽有效样本
        raise ToolError(
            "HSCREDIT_FAILED",
            "回测处置划分未覆盖全部有效样本。",
            details={
                "sample_size": sample_size,
                "through_count": through_count,
                "reject_count": reject_count,
                "manual_count": manual_count,
            },
        )
    bad_through = int((through_v & bad).sum())
    bad_sample = int((sample & bad).sum())
    ks_value = None
    if score_field:
        if score_field not in frame.columns:
            raise ToolError("COLUMN_NOT_FOUND", f"模型分字段 {score_field!r} 不存在。")
        ks_value = _ks(bad.loc[sample].astype(int), frame.loc[sample, score_field])
    return BacktestMetrics(
        dataset_id=dataset_id,
        sample_size=sample_size,
        raw_row_count=int(len(frame)),
        excluded_for_label=int(len(frame) - sample_size),
        through_count=through_count,
        reject_count=reject_count,
        manual_count=manual_count,
        pass_rate=(through_count / sample_size) if sample_size else 0.0,
        bad_count_among_through=bad_through,
        bad_rate_among_through=(bad_through / through_count) if through_count else None,
        bad_count_in_sample=bad_sample,
        bad_rate_in_sample=(bad_sample / sample_size) if sample_size else 0.0,
        label=label.describe(),
        ks=ks_value,
        compiled_expression=compiled.compiled_expression,
        strategy_name=compiled.strategy_name,
        all_pass=all_pass,
    )


def _evaluate_compiled(
    *,
    dataset_id: str,
    frame: pd.DataFrame,
    compiled: CompileResult,
    label: LabelSpec,
    score_field: str | None,
    all_pass: bool,
) -> BacktestMetrics:
    valid, bad = apply_label(frame, label)
    through = _predict_mask(compiled.compiled_expression, frame)
    reject = _predict_mask(compiled.reject_expression, frame)
    manual = _predict_mask(compiled.manual_expression, frame)
    return _metrics_from_masks(
        dataset_id=dataset_id,
        frame=frame,
        valid=valid,
        bad=bad,
        through=through,
        reject=reject,
        manual=manual,
        label=label,
        compiled=compiled,
        score_field=score_field,
        all_pass=all_pass,
    )


def _pass_masks(frame: pd.DataFrame, compiled: CompileResult, valid: pd.Series) -> pd.Series:
    return valid & _predict_mask(compiled.compiled_expression, frame)


def run_backtest(
    *,
    dataset_id: str = DEFAULT_DATASET_ID,
    strategy: StrategyDocument | None = None,
    all_pass: bool = False,
    label: LabelSpec | None = None,
    score_field: str | None = None,
    frame: pd.DataFrame | None = None,
) -> BacktestMetrics:
    """在指定母集上跑一条策略，或跑无规则全通过基准。

    主口径坏账率为「通过样本中的坏样本数 / 通过数」；同时给出有效样本总体坏账率作对照。
    通过率为 0–1。若提供 score_field，附加 KS，但不作为主复盘指标。
    """
    resolve_dataset_id(dataset_id)
    label = label or LabelSpec()
    document = _resolve_strategy(strategy, all_pass)
    is_all_pass = all_pass or len(document.rules) == 0
    compiled = compile_strategy(document)
    if not compiled.ok:
        raise ToolError(compiled.error_code or "COMPILE_FAILED", compiled.message or "策略编译失败，未执行回测。")
    columns = _needed_columns(compiled, label, score_field)
    data = frame if frame is not None else load_projected_frame(columns, dataset_id=dataset_id)
    return _evaluate_compiled(
        dataset_id=dataset_id,
        frame=data,
        compiled=compiled,
        label=label,
        score_field=score_field,
        all_pass=is_all_pass,
    )


def compare_strategies(
    *,
    dataset_id: str = DEFAULT_DATASET_ID,
    baseline: StrategyDocument | None = None,
    candidates: list[NamedStrategy],
    label: LabelSpec | None = None,
    score_field: str | None = None,
) -> CompareResult:
    """在同一母集、同一标签口径下对比基准与候选，直接给出增减幅。"""
    if not candidates:
        raise ToolError("INVALID_REQUEST", "compare_strategies 至少需要一个候选策略。")
    resolve_dataset_id(dataset_id)
    label = label or LabelSpec()
    baseline_doc = _resolve_strategy(baseline, all_pass=baseline is None)
    compiled_items: list[tuple[str, str, CompileResult, bool]] = []
    all_docs = [("baseline", baseline_doc.name, baseline_doc, len(baseline_doc.rules) == 0)]
    for item in candidates:
        all_docs.append((item.id, item.strategy.name, item.strategy, len(item.strategy.rules) == 0))

    extra_columns: list[str] = []
    for key, name, doc, is_all_pass in all_docs:
        compiled = compile_strategy(doc)
        if not compiled.ok:
            raise ToolError(
                compiled.error_code or "COMPILE_FAILED",
                f"策略 {name} 编译失败，未执行对比。",
                details={"strategy_id": key},
            )
        compiled_items.append((key, name, compiled, is_all_pass))
        extra_columns.extend(_needed_columns(compiled, label, score_field))

    frame = load_projected_frame(extra_columns, dataset_id=dataset_id)
    valid, _bad = apply_label(frame, label)
    metrics_by_key: dict[str, BacktestMetrics] = {}
    through_by_key: dict[str, pd.Series] = {}
    for key, name, compiled, is_all_pass in compiled_items:
        metrics_by_key[key] = _evaluate_compiled(
            dataset_id=dataset_id,
            frame=frame,
            compiled=compiled,
            label=label,
            score_field=score_field,
            all_pass=is_all_pass,
        )
        through_by_key[key] = _pass_masks(frame, compiled, valid)

    base = metrics_by_key["baseline"]
    base_through = through_by_key["baseline"]
    rows: list[ComparisonRow] = [
        ComparisonRow(
            id="baseline",
            strategy_name=base.strategy_name or baseline_doc.name,
            role="baseline",
            sample_size=base.sample_size,
            through_count=base.through_count,
            reject_count=base.reject_count,
            manual_count=base.manual_count,
            pass_rate=base.pass_rate,
            bad_rate_among_through=base.bad_rate_among_through,
            bad_count_among_through=base.bad_count_among_through,
            compiled_expression=base.compiled_expression,
        )
    ]
    for item in candidates:
        metric = metrics_by_key[item.id]
        cand_through = through_by_key[item.id]
        delta_bad = None
        if metric.bad_rate_among_through is not None and base.bad_rate_among_through is not None:
            delta_bad = metric.bad_rate_among_through - base.bad_rate_among_through
        rows.append(
            ComparisonRow(
                id=item.id,
                strategy_name=metric.strategy_name or item.strategy.name,
                role="candidate",
                sample_size=metric.sample_size,
                through_count=metric.through_count,
                reject_count=metric.reject_count,
                manual_count=metric.manual_count,
                pass_rate=metric.pass_rate,
                bad_rate_among_through=metric.bad_rate_among_through,
                bad_count_among_through=metric.bad_count_among_through,
                delta_through_count=metric.through_count - base.through_count,
                delta_pass_rate=metric.pass_rate - base.pass_rate,
                delta_bad_rate_among_through=delta_bad,
                swap_in_out=int((base_through & ~cand_through).sum()),
                swap_out_in=int((~base_through & cand_through).sum()),
                compiled_expression=metric.compiled_expression,
            )
        )
    return CompareResult(
        ok=True,
        dataset_id=dataset_id,
        label=label.describe(),
        sample_size=base.sample_size,
        rate_unit=RATE_UNIT_NOTE,
        rows=rows,
    )


def _reject_ambiguous_goal(text: str | None) -> None:
    if not text:
        return
    stripped = text.strip()
    if not stripped:
        return
    if _AMBIGUOUS_UNIT_RE.search(stripped) or stripped.endswith("%") or "％" in stripped:
        raise ToolError(
            "AMBIGUOUS_UNIT",
            "目标「" + stripped + "」未说明是下降/上升多少个百分点，还是相对变化百分之多少。"
            "请使用 pass_rate_change.unit=percentage_point 或 relative，不要只写「收紧 5%」。",
        )


def _target_pass_rate(constraints: ProposeConstraints, baseline_pass_rate: float) -> float | None:
    _reject_ambiguous_goal(constraints.goal_text)
    if constraints.pass_rate_target is not None:
        return constraints.pass_rate_target.as_proportion()
    if constraints.pass_rate_change is not None:
        return constraints.pass_rate_change.apply(baseline_pass_rate)
    return None


def _reject_rule(feature: str, operator: ConditionOperator, value: Any, name: str, rule_id: str) -> StrategyDocument:
    return StrategyDocument(
        name=name,
        rules=[
            StrategyRule(
                id=rule_id,
                name=name,
                conditions=[Condition(field=feature, operator=operator, value=value)],
                match="all",
                treatment=RuleTreatment(type=TreatmentType.REJECT),
            )
        ],
    )


def _quantile_cutoff_documents(frame: pd.DataFrame, valid: pd.Series, features: list[str]) -> list[tuple[StrategyDocument, str]]:
    documents: list[tuple[StrategyDocument, str]] = []
    quantiles = (0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50)
    seen: set[tuple[str, str, float]] = set()
    for feature in features:
        if feature not in frame.columns:
            raise ToolError("COLUMN_NOT_FOUND", f"搜索特征 {feature!r} 不在母集中。")
        series = pd.to_numeric(frame.loc[valid, feature], errors="coerce").dropna()
        if series.empty:
            continue
        for index, quantile in enumerate(quantiles):
            low = float(series.quantile(quantile))
            high = float(series.quantile(1.0 - quantile))
            for operator, cutoff, suffix in (
                (ConditionOperator.LTE, low, "le"),
                (ConditionOperator.GTE, high, "ge"),
            ):
                key = (feature, operator.value, round(cutoff, 6))
                if key in seen:
                    continue
                seen.add(key)
                rule_id = f"{feature}_{suffix}_q{int(quantile * 100)}"
                name = f"拒绝 {feature} {operator.value} {cutoff:g}"
                documents.append((_reject_rule(feature, operator, cutoff, name, rule_id), "quantile_search"))
    return documents


def _miner_documents(frame: pd.DataFrame, valid: pd.Series, bad: pd.Series, features: list[str]) -> list[tuple[StrategyDocument, str]]:
    """若已安装的 hscredit 提供 SingleFeatureRuleMiner，则补充候选切点。"""
    try:
        from hscredit.report.mining import SingleFeatureRuleMiner
    except Exception:
        return []

    work = frame.loc[valid, features].copy()
    work["target"] = bad.loc[valid].astype(int)
    try:
        miner = SingleFeatureRuleMiner(
            target="target",
            features=features,
            method="quantile",
            max_n_bins=8,
            min_n_bins=2,
            min_bin_size=0.05,
            min_lift=1.0,
            n_jobs=1,
            random_state=42,
            verbose=False,
        )
        miner.fit(work)
        table = miner.get_top_rules(top_n=20, metric="lift")
    except Exception:
        return []

    if table is None or len(table) == 0:
        return []
    # 兼容中英列名
    expr_col = None
    for candidate in ("expression", "expr", "规则表达式", "表达式", "rule"):
        if candidate in table.columns:
            expr_col = candidate
            break
    if expr_col is None:
        return []

    documents: list[tuple[StrategyDocument, str]] = []
    for index, expr in enumerate(table[expr_col].tolist()):
        if not isinstance(expr, str) or not expr.strip():
            continue
        # 挖掘器给出的是命中表达式；将其作为一条拒绝规则的原始条件，
        # 再包进策略 JSON。若表达式无法拆成单一 Condition，则用一条
        # 等价规则：把整段表达式写进编译层——这里改为用 between/比较
        # 无法覆盖复杂式时跳过，避免发明条件语法。
        try:
            from hscredit.core.rules import Rule

            Rule(expr, n_jobs=1)
        except Exception:
            continue
        parsed = _document_from_mined_expression(expr, f"miner_{index + 1}")
        if parsed is not None:
            documents.append((parsed, "single_feature_miner"))
    return documents


def _document_from_mined_expression(expr: str, rule_id: str) -> StrategyDocument | None:
    """把形如 `age_year <= 23` 或 `loan_amt > 5000` 的简单表达式转成策略规则。"""
    pattern = re.compile(
        r"^\s*`?(?P<field>[^`<>=!]+)`?\s*(?P<op><=|>=|==|!=|<|>)\s*(?P<value>-?\d+(\.\d+)?)\s*$"
    )
    match = pattern.match(expr.replace(" ", ""))
    # 上面去掉空格会破坏字段名中的空格；改为宽松匹配
    match = re.match(
        r"^\s*`?(?P<field>[\w\u4e00-\u9fff]+)`?\s*(?P<op><=|>=|==|!=|<|>)\s*(?P<value>-?\d+(?:\.\d+)?)\s*$",
        expr,
    )
    if not match:
        return None
    ops = {
        "<": ConditionOperator.LT,
        "<=": ConditionOperator.LTE,
        ">": ConditionOperator.GT,
        ">=": ConditionOperator.GTE,
        "==": ConditionOperator.EQ,
        "!=": ConditionOperator.NE,
    }
    field = match.group("field")
    operator = ops[match.group("op")]
    value = float(match.group("value"))
    if value.is_integer():
        value = int(value)
    name = f"拒绝 {expr.strip()}"
    return _reject_rule(field, operator, value, name, rule_id)


def propose_candidates(
    *,
    dataset_id: str = DEFAULT_DATASET_ID,
    baseline: StrategyDocument | None = None,
    constraints: ProposeConstraints,
    search_features: list[str] | None = None,
    label: LabelSpec | None = None,
    max_candidates: int = 8,
) -> ProposeResult:
    """在约束下搜索切点 / 规则，每个候选都用 run_backtest 计分。

    坏账率上限是硬约束：推荐列表只含未突破上限的候选；突破者计入 infeasible_count。
    「收紧 5%」等单位不明确的目标会被拒绝，不会擅自选择口径。
    """
    resolve_dataset_id(dataset_id)
    label = label or LabelSpec()
    features = list(search_features or ["age_year", "loan_amt", "LZ_SCORE"])
    if not features:
        raise ToolError("INVALID_REQUEST", "propose_candidates 需要至少一个搜索特征。")
    _reject_ambiguous_goal(constraints.goal_text)

    baseline_doc = _resolve_strategy(baseline, all_pass=baseline is None)
    compiled_base = compile_strategy(baseline_doc)
    if not compiled_base.ok:
        raise ToolError(compiled_base.error_code or "COMPILE_FAILED", compiled_base.message or "基准策略编译失败。")

    columns = _needed_columns(compiled_base, label, extra=features)
    frame = load_projected_frame(columns, dataset_id=dataset_id)
    valid, bad = apply_label(frame, label)
    baseline_metrics = _evaluate_compiled(
        dataset_id=dataset_id,
        frame=frame,
        compiled=compiled_base,
        label=label,
        score_field=None,
        all_pass=len(baseline_doc.rules) == 0,
    )
    pass_target = _target_pass_rate(constraints, baseline_metrics.pass_rate)
    cap = constraints.bad_rate_cap.as_proportion() if constraints.bad_rate_cap else None

    notes: list[str] = []
    generated = _quantile_cutoff_documents(frame, valid, features)
    mined = _miner_documents(frame, valid, bad, features)
    if mined:
        generated.extend(mined)
        notes.append("已使用 hscredit.SingleFeatureRuleMiner 补充候选，指标仍全部来自回测。")
    else:
        notes.append("未使用规则挖掘器或挖掘无简单切点，已退回确定性分位数切点搜索；指标全部来自回测。")

    scored: list[ProposedCandidate] = []
    seen_expr: set[str] = set()
    for index, (document, source) in enumerate(generated):
        compiled = compile_strategy(document)
        if not compiled.ok or not compiled.compiled_expression:
            continue
        if compiled.compiled_expression in seen_expr:
            continue
        seen_expr.add(compiled.compiled_expression)
        metrics = _evaluate_compiled(
            dataset_id=dataset_id,
            frame=frame,
            compiled=compiled,
            label=label,
            score_field=None,
            all_pass=False,
        )
        feasible = True
        reason = None
        if cap is not None:
            if metrics.bad_rate_among_through is None or metrics.bad_rate_among_through > cap + 1e-12:
                feasible = False
                reason = f"坏账率超过上限 {cap:.6f}"
        scored.append(
            ProposedCandidate(
                id=document.rules[0].id if document.rules else f"cand_{index + 1}",
                strategy=document,
                compiled_expression=compiled.compiled_expression,
                metrics=metrics,
                feasible=feasible,
                infeasible_reason=reason,
                source=source,
            )
        )

    infeasible_count = sum(1 for item in scored if not item.feasible)
    feasible_items = [item for item in scored if item.feasible]

    def sort_key(item: ProposedCandidate) -> tuple[float, float, int]:
        bad_rate = item.metrics.bad_rate_among_through if item.metrics.bad_rate_among_through is not None else 1.0
        if pass_target is None:
            distance = 0.0
        else:
            distance = abs(item.metrics.pass_rate - pass_target)
        return (distance, bad_rate, -item.metrics.through_count)

    feasible_items.sort(key=sort_key)
    recommended = feasible_items[:max_candidates]
    return ProposeResult(
        ok=True,
        dataset_id=dataset_id,
        label=label.describe(),
        baseline=baseline_metrics,
        pass_rate_target=pass_target,
        bad_rate_cap=cap,
        rate_unit=RATE_UNIT_NOTE,
        candidates=recommended,
        infeasible_count=infeasible_count,
        notes=notes,
    )


__all__ = [
    "list_datasets",
    "compile_strategy",
    "run_backtest",
    "compare_strategies",
    "propose_candidates",
    "apply_label",
]
