# 前端

Vue 3 + Vite + TypeScript 的策略分析师工作台。视觉与信息架构参考 `../reference/index.html`，但数字与策略内容只来自后端 API，不使用原型里的示例数据。

本目录是本地开发界面，不是打包上线的生产部署。前端只访问 FastAPI，不会也不应配置数据库地址。

## 启动本地开发栈

在仓库根目录准备好 `.env`（不要提交），并确保 Docker 中的 PostgreSQL 已起来。若本机 5432 被占用，把 `.env` 里的端口改成 5433。然后：

```bash
# 终端 1：策略库与 API（仓库根目录）
.\.venv\Scripts\activate
docker compose up -d
alembic upgrade head
uvicorn credit_strategy_agent.api.main:app --reload --host 127.0.0.1 --port 8000
```

```bash
# 终端 2：前端
cd frontend
npm install
npm run dev
```

`npm` 已通过本目录 `.npmrc` 使用国内源 `https://registry.npmmirror.com`。不要依赖本机 `127.0.0.1:7897` 代理。

开发服务默认是 [http://127.0.0.1:5173](http://127.0.0.1:5173)。`/health`、`/ready`、`/tools`、`/harness`、`/strategies` 由 Vite 代理到 `http://127.0.0.1:8000`，浏览器无需跨域。

未配置 `MODEL_API_KEY` / `MODEL_BASE_URL` / `MODEL_NAME` 时，发起真实模型调用会返回明确错误；工作台外壳、策略库和确认按钮仍可使用。会话只存在于 API 进程内存中，重启 uvicorn 后会丢失。

## 环境变量

复制 `.env.example` 为 `.env` 仅在需要覆盖默认行为时使用。不要把密钥写进前端环境变量。

| 变量 | 说明 |
| --- | --- |
| `VITE_API_BASE` | API 根地址。本地开发请留空，走 Vite 代理。 |

## 脚本

- `npm run dev`：开发服务（127.0.0.1:5173）
- `npm run build`：类型检查并构建到 `dist/`
- `npm run preview`：预览构建结果（127.0.0.1:4173，同样代理到 API）

## 主要界面

- 左侧：回测母集说明与已落库策略/版本（含基准标记）。设为基准需要分析师确认，且当前须有一次仍保留在 API 内存中的办理。
- 中间：办理对话。发送消息后展示 SSE 过程（模型调用、工具起止、澄清、对照就绪、等待确认、助手结论、错误、轮数上限、版本已保存、基准已切换）。
- 「收紧 5%」等未标明单位的目标会停在澄清卡片，必须由分析师选择百分点或相对变化，界面不会默认一种口径。
- 对照表与条形图只展示工具返回的比率（0–1，界面换算为百分数）。
- 确认保存、确认切换基准都是分析师专用接口，不会作为模型可自行调用的工具。
