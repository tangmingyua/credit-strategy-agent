"""应用入口。

第 2 步提供回测工具的 HTTP 接口；保存策略、harness 循环仍未实现。
过程更新计划用 SSE，本步不实现 Agent 循环。
"""

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse

from credit_strategy_agent.api.tool_routes import router as tool_router
from credit_strategy_agent.db.session import check_database
from credit_strategy_agent.tools.errors import ToolError

app = FastAPI(title="信贷策略 Agent", version="0.1.0")
app.include_router(tool_router)


@app.exception_handler(ToolError)
async def handle_tool_error(_request: Request, exc: ToolError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content=exc.to_dict())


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
