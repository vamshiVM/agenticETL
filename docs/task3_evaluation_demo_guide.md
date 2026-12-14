# Task 3 Evaluation Demo Guide

Use this guide for a multi-agent evaluation demonstration. It intentionally excludes general ETL business explanation.

## Demo environment

Run from `agentic_etl`:

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q tests
```

Expected local result: `33 passed, 1 skipped`.

Main evidence suite:

- `results/suite-dcc564477c6c4353a091f3179c7fd52f/summary.json`
- 32 scenario assertions, all verified with fixture decisions.

## 1. Explain the evaluator

Open:

- `evaluation/schema.py:7-36`: event and metric result schema.
- `evaluation/engine.py:11-98`: replay, business gate and aggregate.
- `evaluation/metrics.py`: eight metric implementations.
- `workflow/telemetry.py:24-53`: JSONL collection.

Explain: execution is recorded once, then `Evaluator` evaluates saved evidence without rerunning agents.

## 2. Replay a saved execution

Command:

```powershell
.\\.venv\\Scripts\\python.exe main.py evaluate --execution-id RUN-602dd8b5f31b48128fd763f2eb783ce3
```

Open:

- `results/RUN-602dd8b5f31b48128fd763f2eb783ce3.jsonl`
- `results/RUN-602dd8b5f31b48128fd763f2eb783ce3.spec.json`
- `results/RUN-602dd8b5f31b48128fd763f2eb783ce3.evaluation.json`

Prove: independent replay reads saved evidence. It does not rerun the workflow.

## 3. Show all eight metrics

Open `evaluation/metrics.py` sections:

- Handoff: `handoff_completeness`, 40-79
- Context: `context_preservation`, 82-128
- Coordination: `coordination`, 131-177
- Redundancy: `cross_agent_redundancy`, 180-211
- Consistency: `output_consistency`, 260-281
- Recovery: `error_recovery`, 284-322
- Iteration: `iteration_efficiency`, 325-348
- Efficiency: `execution_efficiency`, 351-413

Explain each formula and the PASS/FAIL/INSUFFICIENT_MEANING; use `docs/task3_metric_scoring_reference.md`.

## 4. Confirm handoff and consumption

Open `workflow/runner.py:321-380`.

Show:

- paired `handoff_sent`/`handoff_received`;
- shared correlation ID;
- send as receive dependency;
- `dependency_consumed` before prompt submission;
- nested handoff contract in `Execution.__init__`, 68-93.

Demonstrate failure:

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q tests/test_task3_acceptance.py::test_empty_nested_handoff_is_rejected
```

Evidence: nested `profiles` becomes empty and handoff metric returns FAIL.

## 5. Demonstrate context corruption

Commands:

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q tests/test_evaluation.py::test_context_corruption_and_contradictions
.\\.venv\\Scripts\\python.exe -m pytest -q tests/test_task3_acceptance.py::test_missing_context_is_rejected
```

Open `workflow/runner.py:341-365` and `evaluation/metrics.py:82-128`.

Prove: context read differs from context write or required mapping read is removed.

## 6. Demonstrate coordination errors

Open:

- `workflow/runner.py:575-619`
- `evaluation/metrics.py:131-177`
- `experiments/runner.py:1-40`

Saved negative scenarios:

- incorrect order: `RUN-f071f023375f409e88b159aca22a4516`
- missing/nested handoff: `RUN-40d74bbd5e594bf2b2dbd32e721192ca`
- duplicate collaboration: `RUN-9c59fd550ad7433aaefc8a5e1d0b2`

Explain: a workflow cannot pass coordination merely because all tasks finish. The evaluator checks dependencies, owner, merge and routing evidence.

## 7. Demonstrate redundancy and loop detection

Run:

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q tests/test_evaluation.py::test_redundancy_distinguishes_retries_and_changed_inputs
.\\.venv\\Scripts\\python.exe -m pytest -q tests/test_evaluation.py::test_productive_and_nonprogressing_loops
```

Saved evidence:

- repeated retrieval: `RUN-94c584ee34074c94b991c270e55de6d3`
- cross-agent profile: `RUN-7a11289a576144a984d9d8f6ac39f0f0`
- non-progressing loop: `RUN-c0271c0ecbba40d79e995c21cffcd92a`

