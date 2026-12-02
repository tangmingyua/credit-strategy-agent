"""策略版本的读写。

保存新版本、切换基准必须经分析师确认后再调用，本模块暂不提供写入接口，
避免在确认前把候选版本写入策略库。未确认候选只存在于当次办理，不入库。
版本为追加写入，不得就地更新 rules_json。
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from credit_strategy_agent.db.models import Strategy, StrategyVersion


def list_strategies(session: Session) -> list[Strategy]:
    """列出已落库的策略对象（含基准版本引用）。"""
    stmt = select(Strategy).order_by(Strategy.created_at.asc())
    return list(session.scalars(stmt))


def get_strategy(session: Session, strategy_id: uuid.UUID) -> Strategy | None:
    """按 id 读取一个策略及其已落库版本。"""
    stmt = (
        select(Strategy)
        .options(selectinload(Strategy.versions), selectinload(Strategy.baseline_version))
        .where(Strategy.id == strategy_id)
    )
    return session.scalars(stmt).first()


def get_strategy_version(session: Session, version_id: uuid.UUID) -> StrategyVersion | None:
    """按 id 读取一个已落库版本。"""
    return session.get(StrategyVersion, version_id)
