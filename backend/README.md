# 后端

Python 包 `credit_strategy_agent`（要求 Python >= 3.12），职责按目录拆开：

- `api/`：FastAPI 入口（`/health`、`/ready`、`/tools/*` 回测接口、`/harness/*` 办理循环与确认接口）
- `db/`：PostgreSQL 连接与策略库表结构（不含贷款级样本）
- `strategy/`：策略 JSON 结构、编译后的回测表达式、版本库读写
- `tools/`：调用 hscredit 的进程内回测工具（第 2 步）
- `harness/`：自建的单 Agent 办理循环（第 3 步，不依赖 Pi）。过程更新用 SSE

安装（建议使用国内镜像）：

```bash
python -m venv .venv
.venv/Scripts/activate
pip install -e ".[dev,hscredit]" -i https://pypi.tuna.tsinghua.edu.cn/simple
```

首次调用 `hscredit_dataset()` 会下载约 358 MiB 的 Parquet 并缓存到 `~/.cache/hscredit`（可用 `HSCREDIT_DATA_HOME` 改路径）。回测只按需读列，不要一次加载全部 8516 列。该母集是已放款订单，不是完整进件漏斗。

在仓库根目录的 `.env` 中填写 `MODEL_BASE_URL`（OpenAI 兼容根地址，含 `/v1`，不含 `/chat/completions`）、`MODEL_API_KEY` 和 `MODEL_NAME`。密钥不要提交。未配置时，发起真实模型调用会返回明确错误；测试通过模拟模型即可通过。

启动策略库并升级结构后，再启动 API：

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

办理循环：

- `POST /harness/sessions` 开始一次办理（`stream=true` 时返回 SSE）
- `POST /harness/sessions/{id}/messages` 继续办理
- `GET  /harness/sessions/{id}` 查看快照
- `GET  /harness/sessions/{id}/events` SSE 回放过程事件
- `POST /harness/sessions/{id}/confirm-save` 确认后追加策略版本
- `POST /harness/sessions/{id}/confirm-baseline` 确认后切换基准

通过率与坏账率为 0–1 的比例。默认坏账标签为 `MOB6 > 30`。「收紧 5%」这类未标明是百分点还是相对变化的目标会停下来等待澄清。保存与切换基准必须经分析师确认，模型不能自行落库。

策略库只读查询（供工作台左侧列表，不调用模型、不写入）：

- `GET /strategies`
- `GET /strategies/{id}`

分析师工作台（Vue 3 + Vite）在仓库 `frontend/` 目录，本地开发通过 Vite 把浏览器请求代理到本 API（`127.0.0.1:8000`）。启动步骤见仓库根目录 README 与 `frontend/README.md`。
