"""锁定第 2 步 hscredit 回测工具：编译、全通过基准、对比与约束搜索。"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from credit_strategy_agent.api.main import app
from credit_strategy_agent.strategy.schema import (
    Condition,
    ConditionOperator,
    RuleTreatment,
    StrategyDocument,
    StrategyRule,
    TreatmentType,
)
from credit_strategy_agent.tools.contracts import (
    DEFAULT_DATASET_ID,
    PUBLISHED_ROW_COUNT,
    LabelSpec,
    NamedStrategy,
    ProposeConstraints,
    RateValue,
)
from credit_strategy_agent.tools.errors import ToolError
from credit_strategy_agent.tools.hscredit_backtest import (
    compare_strategies,
    compile_strategy,
    list_datasets,
    propose_candidates,
    run_backtest,
)

# 官方文档公布的默认标签口径：全部有效订单上 MOB6 > 30
OFFICIAL_SAMPLE_SIZE = 111_929
OFFICIAL_BAD_MOB6_GT_30 = 10_137

LOAN_ID_KEYS = {"放款编码", "用户编码"}


def _walk(value: Any):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


def assert_no_raw_loan_rows(payload: Any) -> None:
    """工具 / HTTP 输出不得夹带贷款明细行。对比表的 rows 字段不算明细。"""
    for obj in _walk(payload):
        keys = set(obj.keys())
        if keys & LOAN_ID_KEYS:
            raise AssertionError("output contains raw loan row fields")
        if "loan_amt" in keys and "MOB6" in keys:
            raise AssertionError("output contains raw loan row fields")


def reject_loan_amt_lt_5000() -> StrategyDocument:
    return StrategyDocument(
        name="低额度拒绝",
        comment="人工备注，不可执行",
        rules=[
            StrategyRule(
                id="r_low_amt",
                name="额度低于 5000 拒绝",
                conditions=[Condition(field="loan_amt", operator=ConditionOperator.LT, value=5000)],
                treatment=RuleTreatment(type=TreatmentType.REJECT),
            )
        ],
    )


def test_compile_success() -> None:
    result = compile_strategy(reject_loan_amt_lt_5000())
    assert result.ok is True
    assert result.compiled_expression
    assert "loan_amt" in result.compiled_expression
    assert result.reject_expression
    assert "5000" in result.reject_expression
    assert result.referenced_columns  # 应解析出 loan_amt


def test_compile_failure_invalid_between() -> None:
    document = StrategyDocument(
        name="非法 between",
        rules=[
            StrategyRule(
                id="bad",
                name="bad",
                conditions=[
                    Condition(field="age_year", operator=ConditionOperator.BETWEEN, value=[18]),
                ],
                treatment=RuleTreatment(type=TreatmentType.REJECT),
            )
        ],
    )
    result = compile_strategy(document)
    assert result.ok is False
    assert result.error_code == "COMPILE_FAILED"
    assert result.compiled_expression is None


def test_run_backtest_rejects_failed_compile() -> None:
    document = StrategyDocument(
        name="非法 between",
        rules=[
            StrategyRule(
                id="bad",
                name="bad",
                conditions=[
                    Condition(field="age_year", operator=ConditionOperator.BETWEEN, value=[18]),
                ],
                treatment=RuleTreatment(type=TreatmentType.REJECT),
            )
        ],
    )
    with pytest.raises(ToolError) as caught:
        run_backtest(strategy=document)
    assert caught.value.code == "COMPILE_FAILED"


def test_list_datasets_has_hscredit_cash_loan_only() -> None:
    datasets = list_datasets()
    assert len(datasets) == 1
    info = datasets[0]
    assert info.id == DEFAULT_DATASET_ID
    assert info.row_count == PUBLISHED_ROW_COUNT or info.row_count == OFFICIAL_SAMPLE_SIZE
    assert "放款" in info.description or "漏斗" in info.description
    ids = {item.id for item in datasets}
    assert "german_credit" not in ids
    assert "titanic" not in ids
    assert "iris" not in ids
    assert_no_raw_loan_rows(info.model_dump())


def test_all_pass_baseline_metrics() -> None:
    metrics = run_backtest(all_pass=True, label=LabelSpec())
    assert metrics.sample_size == OFFICIAL_SAMPLE_SIZE
    assert metrics.raw_row_count == OFFICIAL_SAMPLE_SIZE
    assert metrics.excluded_for_label == 0
    assert metrics.through_count == OFFICIAL_SAMPLE_SIZE
    assert metrics.reject_count == 0
    assert metrics.manual_count == 0
    assert metrics.pass_rate == pytest.approx(1.0)
    assert metrics.bad_count_in_sample == OFFICIAL_BAD_MOB6_GT_30
    assert metrics.bad_count_among_through == OFFICIAL_BAD_MOB6_GT_30
    assert metrics.bad_rate_among_through == pytest.approx(OFFICIAL_BAD_MOB6_GT_30 / OFFICIAL_SAMPLE_SIZE)
    assert metrics.bad_rate_in_sample == pytest.approx(OFFICIAL_BAD_MOB6_GT_30 / OFFICIAL_SAMPLE_SIZE)
    assert metrics.label == "MOB6 > 30"
    assert metrics.all_pass is True
    assert_no_raw_loan_rows(metrics.model_dump())


def test_simple_rule_versus_baseline_and_compare() -> None:
    label = LabelSpec()
    baseline = run_backtest(all_pass=True, label=label)
    candidate_doc = reject_loan_amt_lt_5000()
    candidate = run_backtest(strategy=candidate_doc, label=label)
    assert candidate.sample_size == baseline.sample_size == OFFICIAL_SAMPLE_SIZE
    assert candidate.through_count + candidate.reject_count + candidate.manual_count == candidate.sample_size
    assert candidate.pass_rate == pytest.approx(candidate.through_count / candidate.sample_size)
    assert candidate.through_count < baseline.through_count
    assert candidate.reject_count > 0
    assert candidate.pass_rate < baseline.pass_rate
    # 锁定一次简单规则在该母集上的件数，防止口径漂移
    assert candidate.through_count == 92_303
    assert candidate.reject_count == 19_626
    assert candidate.bad_count_among_through == 8_509
    if candidate.bad_rate_among_through is not None and baseline.bad_rate_among_through is not None:
        # 低额度拒绝后，通过样本坏账率不应明显高于全通过基准（允许数值抖动）
        assert candidate.bad_rate_among_through <= baseline.bad_rate_among_through + 0.02

    compared = compare_strategies(
        baseline=None,
        candidates=[NamedStrategy(id="low_amt", strategy=candidate_doc)],
        label=label,
    )
    assert compared.sample_size == baseline.sample_size
    assert compared.rows[0].role == "baseline"
    assert compared.rows[0].pass_rate == pytest.approx(baseline.pass_rate)
    assert compared.rows[0].through_count == baseline.through_count
    row = compared.rows[1]
    assert row.id == "low_amt"
    assert row.through_count == candidate.through_count
    assert row.pass_rate == pytest.approx(candidate.pass_rate)
    assert row.bad_rate_among_through == pytest.approx(candidate.bad_rate_among_through)
    assert row.delta_through_count == candidate.through_count - baseline.through_count
    assert row.delta_pass_rate == pytest.approx(candidate.pass_rate - baseline.pass_rate)
    expected_delta_bad = candidate.bad_rate_among_through - baseline.bad_rate_among_through
    assert row.delta_bad_rate_among_through == pytest.approx(expected_delta_bad)
    assert_no_raw_loan_rows(compared.model_dump())
    assert_no_raw_loan_rows(candidate.model_dump())


def test_ambiguous_tighten_5_percent_is_rejected() -> None:
    with pytest.raises(ToolError) as caught:
        propose_candidates(
            constraints=ProposeConstraints(goal_text="收紧 5%"),
            search_features=["loan_amt"],
            max_candidates=3,
        )
    assert caught.value.code == "AMBIGUOUS_UNIT"
    assert "百分点" in caught.value.message


def test_propose_respects_bad_rate_cap() -> None:
    cap = RateValue(value=0.09, unit="proportion")
    result = propose_candidates(
        constraints=ProposeConstraints(bad_rate_cap=cap),
        search_features=["loan_amt", "age_year"],
        max_candidates=5,
    )
    assert result.baseline.all_pass is True
    assert result.bad_rate_cap == pytest.approx(0.09)
    for item in result.candidates:
        assert item.feasible is True
        assert item.metrics.bad_rate_among_through is not None
        assert item.metrics.bad_rate_among_through <= 0.09 + 1e-12
        assert_no_raw_loan_rows(item.metrics.model_dump())
        assert_no_raw_loan_rows(item.strategy.model_dump())
    # 上限低于全通过坏账率时，应筛掉一批不可行候选，或给出可行且更低坏账率的规则
    assert result.candidates or result.infeasible_count > 0
    assert_no_raw_loan_rows(result.model_dump())


def test_http_tools_and_existing_health(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    ready = client.get("/ready")
    assert ready.status_code == 200

    listed = client.get("/tools/datasets")
    assert listed.status_code == 200
    body = listed.json()
    assert body[0]["id"] == DEFAULT_DATASET_ID
    assert_no_raw_loan_rows(body)

    compiled = client.post("/tools/compile", json={"strategy": reject_loan_amt_lt_5000().model_dump()})
    assert compiled.status_code == 200
    assert compiled.json()["ok"] is True
    assert compiled.json()["compiled_expression"]

    failed = client.post(
        "/tools/compile",
        json={
            "strategy": {
                "name": "bad",
                "rules": [
                    {
                        "id": "r",
                        "name": "r",
                        "conditions": [{"field": "age_year", "operator": "between", "value": [1]}],
                        "treatment": {"type": "reject"},
                    }
                ],
            }
        },
    )
    assert failed.status_code == 200
    assert failed.json()["ok"] is False

    backtest = client.post("/tools/backtest", json={"all_pass": True})
    assert backtest.status_code == 200
    payload = backtest.json()
    assert payload["sample_size"] == OFFICIAL_SAMPLE_SIZE
    assert payload["bad_count_in_sample"] == OFFICIAL_BAD_MOB6_GT_30
    assert_no_raw_loan_rows(payload)

    ambiguous = client.post(
        "/tools/propose",
        json={"constraints": {"goal_text": "收紧 5%"}, "search_features": ["loan_amt"]},
    )
    assert ambiguous.status_code == 400
    assert ambiguous.json()["error_code"] == "AMBIGUOUS_UNIT"
    assert_no_raw_loan_rows(ambiguous.json())
