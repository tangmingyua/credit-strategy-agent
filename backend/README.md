# 后端

Python 包 `credit_strategy_agent`（要求 Python >= 3.12），职责按目录拆开：

- `api/`：FastAPI 入口和对外接口（过程更新计划用 SSE；本步仅 `/health`、`/ready`）
- `db/`：PostgreSQL 连接与策略库表结构（不含贷款级样本）
- `strategy/`：策略 JSON 结构、编译后的回测表达式、版本库读写
- `tools/`：调用 hscredit 的回测等工具（第 2 步实现）
- `harness/`：自建的单 Agent 循环（第 3 步实现，不依赖 Pi）

安装（建议使用国内镜像）。hscredit 为可选依赖，骨架阶段不必安装：

```bash
python -m venv .venv
.venv/Scripts/activate
pip install -e ".[dev]" -i https://pypi.tuna.tsinghua.edu.cn/simple
```

第 2 步需要回测时再安装 `.[hscredit]`。

启动策略库并升级结构后，再启动 API（在仓库根目录）：

```bash
docker compose up -d
alembic upgrade head
uvicorn credit_strategy_agent.api.main:app --reload --host 127.0.0.1 --port 8000
```