## 8. Demonstrate recovery

Open `workflow/faults.py`, `workflow/runner.py:411-433`, `evaluation/metrics.py:284-322`.

Run:

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q tests/test_workflow.py::test_injected_transaction_retry
.\\.venv\\Scripts\\python.exe -m pytest -q tests/test_etl.py::test_resume_committed_batches
```

Saved controlled cases:

- agent failure: `RUN-9d9ec208f93349eba4e323f57f94e5d2`
- tool failure: `RUN-48b0cada435043a8953c3c8a45544934`
- rollback: `RUN-8d669d967d6c4677a1db7e4bde643fcb`
- excessive retry: `RUN-fecd95cafad244388883552b4e0f7c6b`

Explain: no-failure workflows are NOT_APPLICABLE to successful recovery; they are not proof of recovery.

## 9. Demonstrate shared versus isolated context

Open:

- `workflow/capabilities.py`
- `workflow/runner.py:341-365`
- saved suite shared/isolated scenarios.

Use the suite:

- shared: `RUN-46d81e7be92243f8e`
- isolated: `RUN-cd1838f19c414e88bf8a6b0897440377`

Compare exact landing inputs, target checksums and execution efficiency metrics.

Earlier real Ollama pair:

- shared `RUN-b103370ae1284c07917574446087148c`
- isolated `RUN-1703a74d09a8421a93caf0c1ea0b100f`

Explain limitation: tool slots and prompt context are restricted, but this is not an OS/container boundary.

## 10. Demonstrate orchestration patterns

Open `workflow/runner.py:575-619`.

Saved/mock evidence:

- sequential: `RUN-502c5667e4704780a14a1dcd36009de7`
- parallel: `RUN-21ed8791a18841d28487df4c9036f8de`
- conditional: `RUN-5ac691c207ff485491d559f861d90a5e`
- hierarchical: `RUN-ca90b76e196946119945a2ab7f5c13b9`

Run the mock matrix:

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q tests/test_workflow.py::test_mock_workflows
```

Explain:

- mock = fixture decision, real scheduler/ETL/SQL;
- real model = live provider decision source;
- parallel evidence should show a `parallel_group_started` and merge in the trajectory.

## 11. Demonstrate 5, 10 and 20 agents

Open `workflow/agents.py:78-105`.

Saved suite runs:

- five: `RUN-792b29dde43742c98eda4a360e10cf9e`
- ten: `RUN-cbe06bac394d477fb5fa0a762d3409d9`
- twenty: `RUN-89a6ee4c74e14869a997072a2a9b8056`

Run:

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q tests/test_workflow.py::test_registry
```

Explain that specialist roles are meaningful where they produce inspection results, but some remain defined as placeholders or analysis feeding core stages.

## 12. Demonstrate the dashboard

Command:

```powershell
.\\.venv\\Scripts\\python.exe -m streamlit run dashboard/app.py
```

Open 13 views. Important:

- Evaluation: business gate, success, coverage and all metrics.
- Trajectory: event timeline and handoff graph.
- Failure and recovery.
- Handoff and context.
- Redundancy and iteration.
- Semantic evaluation.
- Agent/context/orchestration/comparison views.

Show that files loaded are the saved run JSON/evaluation/JSONL files.

## 13. Demonstrate semantic evaluation

Run:

```powershell
.\\.venv\\Scripts\\python.exe main.py verify-semantic
```

Open `results/semantic-verification-d62e24033794436b9a2b28e411c61a3b.json`.

Explain it contains two real Ollama `qwen2.5:3b` cases. It proves the judge interface and verdict parsing, not complete semantic coverage of the application.

## 14. Demonstrate independent deliverable reuse

Run:

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q tests/test_evaluation.py::test_independent_publication_workflow
```

Open `test_evaluation.py:14-26`. Explain the evaluator receives generic events and contracts, with no ETL-specific call.

## 15. Langfuse limitation

Do not claim remote delivery.

Open:

- `workflow/telemetry.py`
- `workflow/remote_verification.py`
- `results/RUN-267c21374e6f40719b321bcd927e5b65.remote-verification.json`

The receipt reports zero observations and scores for trace `16e812501d2241a99f237e21b73ceb79`. A local SDK export closure test exists, but remote delivery is not verified.

