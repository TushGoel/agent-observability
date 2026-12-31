"""Tests for AgentTracer and span recording."""

import pytest
from src.tracer import AgentTracer
from src.span import SpanStatus


def test_run_records_model_call():
    tracer = AgentTracer("test-agent")
    with tracer.start_run("classify this incident") as run:
        run.record_model_call("bedrock", "claude-3-haiku", 500, 200, 340.0)
    assert tracer.last_run.total_model_calls == 1
    assert tracer.last_run.total_tokens == 700


def test_run_records_tool_calls():
    tracer = AgentTracer("test-agent")
    with tracer.start_run("triage incident") as run:
        run.record_tool_call("get_logs", {"deployment_id": "d-1"}, result={"logs": "..."}, latency_ms=120)
        run.record_tool_call("create_ticket", {"severity": "P2"}, result="TT-123", latency_ms=80)
    assert tracer.last_run.total_tool_calls == 2


def test_run_records_eval():
    tracer = AgentTracer("test-agent")
    with tracer.start_run("classify") as run:
        run.record_eval("classification_accuracy", score=0.95, threshold=0.9)
    assert tracer.last_run.eval_pass_rate == pytest.approx(1.0)


def test_failed_eval_tracked():
    tracer = AgentTracer("test-agent")
    with tracer.start_run("classify") as run:
        run.record_eval("accuracy", score=0.70, threshold=0.9)  # fail
    assert tracer.last_run.eval_pass_rate == pytest.approx(0.0)


def test_exception_sets_error_status():
    tracer = AgentTracer("test-agent")
    with pytest.raises(ValueError):
        with tracer.start_run("failing run") as run:
            raise ValueError("LLM error")
    assert tracer.last_run.status == SpanStatus.ERROR
    assert tracer.last_run.error is not None


def test_cost_calculated():
    tracer = AgentTracer("test-agent")
    with tracer.start_run("run") as run:
        run.record_model_call("openai", "gpt-4o", 1000, 500, 800)
    assert tracer.last_run.total_cost_usd > 0


def test_aggregate_stats():
    tracer = AgentTracer("test-agent")
    for _ in range(5):
        with tracer.start_run("input") as run:
            run.record_model_call("bedrock", "claude-3-haiku", 300, 100, 200)
            run.record_tool_call("get_logs", {}, None, 100)
    stats = tracer.aggregate()
    assert stats.total_runs == 5
    assert stats.success_rate == pytest.approx(1.0)
    assert stats.avg_tool_calls_per_run == pytest.approx(1.0)
    assert stats.total_cost_usd > 0


def test_summary_output():
    tracer = AgentTracer("support-agent")
    with tracer.start_run("triage incident") as run:
        run.record_model_call("bedrock", "claude-3-5-sonnet", 800, 300, 1200)
        run.record_tool_call("get_logs", {}, None, 200)
        run.record_eval("accuracy", score=0.95, threshold=0.9)
    summary = tracer.last_run.summary()
    assert "support-agent" in summary
    assert "model_calls=1" in summary
    assert "tool_calls=1" in summary


def test_multiple_runs_tracked():
    tracer = AgentTracer("test-agent")
    with tracer.start_run("run-1"):
        pass
    with tracer.start_run("run-2"):
        pass
    assert tracer.total_runs == 2


def test_p95_latency():
    tracer = AgentTracer("test-agent")
    import time
    # Create runs with varying latencies via sleep
    for i in range(4):
        with tracer.start_run(f"run-{i}"):
            time.sleep(0.001 * (i + 1))
    stats = tracer.aggregate()
    assert stats.p95_latency_ms > 0


def test_summary_separates_eval_field():
    tracer = AgentTracer("test-agent")
    with tracer.start_run("classify") as run:
        run.record_eval("accuracy", score=0.95, threshold=0.9)
    assert tracer.last_run.summary().endswith(" | eval=100%")
