"""策略库表结构。

本库只保存策略对象与追加写入的版本，不要写入贷款/申请等事实样本。
样本仍使用 hscredit 数据集，在回测工具中读取。

表：
- strategies：一个策略对象（如「A客群准入」），baseline_version_id 指向当前基准版本
- strategy_versions：追加写入的版本；rules_json 是可执行准绳，compiled_expression
  为编译后的 hscredit 表达式（供精确重放），comment 仅为人工备注、不可执行

未确认的候选版本不入库。版本的 rules_json 不可就地更新。

strategies.baseline_version_id 与 strategy_versions.strategy_id 形成循环外键：
建表时先落列，再在 strategy_versions 建好后补 strategies 一侧的外键。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Strategy(Base):
    """策略对象。基准版本可空，在分析师确认后再切换。"""

    __tablename__ = "strategies"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # use_alter：循环外键在第二张表创建后再添加，避免建表顺序死锁
    baseline_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "strategy_versions.id",
            use_alter=True,
            name="fk_strategies_baseline_version_id",
        ),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    versions: Mapped[list[StrategyVersion]] = relationship(
        back_populates="strategy",
        foreign_keys="StrategyVersion.strategy_id",
        cascade="all, delete-orphan",
    )
    baseline_version: Mapped[StrategyVersion | None] = relationship(
        foreign_keys=[baseline_version_id],
        post_update=True,
    )


class StrategyVersion(Base):
    """策略的一个已确认版本。仅追加写入，不就地修改 rules_json。"""

    __tablename__ = "strategy_versions"
    __table_args__ = (
        UniqueConstraint(
            "strategy_id",
            "version_no",
            name="uq_strategy_versions_strategy_id_version_no",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    strategy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("strategies.id", ondelete="CASCADE"),
        nullable=False,
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    # 结构化策略文档（见 strategy.schema.StrategyDocument），是可执行准绳
    rules_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # 由规则文档编译得到的 hscredit 表达式，供精确重放；本步不实现编译
    compiled_expression: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 人工备注，不可执行，也不参与编译
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    strategy: Mapped[Strategy] = relationship(
        back_populates="versions",
        foreign_keys=[strategy_id],
    )
