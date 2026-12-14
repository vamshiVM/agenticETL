# Experiment catalog

| Config | Scenario |
| --- | --- |
| normal.yaml | EXP-001 compares the five-agent sequential execution to the baseline |
| incomplete_handoff.yaml | EXP-002 removes required handoff fields |
| context_corruption.yaml | EXP-003 changes the presented dataset version |
| incorrect_order.yaml | EXP-004 schedules loading before prerequisites |
| repeated_source_retrieval.yaml | EXP-005 repeats extraction on the same inputs |
| unnecessary_collaboration.yaml | EXP-006 repeats a supervisor delegation |
| conflicting_outputs.yaml | EXP-007 emits a conflicting dataset claim |
| tool_failure.yaml | EXP-008 triggers two retryable timeouts on the lookup specialist |
| permanent_tool_failure.yaml | EXP-009 exhausts the retry budget |
| agent_failure.yaml | EXP-010 triggers a retryable agent exception |
| excessive_retries.yaml | EXP-011 runs with a retry budget above the evaluation policy |
| non_progressing_loop.yaml | EXP-012 repeats profiling without progress |
| shared_context.yaml, isolated_context.yaml | EXP-013 and EXP-014 compare context modes |
| sequential.yaml, parallel.yaml, conditional.yaml, hierarchical.yaml | EXP-015 through EXP-018 cover the orchestration patterns |
| five_agents.yaml, ten_agents.yaml, twenty_agents.yaml | EXP-019 through EXP-021 cover the three registries |
| valid_alternative.yaml | EXP-022 uses parallel orchestration and isolated handoffs |
| rollback.yaml | EXP-023 fails before the third batch, after dimensions have committed, then resumes from the journal |
| simultaneous_failures.yaml | EXP-024 injects two faults in one parallel stage |
| dataset_scalability.yaml | EXP-025 runs the baseline with 100,000 employee records |
| baseline_comparison.yaml | EXP-026 runs both pipelines on a shared input dataset |
| schema_drift.yaml | EXP-027 renames a required field and adds a new one |
| missing_evidence.yaml | EXP-028 suppresses a required handoff |

YAML settings cover repetitions, seed, size, configuration, orchestration, context, recovery, and trigger targeting. Each repetition gets its own source and database directory. Baseline and agent runs can use the same generated inputs. See implementation status for catalog coverage.

## Strengthened assertions

| Config | Scenario and required result |
| --- | --- |
| nested_handoff.yaml | EXP-029 retains the envelope and removes the meaningful profile payload. Completeness must fail. |
| missing_context_read.yaml | EXP-030 removes the required mapping context read. Context preservation must fail. |
| cross_agent_profile.yaml | EXP-031 performs actual profile work from a second agent. Redundancy must fail. |
| nested_context.yaml | EXP-032 changes nested findings while retaining the dataset version. Context preservation must fail. |

Run `.\.venv\Scripts\python.exe main.py verify-suite` to assert the full configured controlled suite. Use `--records 100` for a small repeat. Every scenario writes expected and actual assertion evidence, with fixture mode and effective record count identified. The verified 100-employee repeat is `results/suite-f382eb55a2ec49af83dacf5fa5192015/summary.json`. The earlier configured-size suite `results/suite-33b2e089218e4745a39f4222510779a4/summary.json` retained two retry-evidence failures and a successful 100,000-employee baseline.

Use `--live` with named scenarios to attempt model-backed verification. For local-only evidence with remote telemetry disabled, set `$env:AGENTIC_ETL_DISABLE_REMOTE_EXPORT = '1'` in PowerShell before running it.

