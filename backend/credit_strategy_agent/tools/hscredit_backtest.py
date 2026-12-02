"""调用 hscredit 做离线回测。

第 2 步实现：在进程内调用 hscredit，不把原始样本行交给模型。
回测失败时不要退回到临时 SQL 作为默认路径。
"""


def run_backtest(*args, **kwargs):
    raise NotImplementedError("hscredit 回测将在第 2 步实现")
