"""应用入口。

业务路由（保存策略、回测、harness）在后续步骤添加。
过程更新计划用 SSE，本步不实现 Agent 循环。
"""

from fastapi import FastAPI, Response, status

from credit_strategy_agent.db.session import check_database

app = FastAPI(title="信贷策略 Agent", version="0.1.0")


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
