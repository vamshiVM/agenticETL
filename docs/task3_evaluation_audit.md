# Task 3 Multi-Agent Evaluation Audit

Audit date: 2026-12-11

Scope: multi-agent collaboration and execution evaluation only. No implementation logic was changed during this audit.

## 1. Executive assessment

The project implements a reusable trajectory evaluator and a versioned evidence schema, plus 32 controlled experiment configurations, replay, four orchestration modes and a 5/10/20-agent registry. The current evidence is substantial:

- Fresh local suite: **33 passed, 1 skipped** in 41.62 seconds.
- Skip: opt-in live OpenAI test (`AGENTIC_ETL_LIVE_TEST != 1`) in `tests/test_live.py:9`.
- Controlled suite: `results/suite-dcc564477c6c4353a091f3179c7fd52f/summary.json` records **32 of 32 scenarios verified** at the 100-employee override.
- Real Ollama semantic fixture: `results/semantic-verification-d62e24033794436b9a2b28e411c61a3b.json` verified one consistent and one contradictory claim pair with `qwen2.5:3b`.
- Remote Langfuse: NOT VERIFIED. `results/RUN-267c21374e6f40719b321bcd927e5b65.remote-verification.json` reports zero matching observations and scores.

The implementation is strongest for replayable deterministic scoring and controlled fault evidence. It is not strong enough for a blanket “full Task 3 complete” claim: no workload-calibrated efficiency budgets, no complete process-isolation or full business oracle, partial semantic coverage, no verified remote Langfuse delivery, and limited proof that every real model decision is meaningful or comprehended.

## 2. Evaluation architecture

### Collection and replay

1. `Execution.run()` starts after `run_workflow()` creates an `Execution` in `workflow/runner.py:643`.
2. `Execution.__init__()` creates the root `Recorder` and execution/trace IDs in `workflow/runner.py:31-57`.
3. `workflow/telemetry.py:Recorder.emit()` appends a Pydantic `Event` to `<execution_id>.jsonl` and optionally sends an observation to Langfuse (`workflow/telemetry.py:24-53`).
4. `Event` in `evaluation/schema.py:7-36` defines execution, trace, parent/dependency, correlation, agent/tool, dataset, context, retry, duration, token and summary fields. Version 2 is emitted by `Execution.emit()` at `workflow/runner.py:110-116`.
5. Agent and tool boundaries emit `agent_started`, `llm_generation_started`, `llm_generation`, `tool_started`, `tool_completed/failed`, and completion/failure events in `workflow/runner.py:296-421`.
6. Handoff send/receive, context write/read and consumption are emitted in `workflow/runner.py:321-380`.
7. Final workflow evidence is written in `workflow/runner.py:587-640`; this includes spec, trajectory, JSON result, evaluation JSON, and SQLite metadata.

### Independent replay

`evaluate_saved(root, execution_id, config)` reads only:

- `results/<execution_id>.jsonl`
- `results/<execution_id>.spec.json`
- optional evaluation config overrides

It is implemented in `evaluation/engine.py:100-108`. `main.py:24-59` exposes `python main.py evaluate --execution-id <id>`. The method validates one execution, unique event IDs and Pydantic event values before invoking all eight metrics.

### Agent communication and evidence

- Agent decisions: `workflow/agents.py:29-70` sends an `AgentInput` to the model and validates a `Decision`.
- Actual prompt context: `workflow/runner.py:353-378`.
- Tool authorization: `workflow/capabilities.py:1-31`; unauthorized accesses emit `artifact_access`.
- Operations: `etl/instrumentation.py` and `workflow/runner.py:284-293`.
- Retry events: `workflow/runner.py:411-433`.
- Independent target verification: `etl/verification.py`; wired to the business gate in `evaluation/engine.py:57-65`.

Architecture diagram:

```text
Agent/ETL execution
  -> typed Event emission
  -> JSONL trajectory
  -> saved workflow specification/contracts
  -> Evaluator(Evidence)
       -> 8 deterministic metric functions
       -> optional semantic judge
       -> business gate/reference verifier
       -> aggregate/status/reasons
  -> evaluation.json
  -> metadata.db
  -> CLI / Dashboard / optional Langfuse
```

## 3. Metric implementation

### 3.1 Handoff completeness

