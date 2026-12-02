"""第 3 步办理循环：模拟模型调用、工具编排、澄清与确认落库。"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from credit_strategy_agent.api.harness_routes import get_model_client, get_store
from credit_strategy_agent.api.main import app
from credit_strategy_agent.db.models import Strategy, StrategyVersion
from credit_strategy_agent.db.session import SessionLocal
from credit_strategy_agent.harness.errors import HarnessError
from credit_strategy_agent.harness.loop import run_session
from credit_strategy_agent.harness.model_client import (
    ModelResponse,
    OpenAICompatibleClient,
    ToolCall,
)
from credit_strategy_agent.harness.session_store import SessionStore
from credit_strategy_agent.strategy.schema import (
    Condition,
    ConditionOperator,
    RuleTreatment,
    StrategyDocument,
    StrategyRule,
    TreatmentType,
)
from credit_strategy_agent.tools.contracts import LabelSpec
from credit_strategy_agent.tools.hscredit_backtest import run_backtest


class ScriptedModel:
    """按预定脚本返回的模型，不发起真实 HTTP 调用。"""

    def __init__(self, replies: list[Any]) -> None:
        self.replies = list(replies)
        self.calls = 0
        self.messages_seen: list[list[dict[str, Any]]] = []

    def chat(self, messages, tools, model=None) -> ModelResponse:
        self.calls += 1
        self.messages_seen.append(list(messages))
        if not self.replies:
            raise AssertionError("模型脚本已用尽，却又发生了一次模型调用")
        reply = self.replies.pop(0)
        if callable(reply):
            return reply(messages, tools)
        return reply


def _tool_payload(messages: list[dict[str, Any]]) -> dict[str, Any]:
    for item in reversed(messages):
        if item.get("role") == "tool":
            return json.loads(item["content"])
    raise AssertionError("对话里没有工具结果")


def _low_amt_strategy() -> dict[str, Any]:
    return StrategyDocument(
        name="低额度拒绝",
        comment="人工备注，不可执行",
        rules=[
            StrategyRule(
                id="r_low_amt",
                name="额度低于 5000 拒绝",
                conditions=[Condition(field="loan_amt", operator=ConditionOperator.LT, value=5000)],
                treatment=RuleTreatment(type=TreatmentType.REJECT),
            )
        ],
    ).model_dump()


@pytest.fixture
def store() -> SessionStore:
    return SessionStore()


def test_backtest_conclusion_uses_tool_metrics(store: SessionStore) -> None:
    actual = run_backtest(all_pass=True, label=LabelSpec())

    def conclude(messages, _tools) -> ModelResponse:
        payload = _tool_payload(messages)
        return ModelResponse(
            content=(
                f"根据回测，全通过基准通过率为{payload['pass_rate']}，"
                f"样本数为{payload['sample_size']}，坏账率为{payload['bad_rate_among_through']}。"
            )
        )

    model = ScriptedModel(
        [
            ModelResponse(
                tool_calls=[ToolCall(id="c1", name="run_backtest", arguments={"all_pass": True})]
            ),
            conclude,
        ]
    )
    session = run_session("请给出无规则全通过基准的回测指标。", store=store, model=model, max_rounds=5)
    assert session.status == "completed"
    assert model.calls == 2
    finished = [event for event in session.events if event["type"] == "tool_finished"]
    assert len(finished) == 1
    result = finished[0]["result"]
    assert result["sample_size"] == actual.sample_size
    assert result["pass_rate"] == actual.pass_rate
    assert result["bad_rate_among_through"] == actual.bad_rate_among_through
    assert result["bad_count_in_sample"] == actual.bad_count_in_sample
    assert str(actual.pass_rate) in (session.assistant_text or "")
    assert str(actual.sample_size) in (session.assistant_text or "")
    event_types = [event["type"] for event in session.events]
    assert "tool_started" in event_types
    assert "tool_finished" in event_types
    assert "assistant_message" in event_types


def test_round_cap_stops_loop(store: SessionStore) -> None:
    model = ScriptedModel(
        [
            ModelResponse(tool_calls=[ToolCall(id="c1", name="list_datasets", arguments={})]),
            ModelResponse(tool_calls=[ToolCall(id="c2", name="list_datasets", arguments={})]),
            ModelResponse(tool_calls=[ToolCall(id="c3", name="list_datasets", arguments={})]),
            ModelResponse(content="这句不应出现"),
        ]
    )
    session = run_session("列出母集", store=store, model=model, max_rounds=2)
    assert session.status == "round_capped"
    assert model.calls == 2
    assert any(event["type"] == "round_cap_reached" for event in session.events)
    assert session.assistant_text is None


def test_ambiguous_unit_stops_for_clarification(store: SessionStore) -> None:
    model = ScriptedModel(
        [
            ModelResponse(
                tool_calls=[
                    ToolCall(
                        id="c1",
                        name="propose_candidates",
                        arguments={
                            "constraints": {"goal_text": "收紧 5%"},
                            "search_features": ["loan_amt"],
                        },
                    )
                ]
            ),
            ModelResponse(content="不应继续调用模型或回测"),
        ]
    )
    session = run_session("请把通过率收紧 5%。", store=store, model=model, max_rounds=5)
    assert session.status == "waiting_clarification"
    assert model.calls == 1
    clarification = [event for event in session.events if event["type"] == "clarification_needed"]
    assert clarification
    assert clarification[0]["error_code"] == "AMBIGUOUS_UNIT"
    finished = [event for event in session.events if event["type"] == "tool_finished"]
    assert finished[0]["result"]["error_code"] == "AMBIGUOUS_UNIT"
    tools_used = [event["tool"] for event in session.events if event["type"] == "tool_finished"]
    assert "run_backtest" not in tools_used


def test_confirm_save_and_baseline_require_explicit_confirm(store: SessionStore) -> None:
    document = _low_amt_strategy()
    model = ScriptedModel(
        [
            ModelResponse(
                tool_calls=[
                    ToolCall(id="c1", name="compile_strategy", arguments={"strategy": document})
                ]
            ),
            ModelResponse(content="候选已编译，请确认后再保存。"),
        ]
    )
    session = run_session("请编译这条低额度拒绝规则。", store=store, model=model)
    assert session.status == "waiting_confirm"
    assert "低额度拒绝" in session.pending_candidates
    assert any(event["type"] == "waiting_for_confirm" for event in session.events)

    db = SessionLocal()
    try:
        before_versions = db.query(StrategyVersion).count()
        before_strategies = db.query(Strategy).count()
    finally:
        db.close()

    # 未确认：库中不应新增版本
    db = SessionLocal()
    try:
        assert db.query(StrategyVersion).count() == before_versions
        assert db.query(Strategy).count() == before_strategies
    finally:
        db.close()

    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_model_client] = lambda: model
    unique_name = f"harness-test-{uuid.uuid4()}"
    strategy_id = None
    try:
        with TestClient(app) as client:
            saved = client.post(
                f"/harness/sessions/{session.id}/confirm-save",
                json={
                    "strategy_name": unique_name,
                    "candidate_id": "低额度拒绝",
                    "comment": "测试确认保存，备注不可执行",
                },
            )
            assert saved.status_code == 200, saved.text
            body = saved.json()
            strategy_id = body["strategy"]["id"]
            version_id = body["version_id"]
            assert body["version_no"] == 1
            assert body["compiled_expression"]

            db = SessionLocal()
            try:
                assert db.query(StrategyVersion).count() == before_versions + 1
                stored = db.get(Strategy, uuid.UUID(strategy_id))
                assert stored is not None
                assert stored.baseline_version_id is None
            finally:
                db.close()

            switched = client.post(
                f"/harness/sessions/{session.id}/confirm-baseline",
                json={"strategy_id": strategy_id, "version_id": version_id},
            )
            assert switched.status_code == 200, switched.text
            assert switched.json()["baseline_version_id"] == version_id

            db = SessionLocal()
            try:
                stored = db.get(Strategy, uuid.UUID(strategy_id))
                assert stored is not None
                assert str(stored.baseline_version_id) == version_id
            finally:
                db.close()
    finally:
        app.dependency_overrides.clear()
        if strategy_id:
            db = SessionLocal()
            try:
                stored = db.get(Strategy, uuid.UUID(strategy_id))
                if stored is not None:
                    stored.baseline_version_id = None
                    db.commit()
                    db.delete(stored)
                    db.commit()
            finally:
                db.close()


def test_http_harness_and_sse_events(store: SessionStore) -> None:
    def conclude(messages, _tools) -> ModelResponse:
        payload = _tool_payload(messages)
        return ModelResponse(content=f"母集样本量为{payload['items'][0]['row_count']}。")

    model = ScriptedModel(
        [
            ModelResponse(tool_calls=[ToolCall(id="c1", name="list_datasets", arguments={})]),
            conclude,
        ]
    )
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_model_client] = lambda: model
    try:
        with TestClient(app) as client:
            health = client.get("/health")
            assert health.status_code == 200
            started = client.post("/harness/sessions", json={"message": "有哪些回测母集？"})
            assert started.status_code == 200, started.text
            snapshot = started.json()
            assert snapshot["status"] == "completed"
            types = [event["type"] for event in snapshot["events"]]
            assert "tool_started" in types
            assert "tool_finished" in types
            session_id = snapshot["session_id"]

            replay = client.get(f"/harness/sessions/{session_id}/events")
            assert replay.status_code == 200
            assert "text/event-stream" in replay.headers["content-type"]
            assert "tool_started" in replay.text
            assert "tool_finished" in replay.text
            assert "event: assistant_message" in replay.text
    finally:
        app.dependency_overrides.clear()


def test_missing_model_key_fails_clearly(store: SessionStore) -> None:
    client = OpenAICompatibleClient(api_key="", base_url="http://example.invalid/v1", model="dummy")
    with pytest.raises(HarnessError) as caught:
        run_session("你好", store=store, model=client)
    assert caught.value.code == "MODEL_NOT_CONFIGURED"
    # 错误信息中不得出现伪造或真实密钥痕迹
    assert "Bearer" not in caught.value.message
