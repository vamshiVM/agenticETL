# Implementation status

| Phase | Implemented files and scope |
| --- | --- |
| 1 | requirements.txt, pyproject.toml, .env.example, etl/generator.py and etl/source.py |
| 2 | etl/transform.py, etl/pipeline.py, etl/target.py, etl/baseline.py, and tests/test_etl.py |
| 3, 7, 8 | workflow/agents.py and workflow/runner.py, with 5, 10 and 20 agent registries, context modes and four schedulers |
| 4 | evaluation/schema.py, workflow/telemetry.py, and the SQLite session repository |
| 5 | evaluation/metrics.py, evaluation/engine.py, evaluation/semantic.py and non-ETL evaluator tests |
| 6 | workflow/faults.py, bounded retries, source checkpoints, transaction rollback, and a SQLite committed-batch journal |
| 9 | YAML runner, 28 scenario definitions, manifest checks, and target checksum comparison |
| 10 | dashboard/app.py with ten views, an opt-in OpenAI integration test, and documentation |

## Baseline verification

The seed-42 datasets were generated through the CLI and loaded into independent SQLite databases. All three runs reconciled source dispositions and verified the target rows inside the load transaction.

| Generated employees | Source rows across five feeds | Target employees | Rejected source rows | Deduplicated source rows | Baseline wall time |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 3,131 | 920 | 287 | 10 | 1.46 s |
| 10,000 | 31,221 | 9,199 | 2,905 | 100 | 2.67 s |
| 100,000 | 312,120 | 91,990 | 28,999 | 1,000 | 26.34 s |

Baseline artifacts live under `results/verify-1000`, `results/verify-10000`, and `results/verify-100000`. These are single runs on the workspace machine with Python 3.13. They measure the deterministic pipeline only.

The final offline Pytest run reported **20 passed, 1 skipped** on Python 3.13. The skip is the credentialed OpenAI test. The suite verified committed-batch resumption from actual SQLite state, including skipped committed writes and a rejected mismatched plan. The orchestration tests mocked model decisions while executing real ETL and storing real local trajectories.

All 28 experiment configurations parsed. All ten Streamlit views rendered headlessly against a saved baseline result and a saved trajectory from a mocked-agent test. The OpenAI and Langfuse client interfaces loaded locally. Live API behavior requires credentials.

`VERIFY-BASELINE-FINAL` ran through the experiment and comparison CLI. Its 1,000-employee dataset matched all 151 manifest dispositions. The evaluation CLI replayed `RUN-250d2dbb132f47d8ab80a454a106d6a9`, an explicitly mocked-agent test trajectory, and returned a passing business gate and successful evaluation.

## Scope still open

- An evidence-backed comparison of live agent architectures across the scenario catalog.
- Exhaustive evaluator boundary and false-positive testing, along with verification of all fault variants.
- Stronger ground-truth outcome adapter and full lineage across transformed artifacts. The manifest checker compares expected and actual dispositions after execution.
- Process restart and operator-driven resume by execution ID. The current committed-batch checkpoint is reused during bounded retries in the same workflow execution.
- Further tool instrumentation and specialist ownership of more bulk transformations. Most specialist tasks currently produce analysis used by the mapping and validation stages.
- Richer dashboard comparisons, including statistically matched comparisons over repeated executions.
- Python 3.12, OpenAI, and remote Langfuse verification depend on interpreter and credentials availability.

## Task 3 strengthening

The new versioned evaluation policy, nested contracts, operation evidence, application-scoped inputs and SQLite verification are documented in the [acceptance report](task3_acceptance_report.md). The rows above describe the original delivery. The acceptance report records current test evidence, controlled scenarios and provider limitations.

| Phase | Observed progress |
| --- | --- |
| Acceptance-critical evaluation | Nested handoff and context-read checks, business counts, independent SQLite adapter and score coverage. Baseline and regressions executed. |
| Collaboration evaluation | Operation fingerprints, bounded retries, target-backed recovery, iteration reporting and optional budgets. False-positive limits are listed in the acceptance matrix. |
| Agents and orchestration | Authorized tool inputs and tracked decision provenance. Existing roles and scheduler remain in place. Specialist transformation ownership is incomplete. |
| Experiments | 32 controlled scenarios verified at 100 employees after correcting retry consumption evidence. Earlier configured-size failures are retained. |
| Real model | Ollama evidence is separate from fixtures. Both semantic judge cases passed after an earlier unsuccessful run. See acceptance report for model workflow results. |
| Dashboard and external telemetry | New evidence views and local export status. Remote export verification is authorization-blocked. |

Full Task 3 sign-off remains open until the outstanding verification and scope items in the acceptance matrix are resolved.