**Implementation:** `handoff_completeness()` in `evaluation/metrics.py:40-79`.

**Evidence:** V2 handoff contracts are constructed per dependency edge in `workflow/runner.py:68-93`. Sends and receives share `correlation_id`; receipt is linked to send; consumption is explicitly emitted before prompt submission in `workflow/runner.py:361-378`.

**Validation:** For every configured edge and nested field:

- send and receive must each occur exactly once;
- value must be non-empty;
- send value must equal receive value;
- Pydantic-like primitive type must match;
- `equals` and `minimum` constraints are checked;
- nested slash/dot paths are supported;
- correlation, dataset version, ordering and consumption are checked;
- unexpected exchanges fail if correlated handoffs are enabled.

Score: `valid required checks / total required checks`, otherwise `None`/insufficient or `NOT_APPLICABLE`.

PASS: every field and correlation requirement is valid. FAIL: missing, empty, wrong type/value, duplicate, corrupted, unconsumed or unexpected exchange. Insufficient evidence: no contracts or no comparable evidence.

Successful evidence: clean V2 trajectory in `test_verified_trajectory_and_measured_only` passes; controlled normal scenario `RUN-602dd8b5f31b48128fd763f2eb783ce3`.

Failure evidence: nested missing profile fixture in `test_empty_nested_handoff_is_rejected` fails `findings.profiles`; controlled runs include incomplete/nested handoff scenarios, for example `RUN-7d8434adbb18402b931572edded004f9` and `RUN-40d74bbd5e594bf2b2dbd32e721192ca`.

Limit: mandatory requirements are broad and edge-derived, but do not prove every business field or that the model semantically understood a field.

### 3.2 Context preservation

**Implementation:** `context_preservation()` in `evaluation/metrics.py:82-128`.

**Evidence:** actual context read/write events and payloads are emitted in `workflow/runner.py:341-380`; required reads and findings are part of the workflow specification in `workflow/runner.py:614-625`.

**Validation:** required reads, required fields/findings, immutable field changes, unauthorized context writes, context-read lineage, nested finding provenance and version-keyed state. If no comparable state and no failure, it reports insufficient evidence. Unknown/unmatched fields are not silently scored as preserved.

Score: `1 - mismatches / fields_checked`; null/insufficient when no comparable evidence or unknown fields.

Successful evidence: clean context read and write in the 20-agent acceptance fixture. Corruption evidence: missing mapping context read is rejected by `test_missing_context_is_rejected`; nested policy mismatch in `test_context_corruption_and_contradictions` fails. Controlled runs include `RUN-5a941417cf314ec4b9f3fb58915ec4e5`, `RUN-f7908bfcc80344afa71dc2090c9c5f21`, `RUN-93dfc2d3a86d475496bed77a92443120`.

Limit: tool authorization is separate from process isolation. Shared runtime memory exists; isolation is verified mainly at prompt and declared tool-input boundaries. The evaluator does not enforce OS/container isolation.

### 3.3 Coordination

**Implementation:** `coordination()` in `evaluation/metrics.py:131-177`.

**Evidence:** `agent_completed`, dependency IDs, task owners, delegation, routing, parallel group/merge and artifact access events.

**Validation:** DAG acyclicity, missing dependency IDs, event gates, task completion, task owner, predecessor dependency paths, duplicate or unauthorized delegation, parallel merge completeness and unauthorized artifact access.

Score: `1 - task_failures / expected_tasks` where expected tasks exist. Missing evidence and graph faults fail through explicit checks.

PASS: all required tasks complete through valid owners/dependencies, delegated tasks are allowed and any merge contains the right completions. FAIL: missing task, wrong owner/order, cyclic/missing dependency, gate violation, duplicate/delegation mismatch or invalid merge.

Successful evidence: `test_independent_publication_workflow` and mock workflow matrix `test_mock_workflows` cover sequential/parallel/conditional/hierarchical patterns. Controlled scenario `RUN-502c5667e4704780a14a1dcd36009de7` is a sequential run.

Failure evidence: incorrect-order scenario `RUN-f071f023375f409e88b159aca22a4516` and duplicate/unnecessary collaboration `RUN-9c59fd550ad7433aa89b0f342b2b584d`.

