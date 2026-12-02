"""pytest 公共夹具。

骨架测试默认连 docker compose 起的本地策略库（见 .env / DATABASE_URL）。
运行前请先：docker compose up -d，并执行 alembic upgrade head。
本步不测试 hscredit。
"""

import pytest
from fastapi.testclient import TestClient

from credit_strategy_agent.api.main import app
from credit_strategy_agent.db.session import SessionLocal


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
