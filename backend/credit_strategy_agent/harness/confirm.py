"""分析师确认后的保存与基准切换。这是办理中的一步，不是一轮模型调用。

未走本模块前，策略库不得新增版本，也不得改 baseline_version_id。
"""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field, model_validator

from credit_strategy_agent.db.session import SessionLocal
from credit_strategy_agent.harness.errors import HarnessError
from credit_strategy_agent.harness.events import BASELINE_SWITCHED, VERSION_SAVED, make_event
from credit_strategy_agent.harness.session_store import SessionStore, default_store
from credit_strategy_agent.strategy.repository import (
    append_version,
    create_strategy,
    get_strategy,
    serialize_strategy,
    set_baseline,
)
from credit_strategy_agent.strategy.schema import StrategyDocument


class ConfirmSaveRequest(BaseModel):
    strategy_id: uuid.UUID | None = Field(default=None, description="已有策略 id；缺省则新建")
    strategy_name: str | None = Field(default=None, description="新建策略时必填")
    description: str | None = None
    candidate_id: str | None = Field(default=None, description="引用本次办理中的未确认候选")
    strategy: StrategyDocument | None = Field(default=None, description="直接提交的策略文档，仍须经本接口确认才入库")
    compiled_expression: str | None = None
    comment: str | None = Field(default=None, description="人工备注，不可执行")

    @model_validator(mode="after")
    def has_source(self) -> ConfirmSaveRequest:
        if self.candidate_id is None and self.strategy is None:
            raise ValueError("请提供 candidate_id 或 strategy，确认后才会写入策略库。")
        return self


class ConfirmBaselineRequest(BaseModel):
    strategy_id: uuid.UUID
    version_id: uuid.UUID


def confirm_save(
    session_id: str,
    request: ConfirmSaveRequest,
    *,
    store: SessionStore | None = None,
) -> dict[str, Any]:
    store = store or default_store
    state = store.get(session_id)

    document: StrategyDocument
    compiled = request.compiled_expression
    comment = request.comment
    if request.candidate_id:
        pending = state.pending_candidates.get(request.candidate_id)
        if pending is None:
            raise HarnessError(
                "CANDIDATE_NOT_FOUND",
                "本次办理中没有这个未确认候选。",
                details={"candidate_id": request.candidate_id},
            )
        document = StrategyDocument.model_validate(pending.strategy)
        compiled = compiled or pending.compiled_expression
        if comment is None:
            comment = pending.comment
    else:
        assert request.strategy is not None
        document = request.strategy

    db = SessionLocal()
    try:
        if request.strategy_id is not None:
            strategy = get_strategy(db, request.strategy_id)
            if strategy is None:
                raise HarnessError("NOT_FOUND", "策略库中没有这个策略。")
        else:
            name = request.strategy_name or document.name
            if not name:
                raise HarnessError("INVALID_REQUEST", "新建策略时需要 strategy_name。")
            strategy = create_strategy(db, name=name, description=request.description or document.description)
        version = append_version(
            db,
            strategy_id=strategy.id,
            rules_json=document.model_dump(),
            compiled_expression=compiled,
            comment=comment,
        )
        db.commit()
        db.refresh(strategy)
        payload = {
            "ok": True,
            "strategy": serialize_strategy(strategy, include_rules=True),
            "version_id": str(version.id),
            "version_no": version.version_no,
            "compiled_expression": version.compiled_expression,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    # 确认写入后，从办理的待确认列表中去掉该候选
    if request.candidate_id:
        state.pending_candidates.pop(request.candidate_id, None)
    state.events.append(
        make_event(
            VERSION_SAVED,
            f"分析师已确认，已追加策略版本 v{payload['version_no']}。",
            session_id=session_id,
            strategy_id=payload["strategy"]["id"],
            version_id=payload["version_id"],
            version_no=payload["version_no"],
        )
    )
    return payload


def confirm_baseline(
    session_id: str,
    request: ConfirmBaselineRequest,
    *,
    store: SessionStore | None = None,
) -> dict[str, Any]:
    store = store or default_store
    state = store.get(session_id)
    db = SessionLocal()
    try:
        strategy = set_baseline(db, strategy_id=request.strategy_id, version_id=request.version_id)
        db.commit()
        payload = {
            "ok": True,
            "strategy_id": str(strategy.id),
            "baseline_version_id": str(strategy.baseline_version_id),
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    state.events.append(
        make_event(
            BASELINE_SWITCHED,
            "分析师已确认，已切换该策略的基准版本。",
            session_id=session_id,
            strategy_id=payload["strategy_id"],
            baseline_version_id=payload["baseline_version_id"],
        )
    )
    return payload