Limit: a valid dependency path does not prove semantic consumption or model comprehension; receipt/consumption evidence is stronger than graph-only validation but still does not prove prompt comprehension.

### 3.4 Cross-agent redundancy

**Implementation:** `cross_agent_redundancy()` in `evaluation/metrics.py:180-211`.

**Evidence:** `operation_completed`, `tool_completed`, agent failures and retry attempts.

**Validation:** operation type/fingerprint/scope or tool/dataset/version/arguments/scope. It excludes:

- v1 schema retry rows;
- retry attempts linked to a prior agent failure;
- purpose `verification` or `required_repeat`.

Duplicates count only comparable operations after exemptions. Score: `1 - duplicate_count / eligible_operation_count`. If no eligible operations, no score; `redundancy_limit` defaults to zero.

FAIL: redundancy rate is above `redundancy_limit`. PASS: no repeat; legitimate retries and verification stay exempt. Missing evidence with no eligible operations is not enough to produce a positive score.

Successful evidence: retry-distinction fixture in `test_redundancy_distinguishes_retries_and_changed_inputs` passes. Failure evidence: repeated source retrieval `RUN-94c584ee34074c94b991c270e55de6d3` and cross-agent profile `RUN-7a11289a576144a984d9d8f6ac39f0f0`.

Limit: fingerprints cover only instrumented operations; duplicate task assignment may exist outside a fingerprint.

### 3.5 Output consistency

**Implementation:** `output_consistency()` in `evaluation/metrics.py:260-281`; optional semantic judge integration in `evaluation/engine.py:24-41`.

**Evidence:** `claims` and `business_claims` in agent completions. Claims are key/dataset scoped. Structured extraction compares numbers/decisions by entity, stage, scope and measure.

Deterministic score: `1 - conflicting_claims / distinct_claims`; no claims means `None`.

Optional judge: only when `semantic=true`, when at least two claims with scope and semantic text exist, the first comparable pair is sent to `judge_claims()`. Contradiction sets score to zero and FAIL. Judge failure sets insufficient evidence if not already a deterministic FAIL.

PASS: no conflicting structured claims and, if selected, judge marks consistent. FAIL: conflict or semantic contradiction. Insufficient evidence: no comparable claims or unavailable judge. Semantic is not invoked when no two claims exist unless `semantic_required` is set.

Successful evidence: real Ollama consistent pair in `semantic-verification-d62e24033794436b9a2b28e411c61a3b.json`. Contradictory evidence: real Ollama pair and `test_context_corruption_and_contradictions`.

Limit: ordinary ETL summaries do not automatically define a rich semantic claim; judge coverage is selective and can miss conflicting mappings or approvals not represented as claims.

### 3.6 Error recovery

**Implementation:** `error_recovery()` in `evaluation/metrics.py:284-322`.

**Evidence:** `agent_failed`, `tool_failed`, `retry_started/completed`, `workflow_completed/failed`, optional `target_verified`, rollback/checkpoint events.

**Rules:** failure incidents are grouped, maximum retry count is checked, recoverable incidents require successful retry and reconciled verified final outcome, permanent incidents require workflow failure/escalation. `independent_target_required` adds target verification.

Score: `recovered_recoverable_incidents / recoverable_incidents`. If no failures:

- workflow completed -> `NOT_APPLICABLE`;
- workflow failed/no recovery -> `INSUFFICIENT_EVIDENCE`.

PASS: recovered incident(s) or controlled permanent termination meets the specific checks. FAIL: retry limit exceeded, recovery unverified or escalation unverified.

Successful evidence: agent/tool failures and rollback in controlled suite; actual runs include agent recovery `RUN-9d9ec208f93349eba4e323f57f94e5d2`, tool recovery `RUN-2f5428a9ff8348d0a0d3e626131551ec`, and rollback `RUN-8d669d967d6c4677a1db7e4bde643fcb`.

Failure evidence: permanent and excessive retry scenarios, including `RUN-48b0cada435043a8953c3c8a45544934` and `RUN-fecd95cafad244388883552b4e0f7c6b`.

Limit: in-process retry and checkpoint restore, not process restart. It does not prove arbitrary rollback artifacts or no duplicate side effects in all fault variants.

### 3.7 Iteration efficiency

