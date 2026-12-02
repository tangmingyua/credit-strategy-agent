"""策略版本的读写。

保存新版本、切换基准必须经分析师确认后再调用，不得注册为模型可自行调用的工具。
未确认候选只存在于当次办理，不入库。版本为追加写入，不得就地更新 rules_json。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from credit_strategy_agent.db.models import Strategy, StrategyVersion
from credit_strategy_agent.harness.errors import HarnessError
from credit_strategy_agent.strategy.schema import StrategyDocument
from credit_strategy_agent.tools.compiler import compile_strategy


def list_strategies(session: Session) -> list[Strategy]:
    """列出已落库的策略对象（含基准版本引用）。"""
    stmt = select(Strategy).options(selectinload(Strategy.versions)).order_by(Strategy.created_at.asc())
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


def serialize_strategy(strategy: Strategy, *, include_rules: bool = False) -> dict[str, Any]:
    """把策略对象转成工具可回传的摘要，不含贷款明细。"""
    versions: list[dict[str, Any]] = []
    for item in sorted(strategy.versions, key=lambda version: version.version_no):
        payload: dict[str, Any] = {
            "id": str(item.id),
            "version_no": item.version_no,
            "comment": item.comment,
            "compiled_expression": item.compiled_expression,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }
        if include_rules:
            payload["rules_json"] = item.rules_json
        versions.append(payload)
    return {
        "id": str(strategy.id),
        "name": strategy.name,
        "description": strategy.description,
        "baseline_version_id": str(strategy.baseline_version_id) if strategy.baseline_version_id else None,
        "versions": versions,
    }


def create_strategy(session: Session, name: str, description: str | None = None) -> Strategy:
    """新建策略对象，尚不设置基准版本。"""
    strategy = Strategy(name=name, description=description)
    session.add(strategy)
    session.flush()
    return strategy


def next_version_no(session: Session, strategy_id: uuid.UUID) -> int:
    current = session.scalar(
        select(func.coalesce(func.max(StrategyVersion.version_no), 0)).where(
            StrategyVersion.strategy_id == strategy_id
        )
    )
    return int(current or 0) + 1


def append_version(
    session: Session,
    *,
    strategy_id: uuid.UUID,
    rules_json: dict[str, Any],
    compiled_expression: str | None,
    comment: str | None,
) -> StrategyVersion:
    """追加写入一个已确认版本。不就地修改既有 rules_json，也不自动切换基准。"""
    strategy = get_strategy(session, strategy_id)
    if strategy is None:
        raise HarnessError("NOT_FOUND", "策略库中没有这个策略，无法追加版本。")
    document = StrategyDocument.model_validate(rules_json)
    compiled = compiled_expression
    if not compiled:
        result = compile_strategy(document)
        if not result.ok:
            raise HarnessError(
                result.error_code or "COMPILE_FAILED",
                result.message or "策略编译失败，未写入版本。",
            )
        compiled = result.compiled_expression
    version = StrategyVersion(
        strategy_id=strategy_id,
        version_no=next_version_no(session, strategy_id),
        rules_json=document.model_dump(),
        compiled_expression=compiled,
        comment=comment if comment is not None else document.comment,
    )
    session.add(version)
    session.flush()
    return version


def set_baseline(session: Session, *, strategy_id: uuid.UUID, version_id: uuid.UUID) -> Strategy:
    """在分析师确认后切换基准。version 必须属于该策略。"""
    strategy = get_strategy(session, strategy_id)
    if strategy is None:
        raise HarnessError("NOT_FOUND", "策略库中没有这个策略，无法切换基准。")
    version = get_strategy_version(session, version_id)
    if version is None or version.strategy_id != strategy_id:
        raise HarnessError("NOT_FOUND", "找不到属于该策略的指定版本，未切换基准。")
    strategy.baseline_version_id = version.id
    strategy.updated_at = datetime.now(timezone.utc)
    session.flush()
    return strategy
