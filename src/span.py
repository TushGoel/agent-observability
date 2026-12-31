"""
Agent span — a single unit of work within an agent execution run.

Spans capture everything that happens inside one agent invocation:
  ModelSpan   — one LLM call (tokens, cost, latency, provider)
  ToolSpan    — one tool invocation (name, args, result, latency, success)
  EvalSpan    — one eval measurement attached to a run
  AgentSpan   — the root span: contains all child spans for one complete execution

This is structured like OpenTelemetry spans but specialized for AI agents.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class SpanKind(str, Enum):
    AGENT = "agent"      # root span — one complete execution
    MODEL = "model"      # LLM call
    TOOL = "tool"        # tool invocation
    EVAL = "eval"        # eval measurement


class SpanStatus(str, Enum):
    OK = "ok"
    ERROR = "error"
    TIMEOUT = "timeout"


# Approximate cost per 1K tokens
_COST_PER_1K: dict[str, float] = {
    "claude-3-5-sonnet": 0.003,
    "claude-3-haiku": 0.00025,
    "gpt-4o": 0.005,
    "gpt-4o-mini": 0.00015,
    "default": 0.002,
}


@dataclass
class ModelSpan:
    span_id: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    status: SpanStatus = SpanStatus.OK
    error: Optional[str] = None

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def cost_usd(self) -> float:
        rate = _COST_PER_1K.get(self.model, _COST_PER_1K["default"])
        return (self.total_tokens / 1000) * rate


@dataclass
class ToolSpan:
    span_id: str
    tool_name: str
    arguments: dict[str, Any]
    result: Optional[Any]
    latency_ms: float
    status: SpanStatus = SpanStatus.OK
    error: Optional[str] = None

    @property
    def succeeded(self) -> bool:
        return self.status == SpanStatus.OK


@dataclass
class EvalSpan:
    span_id: str
    metric_name: str
    score: float                    # 0.0–1.0
    passed: bool
    threshold: float
    details: str = ""


@dataclass
class AgentSpan:
    """
    Root span for one complete agent execution.

    Contains all child spans: every model call, tool call,
    and eval measurement made during this execution.
    """
    run_id: str
    agent_name: str
    input: str
    output: Optional[str] = None
    started_at: float = field(default_factory=time.monotonic)
    ended_at: Optional[float] = None
    status: SpanStatus = SpanStatus.OK
    error: Optional[str] = None
    model_spans: list[ModelSpan] = field(default_factory=list)
    tool_spans: list[ToolSpan] = field(default_factory=list)
    eval_spans: list[EvalSpan] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def finish(self, output: Optional[str] = None, error: Optional[str] = None) -> None:
        self.ended_at = time.monotonic()
        self.output = output
        if error:
            self.error = error
            self.status = SpanStatus.ERROR

    @property
    def total_latency_ms(self) -> float:
        if self.ended_at is None:
            return (time.monotonic() - self.started_at) * 1000
        return (self.ended_at - self.started_at) * 1000

    @property
    def total_tokens(self) -> int:
        return sum(s.total_tokens for s in self.model_spans)

    @property
    def total_cost_usd(self) -> float:
        return sum(s.cost_usd for s in self.model_spans)

    @property
    def total_model_calls(self) -> int:
        return len(self.model_spans)

    @property
    def total_tool_calls(self) -> int:
        return len(self.tool_spans)

    @property
    def tool_error_count(self) -> int:
        return sum(1 for s in self.tool_spans if s.status == SpanStatus.ERROR)

    @property
    def eval_pass_rate(self) -> Optional[float]:
        if not self.eval_spans:
            return None
        return sum(1 for e in self.eval_spans if e.passed) / len(self.eval_spans)

    def summary(self) -> str:
        status = f"[{self.status.value.upper()}]"
        eval_str = f" | eval={self.eval_pass_rate:.0%}" if self.eval_spans else ""
        return (
            f"{status} {self.agent_name}/{self.run_id} | "
            f"latency={self.total_latency_ms:.0f}ms | "
            f"model_calls={self.total_model_calls} | "
            f"tool_calls={self.total_tool_calls} | "
            f"tokens={self.total_tokens:,} | "
            f"cost=${self.total_cost_usd:.4f}"
            f"{eval_str}"
        )
