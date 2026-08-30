"""
AgentTracer — trace complete AI agent execution runs.

Records every model call, tool invocation, and eval measurement
within a single agent execution and stores them as a unified trace.

In production, export traces to Honeycomb, Datadog, or any
OTLP-compatible backend. The exporter module handles that translation.

Usage:
    tracer = AgentTracer(agent_name="oncall-triage-agent")

    with tracer.start_run(input="deployment d-abc failed") as run:
        # Record each model call
        run.record_model_call(
            provider="bedrock", model="claude-3-5-sonnet",
            input_tokens=850, output_tokens=320, latency_ms=1240,
        )
        # Record each tool call
        run.record_tool_call(
            tool_name="get_deployment_logs",
            arguments={"deployment_id": "d-abc123"},
            result={"logs": "..."},
            latency_ms=340,
        )
        # Attach eval score
        run.record_eval(metric_name="classification_accuracy", score=0.95, threshold=0.9)

    print(tracer.last_run.summary())
    # [OK] oncall-triage-agent/a1b2c3d4 | latency=1820ms | model_calls=2 |
    #       tool_calls=3 | tokens=1,170 | cost=$0.0035 | eval=95%
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from typing import Any, Generator, Optional

from .span import AgentSpan, EvalSpan, ModelSpan, SpanStatus, ToolSpan


class AgentRunContext:
    """Context object for recording spans within one agent run."""

    def __init__(self, span: AgentSpan) -> None:
        self._span = span
        self._span_counter = 0

    def _next_id(self) -> str:
        self._span_counter += 1
        return f"{self._span.run_id}-{self._span_counter}"

    def record_model_call(
        self,
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        latency_ms: float,
        error: Optional[str] = None,
    ) -> ModelSpan:
        span = ModelSpan(
            span_id=self._next_id(),
            provider=provider,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            status=SpanStatus.ERROR if error else SpanStatus.OK,
            error=error,
        )
        self._span.model_spans.append(span)
        return span

    def record_tool_call(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        result: Any = None,
        latency_ms: float = 0.0,
        error: Optional[str] = None,
    ) -> ToolSpan:
        span = ToolSpan(
            span_id=self._next_id(),
            tool_name=tool_name,
            arguments=arguments,
            result=result,
            latency_ms=latency_ms,
            status=SpanStatus.ERROR if error else SpanStatus.OK,
            error=error,
        )
        self._span.tool_spans.append(span)
        return span

    def record_eval(
        self,
        metric_name: str,
        score: float,
        threshold: float = 0.8,
        details: str = "",
    ) -> EvalSpan:
        span = EvalSpan(
            span_id=self._next_id(),
            metric_name=metric_name,
            score=score,
            passed=score >= threshold,
            threshold=threshold,
            details=details,
        )
        self._span.eval_spans.append(span)
        return span

    @property
    def span(self) -> AgentSpan:
        return self._span


class AgentTracer:
    """
    Tracer for AI agent execution runs.

    Thread-safe: each call to start_run() creates a new independent span.
    Store the tracer instance at application level; runs are per-invocation.
    """

    def __init__(self, agent_name: str) -> None:
        self.agent_name = agent_name
        self._runs: list[AgentSpan] = []

    @contextmanager
    def start_run(self, input: str, run_id: Optional[str] = None) -> Generator[AgentRunContext, None, None]:
        """
        Context manager for one complete agent execution.
        Automatically records finish time on exit.
        Sets status to ERROR if an exception propagates.

        Usage:
            with tracer.start_run("classify this incident") as run:
                run.record_model_call(...)
                run.record_tool_call(...)
        """
        span = AgentSpan(
            run_id=run_id or str(uuid.uuid4())[:8],
            agent_name=self.agent_name,
            input=input,
        )
        ctx = AgentRunContext(span)

        try:
            yield ctx
            span.finish()
        except Exception as exc:
            span.finish(error=str(exc))
            raise
        finally:
            self._runs.append(span)

    @property
    def last_run(self) -> Optional[AgentSpan]:
        return self._runs[-1] if self._runs else None

    @property
    def total_runs(self) -> int:
        return len(self._runs)

    def all_runs(self) -> list[AgentSpan]:
        return list(self._runs)

    def aggregate(self) -> "AggregateStats":
        return AggregateStats(self._runs)

    def clear(self) -> None:
        self._runs.clear()


class AggregateStats:
    """Aggregate metrics across multiple agent runs."""

    def __init__(self, runs: list[AgentSpan]) -> None:
        self._runs = runs

    @property
    def total_runs(self) -> int:
        return len(self._runs)

    @property
    def success_rate(self) -> float:
        if not self._runs:
            return 0.0
        return sum(1 for r in self._runs if r.status == SpanStatus.OK) / len(self._runs)

    @property
    def avg_latency_ms(self) -> float:
        if not self._runs:
            return 0.0
        return sum(r.total_latency_ms for r in self._runs) / len(self._runs)

    @property
    def p95_latency_ms(self) -> float:
        if not self._runs:
            return 0.0
        latencies = sorted(r.total_latency_ms for r in self._runs)
        idx = max(0, int(len(latencies) * 0.95) - 1)
        return latencies[idx]

    @property
    def total_tokens(self) -> int:
        return sum(r.total_tokens for r in self._runs)

    @property
    def total_cost_usd(self) -> float:
        return sum(r.total_cost_usd for r in self._runs)

    @property
    def avg_tool_calls_per_run(self) -> float:
        if not self._runs:
            return 0.0
        return sum(r.total_tool_calls for r in self._runs) / len(self._runs)

    @property
    def avg_eval_score(self) -> Optional[float]:
        scored = [r.eval_pass_rate for r in self._runs if r.eval_pass_rate is not None]
        if not scored:
            return None
        return sum(scored) / len(scored)

    def summary(self) -> str:
        eval_str = f" | avg_eval={self.avg_eval_score:.0%}" if self.avg_eval_score is not None else ""
        return (
            f"AgentTracer | runs={self.total_runs} | "
            f"success={self.success_rate:.0%} | "
            f"p95={self.p95_latency_ms:.0f}ms | "
            f"avg_tools={self.avg_tool_calls_per_run:.1f} | "
            f"total_cost=${self.total_cost_usd:.4f}"
            f"{eval_str}"
        )
