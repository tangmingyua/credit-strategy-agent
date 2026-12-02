"""策略库的只读 HTTP 入口，供分析师工作台左侧列表加载。

模型也可通过同名工具查询；本路由不调用模型，也不会写入版本或切换基准。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from credit_strategy_agent.db.session import SessionLocal
from credit_strategy_agent.harness.errors import HarnessError
from credit_strategy_agent.strategy.repository import get_strategy, list_strategies, serialize_strategy

router = APIRouter(prefix="/strategies", tags=["strategies"])


@router.get("")
def http_list_strategies():
    """列出已落库策略与版本摘要，不含未确认候选，默认不含规则 JSON。"""
    db = SessionLocal()
    try:
        items = list_strategies(db)
        return [serialize_strategy(item, include_rules=False) for item in items]
    finally:
        db.close()


@router.get("/{strategy_id}")
def http_get_strategy(strategy_id: uuid.UUID):
    """读取一个已落库策略及其版本（含规则 JSON）。"""
    db = SessionLocal()
    try:
        strategy = get_strategy(db, strategy_id)
        if strategy is None:
            raise HarnessError("NOT_FOUND", "策略库中没有这个策略。")
        return serialize_strategy(strategy, include_rules=True)
    finally:
        db.close()
