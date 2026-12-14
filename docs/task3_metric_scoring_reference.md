# Task 3 Metric Scoring Reference

Configuration source: `config/evaluation.yaml:1-4`.

Default values:

- `redundancy_limit`: 0
- `max_retries`: 3
- `max_repair_iterations`: 3
- `budgets`: empty
- `semantic`: false

## Metric summary

| Metric | Implementation | Input/evidence | Formula | PASS | FAIL / no evidence |
| --- | --- | --- | --- | --- | --- |
| Handoff completeness | `evaluation/metrics.py:40-79` | handoff sent/received, contracts, consumption | valid required checks / required checks | all field/correlation/consumption checks pass | missing/duplicate/empty/type/value/version/correlation/consumption failure |
| Context preservation | `evaluation/metrics.py:82-128` | context writes/reads, required fields/findings | 1 - mismatches / fields_checked | no mismatch and at least comparable evidence | mismatch, unauthorized write, missing read/finding or insufficient evidence |
| Coordination | `evaluation/metrics.py:131-177` | completion/dependency/delegation/merge/routing events | 1 - task failures / expected tasks | mandatory tasks, owners and dependencies valid | missing task, wrong owner/order, cycle, bad gate/delegation/merge |
| Cross-agent redundancy | `evaluation/metrics.py:180-211` | operation/tool completions, retries, fingerprints | 1 - duplicate operations / eligible operations | rate <= configured limit | duplicate operations above limit |
| Output consistency | `evaluation/metrics.py:260-281`, `engine.py:24-41` | structured claims plus optional judge | 1 - conflicting claims / distinct claims | no deterministic conflict and optional judge consistent | conflicting claim or semantic contradiction |
| Error recovery | `evaluation/metrics.py:284-322` | failure/retry/terminal/target events | recovered recoverable incidents / recoverable incidents | every recoverable incident recovered/verified or controlled escalation | retry limit, unverified recovery or escalation |
| Iteration efficiency | `evaluation/metrics.py:325-348` | state fingerprints, repair iterations, handoffs | 1 productive/no checks; 0 failed; null no repair | no repeated/regressive state/limit violation | repeated state, regression or exceeded limit |
| Execution efficiency | `evaluation/metrics.py:351-413` | agent/LLM/tool/events, terminal resource evidence | budgets passed / configured budget fields | all known budgets pass | budget exceeded or insufficient evidence |

## Aggregate

Implementation: `evaluation/engine.py:68-88`.

```text
applicable = metrics whose status is not NOT_APPLICABLE
blocking = status in {FAIL, INSUFFICIENT_EVIDENCE}
score list = 0.0 for blocking
             metric.score for applicable metrics with a score
aggregate = sum(score list) / len(score list), or null
coverage = assessed applicable metrics / applicable metrics
success = business_gate and no metric status in blocking
```

NOT_APPLICABLE metrics do not enter the aggregate. MEASURED_ONLY efficiency metrics with no budget have no numeric score and do not enter the denominator. Missing evidence receives zero in the aggregate when the metric is applicable, but no perfect score is available.

The framework does not assign metric weights. Every numerically represented applicable score is equal in the aggregate.

## Status meanings

- `PASS`: no failed checks and valid evidence.
- `FAIL`: failed checks or contradictory evidence.
- `INSUFFICIENT_EVIDENCE`: no comparable evidence or unavailable required evidence.
- `NOT_APPLICABLE`: metric is intentionally irrelevant, such as no failures or no repair iterations.
- `MEASURED_ONLY`: resources were measured but no efficiency budget was configured.
- `WARNING`: schema supports this status, but current metric functions do not routinely emit it.

## Missing evidence behavior

- Empty trajectories raise `ValueError`.
- Mixed execution IDs raise `ValueError`.
- Duplicate event IDs raise `ValueError`.
- Missing source event IDs is captured as a failed dependency or insufficient evidence, depending on metric.
- Unknown context fields are reported as unverifiable.
- Missing numeric resource values prevent budget comparison and produce insufficient evidence.
- Missing optional semantic judge claims do not necessarily fail unless `semantic_required=true`.

## Efficiency fields

`execution_efficiency.actual` includes:

- configured_agents
- unique_agents
- agent_invocations
- repeated_invocations
- tool_calls
- operations
- llm_calls
- input/output/total tokens
- wall, agent and tool duration
- retry_count
- handoff/context bytes
- records_per_second
- peak_memory_bytes
- estimated_cost

Budget names are maximum unless prefixed `min_`. Valid limits must be non-negative numbers. Unknown or unavailable fields are insufficient, invalid budgets raise `ValueError`.

## Business gate

`evaluation/engine.py:43-67` verifies:

- terminal workflow reconciliation;
- required terminal events;
- coordination gate violations;
- optional exact reference;
- optional external reference verifier;
- independent target verification when required.

The business gate is independent of the metric aggregate and can stop a workflow from receiving overall success even when collaboration metrics pass.
