# Task 3 gap analysis

The baseline is the existing AgenticETL project and its saved shared/isolated Ollama pair. See [implementation audit](implementation_audit.md) for exact prior run IDs and counterfactual replays. The baseline numeric aggregate covered five metrics, with four reads of the same version field and a single distinct claim.

| Requirement | Existing implementation and evidence | Gap and improvement | Acceptance criterion | Source | Initial status |
| --- | --- | --- | --- | --- | --- |
| Trajectory | JSONL with task and tool events | Add versioning, correlations, provenance, claims and operational evidence | Replay validates recorded evidence without rerunning agents | evaluation/schema.py, workflow/runner.py | Partial |
| Handoffs | 8/8 outer fields, missing outer exchange detected | Check nested requirements, correlation and consumption | Empty nested profile and missing exchange both fail | evaluation/metrics.py | Partial |
| Context | Shared and isolated Ollama pair differed in prompt inputs | Check required reads, payload integrity and capability boundaries | Missing read and nested corruption are detected | workflow/runner.py, evaluation/metrics.py | Partial |
| Coordination | Controlled 5/10/20 registry runs, four scheduling modes | Check consumption, ownership, merge and routing evidence | Fault scenarios assert detection and correct positive runs pass | workflow/runner.py | Partial |
| Redundancy | Identical repeated tool calls detected | Compare semantic operation and input fingerprint across roles | Real redundant cross-agent operation detected without flagging justified retries | evaluation/metrics.py | Partial |
| Consistency | Version claim and optional semantic judge | Compare scoped business claims and bound judge selection | Business contradiction and judge disagreement affect verdict | evaluation/semantic.py, evaluation/metrics.py | Partial |
| Recovery | Controlled rollback and batch resume | Verify independently restored state and attempt budgets | Recovery needs successful retry and verified target | etl/target.py, evaluation/metrics.py | Partial |
| Iteration | Repeated repair fingerprints detected | Make progress and no-iteration status explicit | Repeated/alternating loops detected and termination recorded | evaluation/metrics.py | Partial |
| Efficiency | Tokens, calls and time measured | Add coverage, budget checks and unscored measured status | Over-budget execution cannot display perfect acceptance | evaluation/engine.py, evaluation/metrics.py | Partial |
| Business correctness | SQLite readback matched prepared rows | Check actual SQLite and independent source/manifest assertions | False terminal counts, corrupt values and extra rows fail as applicable | etl/reference.py, etl/target.py | Partial |
| Agents and ETL | Registry and required tools, deterministic bulk work | Label optional decisions, instrument real transforms and clarify specialist responsibilities | Recorded model selection, input and actual outcome | workflow/agents.py, etl/pipeline.py | Partial |
| Experiments | Prior audit executed 28 scenarios with mocked decisions | Add assertions and repeat offline; distinguish live evidence | Positive and negative scenarios match expected outcomes | experiments/runner.py | Partial |
| Real-model and semantic | Historical five-agent runs; judge timed out | Record effective model and attempt configured local matrix | Saved real outputs and judge evidence, or documented blocker | workflow/agents.py, evaluation/semantic.py | Partial |
| Langfuse | Local fallback; no remote observations found during audit | Surface export state and verify receipt independently | Read back actual observations and scores | workflow/telemetry.py | Unverified |
| Demo | Dashboard reads actual artifacts | Surface evidence, outcomes, scenario assertions and limits | Reproducible walkthrough against recorded executions | dashboard/app.py, docs/demo_guide.md | Partial |


## Result after implementation

The [acceptance report](task3_acceptance_report.md) records each verification boundary. The controlled repeat verified all 32 catalog assertions. Independent SQLite readback and source-field checks, nested handoff and context regressions, budget and semantic scoring regressions, and two real Ollama judge fixtures now supply evidence beyond the original audit.

Still open are full business-oracle coverage, context isolation beyond declared artifact slots, all collaboration fault variants, calibrated workload budgets and remote Langfuse delivery.

