# agent-observability

![CI](https://github.com/TushGoel/agent-observability/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Tests](https://img.shields.io/badge/tests-11%20passing-brightgreen)
![License](https://img.shields.io/badge/license-MIT-green)

Trace and measure AI agent execution runs — every model call, tool invocation, and eval score in one span.

Records what an agent run did: model calls, tool calls, eval results, tokens and estimated cost.

---

## The Problem → Solution → Impact

| | |
|---|---|
| **Problem** | Standard observability tools measure service latency and error rates. They don't capture what an AI agent actually *did*: which tools it called, in what order, how many tokens it consumed, and whether its decisions were correct. Without execution-level tracing, debugging a wrong agent answer means re-running it manually. |
| **Solution** | A unified agent span that records every model call, tool invocation, and eval measurement within one execution. Aggregate across runs to see success rate, p95 latency, total estimated cost, and average eval pass rate. |
| **Impact** | A per-run record that answers not just "did it succeed?" but "what did it do?" |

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
    F --> G[tracer.aggregate → AggregateStats<br/>success rate · p95 latency · total est. cost · avg eval pass rate]

    H[Export — not included]
```

---

## Usage

```python
from src.tracer import AgentTracer

tracer = AgentTracer(agent_name="support-agent")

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
# [OK] support-agent/a1b2c3d4 | latency=0ms | model_calls=1 | tool_calls=1 | tokens=1,170 | cost=$0.0035 | eval=100%
```

Output above is from a real run (with `run_id="a1b2c3d4"` passed to `start_run` so the ID is stable). `latency` is the wall-clock time of the `with` block, not the sum of the `latency_ms` values passed in, so this snippet shows `0ms`. `eval` is the share of eval spans that passed their threshold, not the raw score.

---

## Aggregate Across Runs

```python
# Continuing from the example above: a second run, then aggregate
with tracer.start_run("Is the checkout error rate elevated?") as run:
    run.record_model_call(provider="bedrock", model="claude-3-haiku",
                          input_tokens=400, output_tokens=100, latency_ms=500)
    run.record_eval(metric_name="classification_accuracy", score=0.70, threshold=0.90)

stats = tracer.aggregate()
print(stats.summary())
# AgentTracer | runs=2 | success=100% | p95=0ms | avg_tools=0.5 | total_cost=$0.0036 | avg_eval=50%
```

---

## Span Types

| Span | Captures |
|------|---------|
| `ModelSpan` | Provider, model, input/output tokens, estimated cost, latency |
| `ToolSpan` | Tool name, arguments, result, latency, success/failure |
| `EvalSpan` | Metric name, score, threshold, passed/failed |
| `AgentSpan` | Root span — wraps all child spans for one complete execution |

Cost is an estimate: total tokens × one blended per-1K-token rate from `_COST_PER_1K` in `src/span.py`. Input and output tokens are priced the same, and models not in the table use a placeholder default of $0.002 per 1K tokens. Check current provider pricing before relying on these figures.

---

## Export (not included)

This repo has no exporter. Runs stay in memory and can be read with `tracer.all_runs()`. Mapping a run to an OpenTelemetry span would need wall-clock start/end times and trace/span IDs in the OTel format; `AgentSpan` records `time.monotonic()` values and a short `run_id`. A sketch of reading the recorded fields (illustrative; `exporter` is not provided):

```python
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
    └── test_tracer.py  # 11 tests covering all span types and aggregation
```

---

## Running Tests

```bash
pip install pytest
pytest tests/ -v
```

---

## Part of the Agentic Infrastructure Stack

| Repo | What it is |
|------|-----------|
| **[production-mcp-server](https://github.com/TushGoel/production-mcp-server)** | Identity, Cedar policy, single-use approvals and a hash-chained audit log around MCP tool calls (Python) |
| **[agent-eval-framework](https://github.com/TushGoel/agent-eval-framework)** | Agent evaluation: accuracy, baseline regression checks, CI gate (Python) |
| **[agent-observability](https://github.com/TushGoel/agent-observability)** | ← You are here: Per-run record of model calls, tool calls, eval scores and estimated cost (Python) |
| **[agent-sop-framework](https://github.com/TushGoel/agent-sop-framework)** | Define and run Standard Operating Procedures for AI agents (Python) |
| **[llm-orchestration](https://github.com/TushGoel/llm-orchestration)** | LLM gateway: failover and round-robin routing, similarity cache, RAG injection (Python) |
| **[rag-patterns](https://github.com/TushGoel/rag-patterns)** | Retrieval: multimodal ingestion, chunking, hybrid search, role-filtered retrieval, evaluation (Python) |
| **[iam-policy-scanner](https://github.com/TushGoel/iam-policy-scanner)** | Scanner that flags over-permissive IAM policies, with SARIF output (Go) |
| **[platform-observability](https://github.com/TushGoel/platform-observability)** | SLO and error-budget tracking, burn-rate alerts, tracing and metrics (Python) |
| **[kafka-patterns](https://github.com/TushGoel/kafka-patterns)** | Kafka producer and consumer patterns and LLM inference telemetry, with simulated clients (Python, Go) |
| **[terraform-patterns](https://github.com/TushGoel/terraform-patterns)** | Terraform modules, remote state with locking, CI/CD gates with production approval |
| **[workflow-orchestration-patterns](https://github.com/TushGoel/workflow-orchestration-patterns)** | CDK stack (Step Functions, SQS, Lambda, DynamoDB) and Python resilience primitives (TypeScript, Python) |

---

## License

MIT
