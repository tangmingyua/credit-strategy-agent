"""SQLAlchemy 引擎与会话。会话工厂在接口或工具中按次使用。

本库只存策略对象与版本，不存贷款/申请事实表。连接串来自环境变量或 .env。
"""

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from credit_strategy_agent.config import settings

engine = create_engine(settings.database_url, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def check_database() -> None:
    """检查策略库是否可连接。失败时抛出异常，供 /ready 使用。"""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


def get_session() -> Generator[Session, None, None]:
    """按请求提供会话。当前骨架的接口尚未使用写入操作。"""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
