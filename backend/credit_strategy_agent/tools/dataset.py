"""按需加载 hscredit 内置现金贷母集。

v1 母集是 hscredit_dataset() 提供的已放款订单，不是完整进件漏斗，
因此不能只用本文件计算授信通过率或支用率。不要把 German Credit、
Titanic、Iris 当作本项目的策略回测母集。

完整 DataFrame 约 7 GiB、8,516 列，必须用 columns 只读取策略、
标签和主键所需字段。贷款级事实数据不得写入 PostgreSQL 策略库。

首次调用可能从 GitHub（失败则 Gitee）下载约 358 MiB 的 Parquet，
校验后缓存在 ~/.cache/hscredit/datasets/<sha256>/hscredit.parquet，
或由环境变量 HSCREDIT_DATA_HOME 指定缓存根目录。
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Iterable

import pandas as pd

from credit_strategy_agent.tools.contracts import (
    DEFAULT_DATASET_ID,
    PUBLISHED_ROW_COUNT,
    DatasetFieldGuide,
    DatasetInfo,
)
from credit_strategy_agent.tools.errors import ToolError

# 官方公布的校验值，与 hscredit.utils.datasets 中一致
_DATASET_SHA256 = "6c4e4790f3a56472d36e58517df349aeb18d3ca709d6b424f51a6556fa8d14f9"

# 回测关联与金额口径常用的订单主键；加载时按需并入
KEY_COLUMNS = ("放款编码", "用户编码", "loan_amt")

FIELD_GUIDE = [
    DatasetFieldGuide(name="放款编码", meaning="唯一放款订单编号"),
    DatasetFieldGuide(name="用户编码", meaning="脱敏客户标识，同一客户可有多笔订单"),
    DatasetFieldGuide(name="loan_amt", meaning="授信审批额度，样本取值约 3000–14000"),
    DatasetFieldGuide(name="periods", meaning="授信审批期限，取值 3/6/9/12 期"),
    DatasetFieldGuide(name="MOB1–MOB12", meaning="前 n 期累计最大逾期天数；默认坏账标签用 MOB6"),
    DatasetFieldGuide(name="DPD / CURRENT_DPD", meaning="观察日历史最大逾期天数 / 当前逾期天数"),
    DatasetFieldGuide(name="age_year", meaning="授信时点年龄"),
    DatasetFieldGuide(name="LZ_SCORE", meaning="授信时点风险分数字段之一"),
    DatasetFieldGuide(name="sex / province", meaning="性别编码 / 户籍省份编码"),
]


def _hscredit_version() -> str | None:
    try:
        import hscredit

        return getattr(hscredit, "__version__", None)
    except ImportError:
        return None


def dataset_cache_path() -> Path:
    """当前安装对应的 Parquet 缓存路径（文件未必已经存在）。"""
    root = Path(os.environ.get("HSCREDIT_DATA_HOME") or Path.home() / ".cache" / "hscredit")
    return root.expanduser() / "datasets" / _DATASET_SHA256 / "hscredit.parquet"


def is_dataset_cached() -> bool:
    path = dataset_cache_path()
    return path.is_file() and path.stat().st_size > 0


def _row_count_from_parquet(path: Path) -> int | None:
    try:
        from pyarrow.parquet import ParquetFile

        with ParquetFile(path) as parquet:
            return int(parquet.metadata.num_rows)
    except Exception:
        return None


def list_available_columns() -> list[str] | None:
    """读取 Parquet 表头，不加载列数据。缓存不存在时返回 None。"""
    path = dataset_cache_path()
    if not path.is_file():
        return None
    try:
        from pyarrow.parquet import ParquetFile

        with ParquetFile(path) as parquet:
            return list(parquet.schema_arrow.names)
    except Exception:
        return None


def list_datasets() -> list[DatasetInfo]:
    """列出可用于回测的母集。v1 仅内置现金贷放款订单。"""
    cached = is_dataset_cached()
    cache_path = str(dataset_cache_path()) if cached else None
    row_count = None
    source = "documentation"
    if cached:
        row_count = _row_count_from_parquet(dataset_cache_path())
        if row_count is not None:
            source = "parquet_metadata"
        else:
            row_count = PUBLISHED_ROW_COUNT
            source = "documentation"
    else:
        row_count = PUBLISHED_ROW_COUNT

    info = DatasetInfo(
        id=DEFAULT_DATASET_ID,
        name="hscredit 现金贷放款订单",
        row_count=row_count,
        row_count_source=source,
        column_count=8516,
        description=(
            "hscredit 内置现金贷已放款订单（约 11.2 万笔）。每行是一笔已放款订单，"
            "不是完整申请漏斗；同期业务背景中的授信通过率、支用率不能只用本文件计算。"
            "贷后标签需自行按逾期字段与阈值定义。完整表约 8516 列，回测时按需投影，"
            "不得把样本行写入策略库。"
        ),
        field_guide=FIELD_GUIDE,
        cached=cached,
        cache_path=cache_path,
        hscredit_version=_hscredit_version(),
    )
    return [info]


def resolve_dataset_id(dataset_id: str) -> str:
    if dataset_id != DEFAULT_DATASET_ID:
        raise ToolError(
            "DATASET_NOT_FOUND",
            f"未知母集 {dataset_id!r}。v1 仅支持 {DEFAULT_DATASET_ID}（hscredit 内置现金贷放款订单）。",
        )
    return dataset_id


def load_projected_frame(columns: Iterable[str], dataset_id: str = DEFAULT_DATASET_ID) -> pd.DataFrame:
    """按列投影加载母集，并把订单、逾期、特征拼成一张表供 Rule.predict 使用。

    回测失败时不要改走临时 SQL。本函数只读本地/缓存 Parquet。
    """
    resolve_dataset_id(dataset_id)
    requested = list(dict.fromkeys([item for item in columns if item]))
    if not requested:
        raise ToolError("INVALID_REQUEST", "加载母集时至少需要一列（标签或主键）。")
    return _load_projected_cached(dataset_id, tuple(sorted(requested)))


@lru_cache(maxsize=16)
def _load_projected_cached(dataset_id: str, sorted_columns: tuple[str, ...]) -> pd.DataFrame:
    try:
        from hscredit import hscredit_dataset
    except ImportError as exc:
        raise ToolError(
            "HSCREDIT_UNAVAILABLE",
            "未安装 hscredit。请在仓库根目录执行 pip install -e \".[hscredit]\"。",
        ) from exc

    try:
        # 官方接口：split=True 按订单 / 贷后 / 授信特征拆分，columns 按需读列
        orders, overdue, features = hscredit_dataset(split=True, columns=list(sorted_columns))
    except Exception as exc:
        raise ToolError(
            "HSCREDIT_FAILED",
            "加载 hscredit 母集失败，已中止回测，不会改用临时 SQL。",
            details={"reason": type(exc).__name__},
        ) from exc

    frames = [part for part in (orders, overdue, features) if part is not None and len(part.columns) > 0]
    if not frames:
        raise ToolError("HSCREDIT_FAILED", "按需读取后没有得到任何列，请检查字段名是否属于该母集。")
    frame = pd.concat(frames, axis=1)
    missing = [name for name in sorted_columns if name not in frame.columns]
    if missing:
        raise ToolError(
            "COLUMN_NOT_FOUND",
            "策略或标签引用的字段在母集中不存在。",
            details={"missing": missing},
        )
    return frame
