"""回测工具的入参与出参合约。

通过率、坏账率一律使用 0–1 的比例（例如 0.15 表示 15%），
并在字段说明中标明；不要与 0–100 的百分数混用。

坏账标签必须给出逾期字段与阈值，数据集本身不预置好坏标签。
默认口径与 hscredit 官方文档示例一致：MOB6 > 30。
有效样本为该逾期字段有值且非负的放款订单；缺失或不成熟表现不直接视为好样本。

本模块只描述结构，不加载数据、不调用 hscredit。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from credit_strategy_agent.strategy.schema import StrategyDocument

# 与官方文档公布的内置现金贷母集规模一致，缓存可读时再以 Parquet 元数据核对
PUBLISHED_ROW_COUNT = 111_929
DEFAULT_DATASET_ID = "hscredit_cash_loan"
DEFAULT_OVERDUE_FIELD = "MOB6"
DEFAULT_OVERDUE_THRESHOLD = 30.0

RATE_UNIT_NOTE = "比率为 0–1 的比例，例如 0.0906 表示 9.06%。"


class LabelSpec(BaseModel):
    """坏账标签口径。"""

    overdue_field: str = Field(
        default=DEFAULT_OVERDUE_FIELD,
        description="逾期天数字段，如 MOB6、MOB1、DPD",
    )
    threshold: float = Field(default=DEFAULT_OVERDUE_THRESHOLD, description="与逾期天数比较的阈值")
    operator: Literal["gt", "gte", "lt", "lte"] = Field(
        default="gt",
        description="比较符。默认 gt 表示逾期天数大于阈值则为坏样本",
    )

    def operator_symbol(self) -> str:
        return {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}[self.operator]

    def describe(self) -> str:
        return f"{self.overdue_field} {self.operator_symbol()} {self.threshold:g}"


class RateValue(BaseModel):
    """带单位的比率。unit 必填，避免把 5 既理解成 5% 又理解成 0.05。"""

    value: float
    unit: Literal["proportion", "percent"]

    def as_proportion(self) -> float:
        if self.unit == "percent":
            return self.value / 100.0
        return self.value


class PassRateChange(BaseModel):
    """通过率的调整目标。必须明确是百分点还是相对变化。"""

    value: float = Field(ge=0, description="变化幅度，非负")
    unit: Literal["percentage_point", "relative"] = Field(
        description="percentage_point 为百分点；relative 为相对基准通过率的比例",
    )
    direction: Literal["tighten", "loosen"] = "tighten"

    def apply(self, baseline_pass_rate: float) -> float:
        delta = self.value / 100.0 if self.unit == "percentage_point" else baseline_pass_rate * self.value
        if self.direction == "tighten":
            return max(0.0, baseline_pass_rate - delta)
        return min(1.0, baseline_pass_rate + delta)


class CompileResult(BaseModel):
    ok: bool
    compiled_expression: str | None = Field(
        default=None,
        description="自动通过（含限额/定价及默认通过）的 hscredit/pandas eval 表达式，用于精确重放",
    )
    reject_expression: str | None = None
    manual_expression: str | None = None
    referenced_columns: list[str] = Field(default_factory=list)
    strategy_name: str | None = None
    error_code: str | None = None
    message: str | None = None


class BacktestMetrics(BaseModel):
    """一次回测的汇总指标。不含任何贷款明细行。"""

    dataset_id: str
    sample_size: int = Field(description="有效样本数（标签口径过滤后），通过率分母")
    raw_row_count: int = Field(description="按需读入的母集行数")
    excluded_for_label: int = Field(description="因逾期字段缺失或为负而排除的行数")
    through_count: int = Field(description="自动通过件数（pass / limit / pricing / 默认通过）")
    reject_count: int
    manual_count: int
    pass_rate: float = Field(description=f"通过率 = through_count / sample_size。{RATE_UNIT_NOTE}")
    bad_count_among_through: int
    bad_rate_among_through: float | None = Field(
        description=f"主口径坏账率 = 通过样本中的坏样本数 / through_count。无通过件时为 null。{RATE_UNIT_NOTE}",
    )
    bad_count_in_sample: int
    bad_rate_in_sample: float = Field(description=f"有效样本总体坏账率，作对照。{RATE_UNIT_NOTE}")
    label: str = Field(description="标签口径说明，例如 MOB6 > 30")
    ks: float | None = Field(default=None, description="若提供了模型分字段，则给出该分在有效样本上的 KS；不是主复盘指标")
    compiled_expression: str | None = None
    strategy_name: str | None = None
    all_pass: bool = False


class DatasetFieldGuide(BaseModel):
    name: str
    meaning: str


class DatasetInfo(BaseModel):
    id: str
    name: str
    row_count: int | None = None
    row_count_source: str | None = None
    column_count: int | None = 8516
    description: str
    field_guide: list[DatasetFieldGuide]
    cached: bool
    cache_path: str | None = None
    hscredit_version: str | None = None


class ComparisonRow(BaseModel):
    id: str
    strategy_name: str
    role: Literal["baseline", "candidate"]
    sample_size: int
    through_count: int
    reject_count: int
    manual_count: int
    pass_rate: float
    bad_rate_among_through: float | None
    bad_count_among_through: int
    delta_through_count: int | None = None
    delta_pass_rate: float | None = None
    delta_bad_rate_among_through: float | None = None
    swap_in_out: int | None = Field(default=None, description="基准通过而候选拒绝的件数")
    swap_out_in: int | None = Field(default=None, description="基准拒绝而候选通过的件数")
    compiled_expression: str | None = None


class CompareResult(BaseModel):
    ok: bool = True
    dataset_id: str
    label: str
    sample_size: int
    rate_unit: str = RATE_UNIT_NOTE
    rows: list[ComparisonRow]


class ProposedCandidate(BaseModel):
    id: str
    strategy: StrategyDocument
    compiled_expression: str
    metrics: BacktestMetrics
    feasible: bool
    infeasible_reason: str | None = None
    source: str = Field(description="候选来源，如 quantile_search 或 single_feature_miner")


class ProposeResult(BaseModel):
    ok: bool = True
    dataset_id: str
    label: str
    baseline: BacktestMetrics
    pass_rate_target: float | None = None
    bad_rate_cap: float | None = None
    rate_unit: str = RATE_UNIT_NOTE
    candidates: list[ProposedCandidate]
    infeasible_count: int = 0
    notes: list[str] = Field(default_factory=list)


class CompileRequest(BaseModel):
    strategy: StrategyDocument


class BacktestRequest(BaseModel):
    dataset_id: str = DEFAULT_DATASET_ID
    strategy: StrategyDocument | None = None
    all_pass: bool = Field(default=False, description="为 True 时按无规则全通过基准回测")
    label: LabelSpec = Field(default_factory=LabelSpec)
    score_field: str | None = Field(default=None, description="可选模型分字段，仅用于附加 KS")


class NamedStrategy(BaseModel):
    id: str
    strategy: StrategyDocument


class CompareRequest(BaseModel):
    dataset_id: str = DEFAULT_DATASET_ID
    baseline: StrategyDocument | None = Field(default=None, description="缺省为无规则全通过")
    candidates: list[NamedStrategy]
    label: LabelSpec = Field(default_factory=LabelSpec)
    score_field: str | None = None


class ProposeConstraints(BaseModel):
    pass_rate_target: RateValue | None = None
    pass_rate_change: PassRateChange | None = None
    bad_rate_cap: RateValue | None = None
    goal_text: str | None = Field(
        default=None,
        description="若传入自然语言目标（如「收紧 5%」）且单位不明确，将被拒绝",
    )

    @model_validator(mode="after")
    def at_most_one_pass_target(self) -> ProposeConstraints:
        if self.pass_rate_target is not None and self.pass_rate_change is not None:
            raise ValueError("请只指定 pass_rate_target 或 pass_rate_change 之一")
        return self


class ProposeRequest(BaseModel):
    dataset_id: str = DEFAULT_DATASET_ID
    baseline: StrategyDocument | None = None
    constraints: ProposeConstraints
    search_features: list[str] = Field(
        default_factory=lambda: ["age_year", "loan_amt", "LZ_SCORE"],
        description="参与切点搜索的特征，必须是母集中已有字段",
    )
    label: LabelSpec = Field(default_factory=LabelSpec)
    max_candidates: int = Field(default=8, ge=1, le=30)
