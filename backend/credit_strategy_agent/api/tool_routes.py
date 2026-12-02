"""回测工具的 HTTP 薄封装，便于不接模型时单独验证。

路径位于 /tools/*。返回值与进程内工具相同，不含贷款明细行。
"""

from __future__ import annotations

from fastapi import APIRouter

from credit_strategy_agent.tools.contracts import (
    BacktestRequest,
    CompareRequest,
    CompileRequest,
    ProposeRequest,
)
from credit_strategy_agent.tools.hscredit_backtest import (
    compare_strategies,
    compile_strategy,
    list_datasets,
    propose_candidates,
    run_backtest,
)

router = APIRouter(prefix="/tools", tags=["backtest-tools"])


@router.get("/datasets")
def http_list_datasets():
    """列出可用回测母集。v1 为 hscredit 内置现金贷已放款订单，不是完整进件漏斗。"""
    return [item.model_dump() for item in list_datasets()]


@router.post("/compile")
def http_compile(body: CompileRequest):
    """把策略 JSON 编译为 hscredit 表达式。失败时不进入回测。"""
    return compile_strategy(body.strategy).model_dump()


@router.post("/backtest")
def http_backtest(body: BacktestRequest):
    """在指定母集上回测一条策略或无规则全通过基准。"""
    return run_backtest(
        dataset_id=body.dataset_id,
        strategy=body.strategy,
        all_pass=body.all_pass,
        label=body.label,
        score_field=body.score_field,
    ).model_dump()


@router.post("/compare")
def http_compare(body: CompareRequest):
    """在同一母集、同一口径下对比基准与候选。"""
    return compare_strategies(
        dataset_id=body.dataset_id,
        baseline=body.baseline,
        candidates=body.candidates,
        label=body.label,
        score_field=body.score_field,
    ).model_dump()


@router.post("/propose")
def http_propose(body: ProposeRequest):
    """在明确单位的约束下搜索候选，并对每个候选做回测。"""
    return propose_candidates(
        dataset_id=body.dataset_id,
        baseline=body.baseline,
        constraints=body.constraints,
        search_features=body.search_features,
        label=body.label,
        max_candidates=body.max_candidates,
    ).model_dump()