**Implementation:** `iteration_efficiency()` in `evaluation/metrics.py:325-348`.

**Evidence:** any event with `state_fingerprint`; repair rows contain `repair_iteration`, and handoff graph is inspected for communication cycles.

**Rules:** repeated `(agent_id, scope, state_fingerprint)` repair states fail, repeated-state count is reported, `progress=regressive` fails, and iteration above `max_repair_iterations` fails.

Score:

- no repair rows: `NOT_APPLICABLE`, score `None`;
- checks fail: `0`;
- productive repair rows and no checks: `1`.

Successful evidence: `test_productive_and_nonprogressing_loops` passes different fingerprints. Failure evidence: repeated fingerprint fails, and controlled `RUN-c0271c0ecbba40d79e995c21cffcd92a`.

Limit: communication-cycle detection constructs a handoff graph but does not show that every cycle is an iteration. Progress remains largely a producer-reported field.

### 3.8 Execution efficiency

**Implementation:** `execution_efficiency()` in `evaluation/metrics.py:351-413`.

**Evidence:** `agent_started/completed`, LLM generations, tool start/completion, retries, handoffs, context reads and terminal workflow duration/records.

**Measured fields:** configured/unique agents, invocations, repeated invocations, tool/LLM calls, input/output/tokens, wall/agent/tool duration, retries, handoff/context bytes, records/second, memory and estimated cost.

Budgets and thresholds:

- configured in `config/evaluation.yaml:1-4`; defaults are `redundancy_limit=0`, retries=3, repair=3, budgets `{}`.
- runtime config can override budgets and retry limits.
- key `name` implies maximum; `min_name` implies minimum.

Score: `budget fields passed / total budget fields`. With no budgets, status is `MEASURED_ONLY`, score `None`. With budgets, unknown required fields cause `INSUFFICIENT_EVIDENCE`; exceeded fields cause `FAIL`. `MEASURED_ONLY` does not mean PASS.

Limit: no default workload-calibrated budgets. Provider omissions leave token totals unknown. Cost only works when pricing is configured.

## 4. Complete scoring mechanism

| Metric | Formula | Range | PASS | FAIL / insufficient |
| --- | --- | --- | --- | --- |
| Handoff | valid checks / required checks | 0–1 or null | no failures, total > 0 | missing/invalid/duplicate |
| Context | 1 - mismatches / checked | 0–1 or null | no mismatches and comparable evidence | mismatch or insufficient evidence |
| Coordination | 1 - task failures / expected tasks | 0–1 or null | no failures | task/dependency/delegation/merge failure |
| Redundancy | 1 - duplicates / eligible operations | 0–1 or null | rate <= limit | rate > limit |
| Consistency | 1 - conflicting claims / distinct claims | 0–1 or null | no conflicts | conflict or semantic contradiction |
| Recovery | recovered recoverable incidents / recoverable incidents | 0–1 or null | recovery/escalation checks pass | unverified recovery or retry exhaustion |
| Iteration | 1/0/None | binary or null | productive repair/no checks | repeated state/regression/exceeding limit |
| Efficiency | budgets passed / budgets | 0–1 or null | all known budgets pass | exceeded budget or insufficient evidence |

The aggregate is not a configured weighted mean:

```text
applicable = status != NOT_APPLICABLE
blocking = FAIL or INSUFFICIENT_EVIDENCE
scores = 0.0 for blocking
        + metric.score for applicable non-null scores
aggregate = sum(scores) / number(scores)
```

Implemented in `evaluation/engine.py:68-88`. `coverage = assessed / applicable_metrics`, with insufficient evidence not assessed. NOT_APPLICABLE metrics are excluded. Any insufficient evidence or FAIL makes overall `success=false`, and business gate failure alone also fails success.

Missing evidence can therefore produce aggregate zero for that metric only. A perfect 1.0 aggregate requires all applicable blocking statuses absent and no business gate failure, but not every Task 3 condition; metric coverage and independent verification matter. The framework does not weight critical metrics separately.

## 5. Evaluation approaches

### 5.1 Trajectory analysis

Implemented by `workflow/telemetry.Recorder` and `evaluation.engine.Evaluator`. Event v2 is documented in `docs/trajectory_schema.md`. Missing required replay evidence is handled through explicit status and failed checks, not as pass.

