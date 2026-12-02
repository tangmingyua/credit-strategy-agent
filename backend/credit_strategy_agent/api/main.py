"""应用入口。

提供自建办理循环（/harness/*）、回测工具（/tools/*）与策略库只读查询（/strategies/*）。
过程更新用 SSE。保存版本、切换基准须分析师确认，不会由模型自行写入。
"""

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse

from credit_strategy_agent.api.harness_routes import router as harness_router
from credit_strategy_agent.api.strategy_routes import router as strategy_router
from credit_strategy_agent.api.tool_routes import router as tool_router
from credit_strategy_agent.db.session import check_database
from credit_strategy_agent.harness.errors import HarnessError
from credit_strategy_agent.tools.errors import ToolError

app = FastAPI(title="信贷策略 Agent", version="0.1.0")
app.include_router(tool_router)
app.include_router(harness_router)
app.include_router(strategy_router)


@app.exception_handler(ToolError)
async def handle_tool_error(_request: Request, exc: ToolError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content=exc.to_dict())


@app.exception_handler(HarnessError)
async def handle_harness_error(_request: Request, exc: HarnessError) -> JSONResponse:
    code = status.HTTP_404_NOT_FOUND if exc.code == "SESSION_NOT_FOUND" else status.HTTP_400_BAD_REQUEST
    return JSONResponse(status_code=code, content=exc.to_dict())


@app.get("/health")
def health() -> dict[str, str]:
    """进程存活检查，不访问数据库。"""
    return {"status": "ok"}


@app.get("/ready")
def ready(response: Response) -> dict[str, str]:
    """就绪检查：验证策略库 PostgreSQL 可连接。失败时返回 503。"""
    try:
        check_database()
    except Exception:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        # 不回传连接串或密钥
        return {"status": "unavailable", "detail": "database_unreachable"}
    return {"status": "ready"}
