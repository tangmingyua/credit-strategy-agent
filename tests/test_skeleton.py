"""锁定第 1 步工程骨架：健康检查、数据库就绪、表结构与策略文档 v1 合约。"""

from sqlalchemy import inspect, text

from credit_strategy_agent.db.models import Base, Strategy, StrategyVersion
from credit_strategy_agent.db.session import engine
from credit_strategy_agent.strategy.schema import (
    ConditionOperator,
    StrategyDocument,
    TreatmentType,
)


def test_health(client) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_database(client) -> None:
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_model_metadata_tables() -> None:
    table_names = set(Base.metadata.tables)
    assert table_names == {"strategies", "strategy_versions"}

    strategy_cols = set(Base.metadata.tables["strategies"].c.keys())
    assert strategy_cols == {
        "id",
        "name",
        "description",
        "baseline_version_id",
        "created_at",
        "updated_at",
    }

    version_cols = set(Base.metadata.tables["strategy_versions"].c.keys())
    assert version_cols == {
        "id",
        "strategy_id",
        "version_no",
        "rules_json",
        "compiled_expression",
        "comment",
        "created_at",
    }

    assert Strategy.__tablename__ == "strategies"
    assert StrategyVersion.__tablename__ == "strategy_versions"


def test_migrated_tables_exist_in_postgres() -> None:
    inspector = inspect(engine)
    assert set(inspector.get_table_names()) >= {"strategies", "strategy_versions", "alembic_version"}

    strategy_cols = {col["name"] for col in inspector.get_columns("strategies")}
    version_cols = {col["name"] for col in inspector.get_columns("strategy_versions")}
    assert "baseline_version_id" in strategy_cols
    assert "rules_json" in version_cols
    assert "compiled_expression" in version_cols

    fk_names = {fk["name"] for fk in inspector.get_foreign_keys("strategies")}
    assert "fk_strategies_baseline_version_id" in fk_names

    with engine.connect() as connection:
        current = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert current == "0001_initial"


def test_strategy_document_v1_contract() -> None:
    document = StrategyDocument.model_validate(
        {
            "name": "A客群准入",
            "description": "骨架合约示例",
            "comment": "人工备注，不可执行",
            "rules": [
                {
                    "id": "r1",
                    "name": "收入过低拒绝",
                    "match": "all",
                    "conditions": [
                        {"field": "monthly_income", "operator": "lt", "value": 3000},
                    ],
                    "treatment": {"type": "reject"},
                    "comment": "规则级备注，同样不可执行",
                },
                {
                    "id": "r2",
                    "name": "通过并限额",
                    "conditions": [
                        {"field": "risk_band", "operator": "in", "value": ["A", "B"]},
                    ],
                    "treatment": {"type": "limit", "amount": 20000},
                },
            ],
        }
    )
    assert document.schema_version == "v1"
    assert document.rules[0].treatment.type is TreatmentType.REJECT
    assert document.rules[1].treatment.type is TreatmentType.LIMIT
    assert document.rules[0].conditions[0].operator is ConditionOperator.LT
    # comment 会随 JSON 一并存储，但语义上不可执行
    dumped = document.model_dump()
    assert dumped["comment"] == "人工备注，不可执行"
    assert set(item.value for item in TreatmentType) == {
        "pass",
        "reject",
        "manual",
        "limit",
        "pricing",
    }