### 5.2 Programmatic validation

The eight metric functions are deterministic. Configured contracts/spec are in each saved `.spec.json`, and expected terminal references and target verifiers are passed to `Evaluator`. The same trajectory/config produces the same Pydantic and metric results. Tests prove this with saved replay and in-memory replay variants.

### 5.3 Semantic evaluation

`evaluation/semantic.py:judge_claims()` uses OpenAI SDK against `OPENAI_BASE_URL`; model is `SEMANTIC_MODEL` or `OPENAI_MODEL`. Timeout is 90 seconds for localhost and 30 seconds elsewhere. The prompt limits IDs to supplied claims and asks for score, contradiction, evidence IDs and explanation.

Real Ollama evidence is persisted in `results/semantic-verification-d62e24033794436b9a2b28e411c61a3b.json`; both selected claims cited `e1/e2`, and the contradiction verdict was 0.0. This is a real controlled-model fixture, not an application-wide semantic evaluation of all live agent outputs.

## 6. Scenario and orchestration verification

The latest controlled suite is `results/suite-dcc564477c6c4353a091f3179c7fd52f/summary.json`. It ran all 32 catalog YAMLs with fixture decisions and actual scheduler, ETL and SQL. All 32 scenario assertions verified.

Key scenarios:

| Requirement | Scenario/ID | Evidence |
| --- | --- | --- |
| Unnecessary collaboration | `unnecessary_collaboration.yaml`, `RUN-9c59fd550ad7433aa89b0f342b2b584d` | coordination should fail |
| Repeated retrieval | `repeated_source_retrieval.yaml`, `RUN-94c584ee34074c94b991c270e55de6d3` | redundancy should fail |
| Execution loop | `non_progressing_loop.yaml`, `RUN-c0271c0ecbba40d79e995c21cffcd92a` | failed workflow/iteration |
| Shared context | `shared_context.yaml`, `RUN-46d81e7be92246f5a885d8915176c39d` | controlled suite |
| Isolated context | `isolated_context.yaml`, `RUN-cd1838f19c414e88bf8a6b0897440377` | controlled suite |
| Incomplete handoff | `incomplete_handoff.yaml`, `RUN-7d8434adbb18402b931572edded004f9` |
| Conflicting output | `conflicting_outputs.yaml`, `RUN-38addd9e2c4348c0a138eccd260b6623` |

Orchestration implementation:

- Sequential/parallel/conditional/hierarchical dispatch is in `workflow/runner.Execution.dispatch()` at `workflow/runner.py:575-619`.
- Sequential uses `ready[:1]`; parallel gathers ready tasks; hierarchical sorts by supervisor priority; conditional skips duplicates at `workflow/runner.py:325-333`.
- LangGraph invokes dispatch repeatedly at `workflow/runner.py:619-632`.
- Mock workflow test covers five sequential, ten parallel/conditional and twenty hierarchical in `tests/test_workflow.py:17-30`.

Current evidence distinguishes fixture decisions from real model decisions. The controlled suite uses mock decisions. Saved real-model context and count runs exist but are limited and omit complete token usage on timeout attempts.

## 7. 5, 10 and 20-agent configurations

Registries are in `workflow/agents.py:78-105`:

- 5: `extract`, `profile`, `mapping`, `validate`, `load`.
- 10: five specialists plus base roles.
- 20: all listed specialists plus base roles.

The 20-agent registry adds supervisor, recovery, specialists and expanded dependency owners. Not every specialist performs a transformation: some return an inspection/analysis result consumed as context or a mapping prerequisite. The acceptance report explicitly records that specialist transformation ownership remains incomplete.

## 8. Coordination sufficiency

The project can verify that mandatory tasks execute and dependencies exist, and can detect missing events and some incorrect delegation/order/merge behavior. It cannot prove that a model truly understood a handoff solely from event emission. Some responsibility and meaningful-progress checks remain shallow.

Substantial evidence:

- positive: mock workflow tests, normal and sequential/parallel/conditional/hierarchical scenarios;
- negative: incorrect-order, missing handoff/context, duplicate profile, loop and conflicts.

Remaining:

- complete cross-agent responsibility coverage;
- comprehensive merge and routing fault variants;
- proof of progress rather than producer-reported state;
- process-level isolation;
- exhaustive real-model matrix.

