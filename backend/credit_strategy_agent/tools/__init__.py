"""回测等工具。数字必须来自工具计算结果，不能由模型口算。

本包提供进程内 Python 工具，并经由 FastAPI /tools 暴露同一组函数。
不是 MCP。不要在工具输出中返回原始样本行。
"""

from credit_strategy_agent.tools.compiler import compile_strategy
from credit_strategy_agent.tools.hscredit_backtest import (
    compare_strategies,
    list_datasets,
    propose_candidates,
    run_backtest,
)

__all__ = [
    "list_datasets",
    "compile_strategy",
    "run_backtest",
    "compare_strategies",
    "propose_candidates",
]
