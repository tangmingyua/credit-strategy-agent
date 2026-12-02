# 后端

Python 包 `credit_strategy_agent`（要求 Python >= 3.12），职责按目录拆开：

- `api/`：FastAPI 入口和对外接口（过程更新计划用 SSE；本步提供 `/health`、`/ready` 与 `/tools/*` 回测接口）
- `db/`：PostgreSQL 连接与策略库表结构（不含贷款级样本）
- `strategy/`：策略 JSON 结构、编译后的回测表达式、版本库读写
- `tools/`：调用 hscredit 的进程内回测工具（第 2 步）
- `harness/`：自建的单 Agent 循环（第 3 步实现，不依赖 Pi）

安装（建议使用国内镜像）：

```bash
python -m venv .venv
.venv/Scripts/activate
pip install -e ".[dev,hscredit]" -i https://pypi.tuna.tsinghua.edu.cn/simple
```

首次调用 `hscredit_dataset()` 会下载约 358 MiB 的 Parquet 并缓存到 `~/.cache/hscredit`（可用 `HSCREDIT_DATA_HOME` 改路径）。回测只按需读列，不要一次加载全部 8516 列。该母集是已放款订单，不是完整进件漏斗。

启动策略库并升级结构后，再启动 API（在仓库根目录）：

```bash
docker compose up -d
alembic upgrade head
uvicorn credit_strategy_agent.api.main:app --reload --host 127.0.0.1 --port 8000
```

回测工具（不接模型即可调用）：

- `GET  /tools/datasets`
- `POST /tools/compile`
- `POST /tools/backtest`
- `POST /tools/compare`
- `POST /tools/propose`

通过率与坏账率为 0–1 的比例。默认坏账标签为 `MOB6 > 30`（需在请求中显式可覆盖）。「收紧 5%」这类未标明是百分点还是相对变化的目标会被拒绝。