## 9. Evaluator verification

Automated test count: **33 passed, 1 skipped**.

The suite includes:

- generic non-ETL workflow: `test_independent_publication_workflow`;
- retry and changed-input redundancy;
- context/consistency corruption;
- productive/non-progressing loops;
- nested handoff/context;
- false business count and efficiency budget;
- independent SQLite source/value/key verification;
- mock workflows for 5/10/20;
- semantic contradiction monkeypatch;
- scoped tool denial;
- Langfuse observation closure.

Test locations: `tests/test_evaluation.py`, `tests/test_task3_acceptance.py`, `tests/test_workflow.py`, `tests/test_contracts.py`.

The live test is skipped. Repeated deterministic evaluation is not yet backed by an explicit test command count beyond replay tests and controlled suite; the implementation uses deterministic calculations and Pydantic validation.

## 10. Deliverable reuse

Reusable packages:

- `evaluation/schema.py`
- `evaluation/metrics.py`
- `evaluation/engine.py`
- `evaluation/semantic.py`

Entry points:

- `Evaluator().evaluate(trajectory, workflow_spec, contracts, reference, config, reference_verifier)`
- `evaluate_saved(root, execution_id, config)`
- CLI `main.py evaluate --execution-id`

It has no import from ETL modules in `evaluation/`; `test_independent_publication_workflow` demonstrates a non-ETL incident/publication-like use. It accepts observed trajectories and optional application-specific reference verifier. It does not itself execute agents.

## 11. Output, dashboard and Langfuse

Generated/stored:

- `<execution_id>.evaluation.json`
- `<execution_id>.jsonl`
- `<execution_id>.spec.json`
- `<execution_id>.export.json`
- `metadata.db` in `workflow/repository.py`

The CLI prints evaluation JSON. The dashboard in `dashboard/app.py:29-185` has 13 views, including all eight metrics via the Evaluation view and specialized Handoff/context, redundancy/iteration, failure/recovery and semantic views. It reads saved JSON artifacts and trajectory files; it is not a static metric table, but historical runs do not all contain V2 evidence.

Remote Langfuse is unverified. The local export adapter and typed child-observation test is implemented, but remote readback proves only that no matching observations/scores existed for historical trace `16e812501d2241a99f237e21b73ceb79`.

## 12. Traceability matrix

| Requirement | Source | Evidence | Status | Gap |
| --- | --- | --- | --- | --- |
| Handoff completeness | `evaluation/metrics.py:40-79` | acceptance tests + nested scenarios | PARTIALLY_IMPLEMENTED | full per-agent invariants |
| Context preservation | `evaluation/metrics.py:82-128` | corruption/missing-read tests | PARTIALLY_IMPLEMENTED | process isolation |
| Coordination | `evaluation/metrics.py:131-177` | mock and controlled schedules | PARTIALLY_IMPLEMENTED | full merge/routing comprehension |
| Redundancy | `evaluation/metrics.py:180-211` | retry, retrieval/profile fixtures | PARTIALLY_IMPLEMENTED | every operation fingerprint |
| Consistency | `evaluation/metrics.py:260-281`, `engine.py:24-41` | structured + real judge fixtures | PARTIALLY_IMPLEMENTED | broader semantic claims |
| Recovery | `evaluation/metrics.py:284-322` | rollback/retry suite | PARTIALLY_IMPLEMENTED | restart/restoration duplicate side effects |
| Iteration | `evaluation/metrics.py:325-348` | repeat and loop fixtures | PARTIALLY_IMPLEMENTED | meaningful progress evidence |
| Efficiency | `evaluation/metrics.py:351-413` | budgets, token/duration data | PARTIALLY_IMPLEMENTED | calibrated default budgets |
| Trajectory analysis | `schema.py`, `telemetry.py`, `engine.py` | replay tests | FULLY_IMPLEMENTED_AND_VERIFIED | no remote trace requirement |
| Programmatic validation | metric functions + tests | 33-test suite | FULLY_IMPLEMENTED_AND_VERIFIED | exhaustive fault variants remain |
| Semantic evaluation | `evaluation/semantic.py` | two Ollama cases | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | broader real-model application evidence |
| Sequential | `runner.py:575-619` | mock and scenario | FULLY_IMPLEMENTED_AND_VERIFIED |
| Parallel | `runner.py:575-619` | mock/real model evidence | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | full concurrency timing proof |
| Conditional | `runner.py:325-333,575-619` | 9/10 conditional run | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | broader routing |
| Hierarchical | `runner.py:575-619` | controlled/real run | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | full delegation semantics |
| 5 agents | `agents.py:78-105` | suite and real/model runs | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | no complete real matrix |
| 10 agents | `agents.py:78-105` | suite and real/model runs | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | provider token gaps |
| 20 agents | `agents.py:78-105` | suite and real/model runs | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | limited meaningful specialist work |
| Reusable evaluator | `evaluation/engine.py`, test | non-ETL unit | FULLY_IMPLEMENTED_AND_VERIFIED | external package not published |
| Langfuse | `telemetry.py`, remote verifier | local adapter + no readback | NOT_VERIFIED | approval and remote receipt |

