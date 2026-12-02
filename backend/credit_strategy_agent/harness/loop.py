"""一次办理的编排入口。

Agent 是办理的编排者，不是策略仓库，也不是回测引擎。
第 3 步实现：模型调用、工具执行、确认后才保存。
"""


def run_session(*args, **kwargs):
    raise NotImplementedError("自建 harness 将在第 3 步实现")
