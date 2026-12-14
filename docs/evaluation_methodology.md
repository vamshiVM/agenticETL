# Evaluation methodology

The evaluator consumes a JSONL trajectory, a workflow specification, expected handoff fields and budgets. The same engine evaluates the non-ETL publication fixture in `tests/test_evaluation.py`. The independent SQLite verifier lives in an ETL-specific adapter and never calls preparation.

| Metric | Evidence and numeric score |
| --- | --- |
| Handoff completeness | Required nested fields must match by type and value. Version 2 also requires a correlated exchange with consumption evidence. Valid divided by required. |
| Context preservation | Match supplied findings to linked writes or received handoffs, check required reads and immutable versions. Matching observed fields divided by observed fields. A missing required read fails acceptance independently. |
| Coordination | Validate causal graph, task dependencies, delegation and validation gating. Tasks without a dependency failure divided by expected tasks. An explicit coordination violation fails acceptance even if task completion is high. |
| Cross-agent redundancy | Compare version/scope/tool arguments or operation semantics/input fingerprint/scope. Exempt justified retry evidence and declared verification. Score is one minus the observed redundant fraction of eligible operations. |
| Output consistency | Compare structured version and business claims by dataset, entity, stage, scope and measure. An explicit comparable semantic pair can be judged when enabled. A semantic contradiction sets the numeric result to zero. |
| Error recovery | Group failures and attempts by incident. Recovery requires a successful retry and independent target evidence for version-2 runs. Recovery score is recovered divided by recoverable when defined. |
| Iteration efficiency | Repeated fingerprints, regression indicators where emitted, and configured caps. No reported repair iterations is NOT_APPLICABLE. An observed violation scores zero and a clean observed repair scores one. |
| Execution efficiency | Measure operations, agents, calls, tokens, duration, communication and throughput. Without a budget the result is MEASURED_ONLY. With a budget, passed divided by configured. Use `min_records_per_second` for a lower-bound example. |

The aggregate includes numeric results and a zero for each blocking metric. An independently required business gate failure adds a zero to the aggregate denominator. Numeric-metric count, denominator, applicable count and coverage are separate. Coverage counts assessed applicable metrics and excludes MEASURED_ONLY and INSUFFICIENT_EVIDENCE. Per-metric detailed check counts are available for handoffs and execution budgets. Overall per-run acceptance requires the business gate and absence of FAIL or INSUFFICIENT_EVIDENCE. Task 3 project acceptance additionally depends on experiment and model evidence.

### Boundaries

Handoff checks cover the declared evidence paths. Consumption records prompt submission and does not prove that a model used a fact in its decision. The SQL/source/manifest verifier checks selected values, invariants, dispositions and actual checksums. It does not independently derive every expected source disposition. The `verify-business --expected` option can take independent target counts and checksums. Verification of a current database is separate from replay of the recorded verification event.

The semantic judge considers only marked claims with the same dataset version and semantic scope. Ordinary free-form decision summaries are retained without automatically sending them to a judge. Set `semantic: true` with the replay configuration to allow judging, and `semantic_required: true` to require evidence. Use `verify-semantic` for two compact real-model cases over controlled claims. The judge does not grant acceptance over deterministic failure.