## 13. Remaining gaps

### CRITICAL

- **No complete independent business oracle.** `etl/verification.py` validates selected retained values and invariants, but not every complex disposition rule independently. An implementation bug in a shared accepted lineage could be reproduced rather than independently contradicted.
  - Improve with independently recomputed source dispositions and full field lineage.
  - Test every manifest rule and deliberately corrupted source/target variant.

### HIGH

- **Efficiency budgets are not workload-calibrated.** The default no-budget mode is measured-only.
  - Add reference workload budgets and fair normalization.
  - Test budgets across 5/10/20 and 100/1000/10000 rows.

- **Remote Langfuse delivery is unverified.**
  - Obtain authorized non-sensitive test trace; read observations, generations, tools, handoffs, scores and comments back.
  - Persist verified receipt instead of “flushed_unverified”.

- **Process and tool isolation is incomplete.**
  - Prompt and operation scopes are recorded, but all agents operate in one process and share Python state.
  - Add sandbox/container-style service boundaries or a strict capability broker.

- **Semantic coverage is shallow for ordinary application claims.**
  - Add exact scope/version claim extraction and broader semantic judge coverage.
  - Test mappings, approvals, rejections and natural-language counts.

### MEDIUM

- **Full handoff/business contracts are not exhaustive.**
- **Alternative routing and merge validation need more faults.**
- **Meaningful progress is partly producer-reported.**
- **Real-model 5/10/20 matrix has timeout/token gaps.**
- **Retry legitimate-side-effect protection is not exhaustive.**

### LOW

- Dashboard has 13 views but not a dedicated aggregate score explanation for every historical report.
- Historical v1/v2 trajectories can be confused by different score policies; docs must continue to label artifacts by schema.
- README/demo language may need exact latest suite IDs.

## 14. Final assessment

| Question | Answer | Evidence |
| --- | --- | --- |
| All eight metrics implemented correctly? | PARTIALLY | source implementation is complete, but several scopes are shallow |
| All eight independently verified? | PARTIALLY | positive/negative tests exist, but real exhaustive proof is incomplete |
| Three approaches implemented and working? | YES | trajectory replay, deterministic rules and real Ollama judge demo |
| Six experimentation requirements satisfied? | PARTIALLY | controlled suite covers them; real-model evidence is uneven |
| Four orchestration patterns working? | PARTIALLY | implementation and tests exist; merge/concurrency proof incomplete |
| 5/10/20 workflows executed? | YES | mock suite and saved real/model evidence |
| Agents coordinating correctly based on actual evidence? | PARTIALLY | graph/tasks and controlled positive evidence are strong; semantic comprehension is not proven |
| Evaluator detects incorrect collaboration? | YES | missing handoff/context, order, loops, conflicts and redundancy fixtures fail |
| Scores reliable and meaningful? | PARTIALLY | formulas are deterministic and evidence-based; missing and uncalibrated areas remain |
| Reusable evaluator? | YES | generic interface and non-ETL tests; external app adapter needs integration demo |
| Dashboard and Langfuse accurate? | PARTIALLY | dashboard reads saved artifacts; Langfuse remote delivery is unverified |
| Ready for demo? | YES | use controlled suite and clearly label limitations |
| Ready to claim full completion? | NO | close critical/high gaps first |

