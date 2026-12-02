"""策略规则的 Pydantic 结构（v1 合约）。

结构化 JSON（对应 strategy_versions.rules_json）是可执行准绳：
条件与处置由该文档定义，后续由编译步骤生成 hscredit 表达式。

人工备注字段 comment（文档级与规则级）仅供阅读，不可执行，
也不参与编译或回测。本模块只描述文档形态，不负责落库或调用 hscredit。
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class TreatmentType(str, Enum):
    """命中规则后的处置类型。"""

    PASS = "pass"  # 通过
    REJECT = "reject"  # 拒绝
    MANUAL = "manual"  # 转人工
    LIMIT = "limit"  # 限额 / 额度调整
    PRICING = "pricing"  # 定价调整


class ConditionOperator(str, Enum):
    """条件比较符。field 应对齐后续 hscredit 特征名，本步仅约定结构。"""

    EQ = "eq"
    NE = "ne"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    IN = "in"
    NOT_IN = "not_in"
    BETWEEN = "between"
    IS_NULL = "is_null"
    IS_NOT_NULL = "is_not_null"


class Condition(BaseModel):
    """一条可执行条件。"""

    field: str
    operator: ConditionOperator
    # is_null / is_not_null 可不填；between 使用长度为 2 的列表；in / not_in 使用列表
    value: Any | None = None


class RuleTreatment(BaseModel):
    """命中后的处置。limit / pricing 可附带数值参数，含义由后续编译约定。"""

    type: TreatmentType
    amount: float | None = None  # 限额或额度
    rate: float | None = None  # 利率或加减点


class StrategyRule(BaseModel):
    """一条策略规则：条件 + 处置。"""

    id: str
    name: str
    conditions: list[Condition] = Field(default_factory=list)
    # 同一规则内多条条件的组合方式：all 为全部满足，any 为任一满足
    match: Literal["all", "any"] = "all"
    treatment: RuleTreatment
    comment: str | None = Field(default=None, description="人工备注，不可执行")


class StrategyDocument(BaseModel):
    """策略文档 v1，作为 strategy_versions.rules_json 的源结构。"""

    schema_version: Literal["v1"] = "v1"
    name: str
    description: str | None = None
    rules: list[StrategyRule] = Field(default_factory=list)
    comment: str | None = Field(
        default=None,
        description="整份策略的人工备注，不可执行，不参与回测编译",
    )

    @model_validator(mode="after")
    def rules_have_unique_ids(self) -> StrategyDocument:
        ids = [rule.id for rule in self.rules]
        if len(ids) != len(set(ids)):
            raise ValueError("规则 id 必须在同一份策略文档内唯一")
        return self
