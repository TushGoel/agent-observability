# agent-observability

![CI](https://github.com/TushGoel/agent-observability/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Tests](https://img.shields.io/badge/tests-10%20passing-brightgreen)
![License](https://img.shields.io/badge/license-MIT-green)

Trace, measure, and export complete AI agent execution runs — every model call, tool invocation, and eval score in one unified span.

Built on the principle: **you cannot improve what you cannot measure — and for AI agents, output accuracy alone is not enough.** Production agents must be observable at the execution level: which tools were called, how much they cost, how long they took, and whether the agent's judgment was correct.

---

## The Problem → Solution → Impact

| | |
|---|---|
| **Problem** | Standard observability tools measure service latency and error rates. They don't capture what an AI agent actually *did*: which tools it called, in what order, how many tokens it consumed, and whether its decisions were correct. Without execution-level tracing, debugging a wrong agent answer means re-running it manually. |
| **Solution** | A unified agent span that records every model call, tool invocation, and eval measurement within one execution. Aggregate across runs to see success rate, p95 latency, cost per run, and avg eval score. |
| **Impact** | Complete visibility into agent behavior — not just "did it succeed?" but "what did it do?" Built on a production AI agent serving a large customer base, handling a steady stream of real-world incidents every week. |

---

## System Design

```mermaid
graph TD
    A[Agent Execution] --> B[AgentTracer.start_run]

    subgraph AgentSpan
        B --> C[ModelSpan<br/>provider · model · tokens · cost · latency]
        B --> D[ToolSpan<br/>tool name · args · result · latency]
        B --> E[EvalSpan<br/>metric · score · threshold · passed]
    end

    B --> F[AgentSpan.finish]
    F --> G[AggregateStats<br/>success rate · p95 latency · total cost · avg eval]
    G --> H[Export<br/>OpenTelemetry · Honeycomb · Datadog · CloudWatch]
```

---

## Usage

```python
from src.tracer import AgentTracer

tracer = AgentTracer(agent_name="oncall-triage-agent")

with tracer.start_run("What caused the deployment failure in prod?") as run:
    # Record each model call
    run.record_model_call(
        provider="bedrock",
        model="claude-3-5-sonnet",
        input_tokens=850,
        output_tokens=320,
        latency_ms=1240,
    )
    # Record each tool invocation
    run.record_tool_call(
        tool_name="get_deployment_logs",
        arguments={"deployment_id": "d-abc123"},
        result={"root_cause": "connection pool exhausted"},
        latency_ms=340,
    )
    # Attach eval score
    run.record_eval(
        metric_name="classification_accuracy",
        score=0.95,
        threshold=0.90,
    )

print(tracer.last_run.summary())
# [OK] oncall-triage-agent/a1b2c3d4 | latency=1820ms | model_calls=2 |
#       tool_calls=3 | tokens=1,170 | cost=$0.0035 | eval=95%
```

---

## Aggregate Across Runs

```python
# After processing 200+ incidents
stats = tracer.aggregate()
print(stats.summary())
# AgentTracer | runs=247 | success=97.2% | p95=2340ms | avg_tools=3.1 | total_cost=$0.87 | avg_eval=94%
```

---

## Span Types

| Span | Captures |
|------|---------|
| `ModelSpan` | Provider, model, input/output tokens, cost, latency |
| `ToolSpan` | Tool name, arguments, result, latency, success/failure |
| `EvalSpan` | Metric name, score, threshold, passed/failed |
| `AgentSpan` | Root span — wraps all child spans for one complete execution |

---

## OpenTelemetry Export

The span structure mirrors OTLP trace format — drop in an exporter to send to Honeycomb, Datadog, or CloudWatch:

```python
# Production export pattern (swap for your backend)
for run in tracer.all_runs():
    otlp_span = {
        "traceId": run.run_id,
        "name": f"{run.agent_name}/execution",
        "durationMs": run.total_latency_ms,
        "attributes": {
            "agent.total_tokens": run.total_tokens,
            "agent.total_cost_usd": run.total_cost_usd,
            "agent.tool_calls": run.total_tool_calls,
            "agent.eval_pass_rate": run.eval_pass_rate,
        }
    }
    exporter.export(otlp_span)
```

---

## Project Structure

```
agent-observability/
├── src/
│   ├── span.py      # ModelSpan, ToolSpan, EvalSpan, AgentSpan
│   └── tracer.py    # AgentTracer, AggregateStats
└── tests/
    └── test_tracer.py  # 10 tests covering all span types and aggregation
```

---

## Running Tests

```bash
pip install pytest
pytest tests/ -v
```

---

## Part of the Agentic Infrastructure Stack

| Repo | What It Is |
|------|-----------|
| **[agentic-ops](https://github.com/TushGoel/agentic-ops)** | Full production system design — the agent this observes in production |
| **[production-mcp-server](https://github.com/TushGoel/production-mcp-server)** | MCP governance — every tool call logged before execution |
| **[agent-eval-framework](https://github.com/TushGoel/agent-eval-framework)** | Eval scores attached to each agent run via EvalSpan |
| **[llm-orchestration](https://github.com/TushGoel/llm-orchestration)** | LLM gateway — per-provider latency tracked by ModelSpan |
| **[agent-observability](https://github.com/TushGoel/agent-observability)** | ← You are here: unified execution tracing |

---

## License

MIT
