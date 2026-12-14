# AgenticETL implementation audit

## Scope and conclusion

This is an audit of the existing implementation. No workflow, evaluator, test, configuration, or application source was edited. Evidence comes from source inspection, existing run artifacts, read-only checks, the existing test suite, and explicitly mocked experiment runs in disposable directories. The successful five-agent trajectories show real model decisions through the OpenAI Python SDK. AgenticETL was configured locally for Ollama, and the successful artifacts themselves do not record the effective provider or model identifier. They do not establish that OpenAI-hosted generation succeeded.

**Conclusion.** The evaluator is reusable and can detect several injected defects from trace evidence. The two scores of **1.0** mean that five narrow numeric checks scored perfectly. They provide no numeric assessment of loop efficiency, execution efficiency, or recovery. The five-agent path has a fixed dependency graph and one required tool per agent. It allows limited LLM-driven inspection, mapping aliases, and, with larger registries, supervisor prioritization. The audited runs used only the five required tools.

### Evidence and status definitions

The matched runs use the same landing dataset checksum beginning `80ac07e40fe7e75f`, the same five-agent sequential graph, and the same four reported target checksums. Each has `status=completed`, `reconciled=true`, and an evaluation with `business_gate=true` and `success=true`. Both processed 3,131 source records. They report 10 departments, 920 employees, 993 salary facts, 911 attendance facts, 287 rejected records, 10 duplicates and 20 repaired records. This is one observed run per context, so wall time is descriptive.

| Evidence | Shared | Isolated |
| --- | --- | --- |
| Run ID | `RUN-267c21374e6f40719b321bcd927e5b65` | `RUN-2f18ee79a2c347569bb61b8298aad25e` |
| Model input tokens | 3,162 | 1,813 |
| Model output tokens | 640 | 682 |
| Total reported tokens | 3,802 | 2,495 |
| Wall time | 90.93 s | 97.78 s |
| Measured tool time | 1.273 s | 1.297 s |
| Agent starts / generation events / tool starts | 5 / 5 / 5 | 5 / 5 / 5 |
| Handoff envelopes | 5,766 bytes | 5,766 bytes |

Input tokens fell by 1,349 (42.7%) in the isolated run, and total tokens fell by 1,307 (34.4%). These are provider-reported counts. For each run, the trace is `results/<ID>.jsonl`, the policy and contracts are `results/<ID>.spec.json`, and the result and scored report are `results/<ID>.json` and `results/<ID>.evaluation.json`. The earlier shared run `RUN-e19df378426145a9a9bdebaa01b46f35` was excluded from the paired comparison.

| Status | Meaning |
| --- | --- |
| FULLY_IMPLEMENTED | The stated, scoped behavior is supported by source and verified evidence. |
| PARTIALLY_IMPLEMENTED | A working path exists with material gaps in scope or validity. |
| NOT_IMPLEMENTED | The stated capability is absent. |
| NOT_VERIFIED | A code path exists, but its claimed behavior lacks execution evidence. |

Priorities are P0 for acceptance-critical correctness or evidence, P1 for material evaluation limitations, and P2 for secondary improvements.

## 1. Genuine LLM participation and tool selection

- **Requirement** Verify whether agents choose tools dynamically.
- **Current implementation** `openai_decider` calls Chat Completions through `AsyncOpenAI` and parses a Pydantic `Decision`. A loopback server receives a response schema with a tool enum. The workflow supplies `required_tool` and a small allowlist. Four roles can optionally inspect once, after which the allowlist narrows to the primary tool. Other roles have a singleton tool choice. Mapping can supply approved aliases and the supervisor can propose task priority. The scheduler determines enabled tasks and their dependencies.
- **Relevant file and function** `workflow/agents.py` · `openai_decider`, `Decision`, `AgentInput`, `registry`. `workflow/runner.py` · `Execution.worker`, `dispatch`, `tool`.
- **Actual execution evidence** Both compared runs chose and executed `extract → profile → approve_mapping → validate → load`, with one generation per agent. Earlier local run `RUN-5f608957ace549d9b22d3a622c414db2` selected `discover`, then proposed `inspect_mapping` from the extraction agent and failed the allowlist. The offline regression test also exercises an optional discovery followed by extraction.
- **Implementation status** PARTIALLY_IMPLEMENTED.
- **Identified limitation** Real model invocation is present, but it mostly ratifies a fixed required path. The LLM does not choose or order individual ETL transformations. A singleton request tests structured output and instruction following rather than choice between candidate tools. OpenAI-hosted generation is unverified.
- **Recommended improvement** Label mandatory tools and model-controlled decisions separately. Measure optional inspection, alias decisions, and supervisor ranking effects on genuinely ambiguous inputs. Persist effective provider, model and selection alternatives.
- **Priority** P1.

## 2. Complete agent inventory and actual responsibilities

- **Requirement** Identify every agent, its available tools, actual responsibility and selection mechanism.
- **Current implementation** Roles 1–5 are always present. Roles 6–10 are added for 10 agents and roles 11–20 for 20 agents. The first named tool is mandatory. Alternative tools are preliminary inspections. Singleton roles still go through the decision client.
- **Relevant file and function** `workflow/agents.py` · `BASE`, `SPECIALISTS`, `registry`. `workflow/runner.py` · `Execution.tool`, `worker`, `dispatch`.
- **Actual execution evidence** The matched real-model trajectories cover roles 1–5. Existing tests and the controlled scenario matrix cover all registry sizes with mocked model decisions and real tool dispatch.
- **Implementation status** FULLY_IMPLEMENTED for the role registry and invocation mechanism.
- **Identified limitation** Several specialist names suggest responsibility for transformations that they only inspect, describe, or count. The evidence for larger configurations comes from mocked decisions.
- **Recommended improvement** Align role descriptions with the executed operations and expose the role-to-tool relationship in run reports.
- **Priority** P1.

| # | Agent ID and name | Available tools | Actual responsibility and selection |
| ---: | --- | --- | --- |
| 1 | `extract` Source Discovery and Extraction | `extract`, `discover` | Read all sources and calculate source checksums, schemas and row counts. Optional discovery may precede required extraction. |
| 2 | `profile` Data Profiling | `profile`, `inspect_schema` | Profile existing frames for row counts, columns, missing cells and exact duplicates. Optional schema inspection. |
| 3 | `mapping` Mapping and Transformation | `approve_mapping`, `inspect_mapping` | Optional observed/canonical schema inspection. Approve validated aliases, write the plan, and call deterministic `prepare` for row transformations, validation and update strategy. |
| 4 | `validate` Data Validation | `validate`, `inspect_rules` | Optionally inspect rejection counts. Assert prepared lineage reconciliation and set the validation marker. Individual rules were applied in preparation. |
| 5 | `load` Target Loading | `load` | Required singleton. Check validation marker, execute SQLite write and readback, emit transaction and optional checkpoint events. |
| 6 | `schema` Schema Mapping | `inspect_schema` | Singleton inspection of observed and canonical columns and the approved alias dictionary. |
| 7 | `duplicates` Deduplication | `inspect_duplicates` | Singleton duplicate business-key counts. Conditional scheduling can skip it when no duplicate keys are detected. Row disposition occurs in `prepare`. |
| 8 | `lookup` Lookup and Enrichment | `inspect_references` | Singleton membership checks for manager and department IDs. No independent enrichment output. |
| 9 | `reconcile` Data Reconciliation | `reconcile` | Singleton reruns in-memory lineage reconciliation and reports the stored target counts. SQL value readback happens inside `load`. |
| 10 | `supervisor` Workflow Supervisor | `delegate` | Singleton tool with LLM-generated task ordering. Hierarchical dispatch uses that order only among ready tasks. It cannot add tasks or override dependencies under normal operation. |
| 11 | `monitor` Source File Monitoring | `discover` | Singleton one-time source discovery with checksums calculated internally. No continuous file watcher. |
| 12 | `missing` Missing Value Analysis | `inspect_missing` | Singleton returns the missing-count subset of the cached profile. |
| 13 | `types` Data Type Conversion | `inspect_types` | Singleton counts dates that cannot be parsed for configured fields. It leaves data conversion to preparation. |
| 14 | `expression` Expression Transformation | `expression_rules` | Singleton returns a static list of three expression rules. It applies no rows. |
| 15 | `joiner` Joiner Transformation | `inspect_keys` | Singleton returns expected key fields and static fanout policy. Actual analytics joins happen elsewhere. |
| 16 | `aggregation` Aggregation | `aggregate` | Singleton runs real analytics over prepared targets. In smaller graphs, `Execution.run` calculates analytics outside an agent tool. |
| 17 | `rules` Business Rule Validation | `inspect_rules` | Singleton counts prepared rejects by rule. |
| 18 | `updates` Update Strategy | `inspect_updates` | Singleton counts prepared lineage updates. Actual update application happens in `prepare`. |
| 19 | `recovery` Error Recovery | `checkpoint` | Singleton copies source snapshots and verifies checksums. The workflow and loader implement retry and restore behavior. |
| 20 | `report` Audit and Reporting | `report` | Singleton returns existing target counts and total source records after reconciliation and aggregation. |

## 3. Independent ETL transformation tracing

- **Requirement** Verify whether Expression, Lookup, Joiner, Sorter, Filter, Router and Aggregator are independently traced.
- **Current implementation** Only top-level tool calls pass through `run_tool`. Preparation does string and date normalization, key grouping, reference checks, row rejection/routing and updates. Analytics executes joins, sorting, ranking and aggregation. The named helpers in `etl/transform.py` are ordinary Python functions and do not create events. Several named helpers are not on this workflow's call path.
- **Relevant file and function** `workflow/runner.py` · `Execution.run_tool`, `tool`, `run`. `etl/pipeline.py` · `prepare`, `validate`. `etl/analytics.py` · `summarize`. `etl/transform.py` · `expression`, `lookup`, `joiner`, `sorter`, `filter_rows`, `router`, `aggregator`.
- **Actual execution evidence** Each compared trajectory has exactly five `tool_started` events. Both results have analytics outputs. No events in the pair separately identify an Expression, Sorter, Filter, Router, Lookup, Joiner or Aggregator operation. In the 20-agent source path, the coarse `aggregate` and reference/key inspection calls can be traced. The inner joins and aggregations remain uninstrumented.
- **Implementation status** NOT_IMPLEMENTED for independent transformation-level telemetry.
- **Identified limitation** `expression_rules` and `inspect_keys` are descriptive tools. The real pandas calls in `summarize` and deterministic transformations in `prepare` are invisible to operation-level latency, redundancy and lineage evaluation. Defined helpers do not imply they execute.
- **Recommended improvement** Instrument existing real transformations with child spans, inputs and output fingerprints, row counts and deadlines. Keep inspection spans distinct from transformations. There is no need to migrate bulk processing into the LLM.
- **Priority** P1.

## 4. Exactly eight handoff requirements and four context checks

- **Requirement** Explain what is actually counted and validated.
- **Current implementation** Each dependency edge has the same contract. A populated `findings` dictionary and populated `dataset_version` string must be present, have the recorded send and receive values match, and satisfy the expected runtime type. The context evaluator compares fields in read events to recorded writes for the corresponding `context_version`.
- **Relevant file and function** `workflow/runner.py` · `Execution.__init__`, `worker`, `run`. `evaluation/metrics.py` · `handoff_completeness`, `context_preservation`.
- **Actual execution evidence** Every edge below contributes exactly two checks. Both runs report 8/8. Four context reads compare the same field name, `dataset_version`, at four context versions.
- **Implementation status** PARTIALLY_IMPLEMENTED.
- **Identified limitation** The fields within `findings` have no per-edge schema. The handoff evaluator does not independently validate version truth, nested values or meaning. Context evaluation does not check whether findings, schemas, counts, approvals, aliases or other required state were preserved, nor does it independently require a context read per agent. The recorder only supplies the dataset version as state.
- **Recommended improvement** Define nested typed edge contracts and required context snapshots. Compare integrity hashes plus domain invariants against independent evidence. Check mandatory read presence and linkage.
- **Priority** P0.

| Edge | Two required fields | Findings keys present in these runs, outside nested validation |
| --- | --- | --- |
| extract → profile | `findings: dict`, `dataset_version: str` | `dataset_version`, `schemas`, `source_counts` |
| profile → mapping | `findings: dict`, `dataset_version: str` | `profiles` |
| mapping → validate | `findings: dict`, `dataset_version: str` | `mapping_id`, `aliases` |
| validate → load | `findings: dict`, `dataset_version: str` | `validated`, `rejected` |

| Context read | Compared key | Recorded write |
| --- | --- | --- |
| profile at context version 1 | `dataset_version` | extract |
| mapping at context version 2 | `dataset_version` | profile |
| validate at context version 3 | `dataset_version` | mapping |
| load at context version 4 | `dataset_version` | validate |

Extraction starts before the dataset version is available, and the final load write has no downstream reader. All four matches use the same dataset checksum value.

## 5. Completely missing handoffs

- **Requirement** Detect an expected exchange even when both event records are absent.
- **Current implementation** The evaluator iterates the expected contract edges, looking up sends and receives by source and target. Missing either side causes both required fields to fail for that edge. The runner derives contracts from dependencies and excludes edges of explicitly skipped optional tasks.
- **Relevant file and function** `evaluation/metrics.py` · `handoff_completeness`. `workflow/runner.py` · `Execution.__init__`, `worker`, `run`. `tests/test_contracts.py` · `test_evaluator_uses_observed_trajectory`.
- **Actual execution evidence** The existing `missing_handoff` test skips both events and asserts FAIL. The `incomplete_handoff` test removes `findings` from both events and also asserts FAIL.
- **Implementation status** FULLY_IMPLEMENTED for missing required contract edges.
- **Identified limitation** Multiple exchanges on an edge collapse to the last send and receive independently. There is no send/receive correlation-ID or dependency validation in this metric. Undeclared edges and a missing or empty contract can evade checks. Missing evidence cannot distinguish a delivery failure from telemetry loss.
- **Recommended improvement** Require a complete expected contract manifest and correlate individual exchanges by ID. Report absent events separately from invalid payloads and delivery failures.
- **Priority** P1.

## 6. Output consistency and conflicting agent outputs

- **Requirement** Detect contradictory facts from multiple agents.
- **Current implementation** The deterministic comparison keys claims by `(event.dataset_version, claim_name)`. Matching values merge to a distinct fact. The current runner supplies just one structured claim, `dataset_version`, copied from workflow state at each completion. Natural-language summaries are different evidence and are not checked by default.
- **Relevant file and function** `workflow/runner.py` · `Execution.worker`. `evaluation/metrics.py` · `output_consistency`. `tests/test_contracts.py` and `tests/test_evaluation.py`.
- **Actual execution evidence** Five completions × one repeated identical claim yields one distinct fact and zero conflicts in both runs. The workflow conflict test replaces one reported dataset value while retaining the event dataset identity and detects FAIL. The generic unit test compares contradictory `count` claims.
- **Implementation status** PARTIALLY_IMPLEMENTED.
- **Identified limitation** The normal agent decision schema has no typed business claims. Contradictory mappings, counts, rejection assertions or summaries can pass whenever these are absent from `claims`. Changing the version scope can hide contradictions. Conversely same-version same-name claims for different business scopes can be compared incorrectly.
- **Recommended improvement** Require evidence-backed structured claims for key business assertions and compare by dataset, entity, measure and scope. Report claim coverage and require enough independent producers.
- **Priority** P0.

## 7. Shared versus isolated context

- **Requirement** Verify distinct prompt implementations and isolation boundaries.
- **Current implementation** Shared mode snapshots `dict(self.findings)`; isolated mode builds a dictionary only from direct dependency handoffs. Both modes receive the globally derived dataset version, fixed business rules and task-specific shared metadata through the same execution object. All tool methods run inside that same object and use `self.frames`, `self.profiles`, `self.prepared`, `self.targets` or other shared members. Mapping alias choices are generated directly from global frames. There is no independent state store, process or capability enforcement per agent.
- **Relevant file and function** `workflow/runner.py` · `Execution.worker`, `tool`, `dispatch`. `workflow/agents.py` · `AgentInput`, `openai_decider`.
- **Actual execution evidence** Shared read scopes are profile=`extract`; mapping=`extract,profile`; validate=`extract,mapping,profile`; load=`extract,mapping,profile,validate`. Isolated reads are profile=`extract`; mapping=`profile`; validate=`mapping`; load=`validate`. The smaller isolated prompt scope corresponds to fewer input tokens.
- **Implementation status** PARTIALLY_IMPLEMENTED.
- **Identified limitation** The model is not given arbitrary Python state access, but isolated agents indirectly access global data and work through their tools. The isolation guarantee applies to findings injected into prompts, not to orchestration, persistence or tool execution. Shared mode can still pass findings in the prompt when an explicit handoff is missing.
- **Recommended improvement** Document the current behavior as prompt-scope isolation. If strict isolation is required, bind each tool to a validated per-agent input snapshot and explicit artifact references. Record prompt and artifact access separately.
- **Priority** P0.

## 8. Why handoff bytes are identical

- **Requirement** Explain equal bytes despite different token use.
- **Current implementation** Both modes emit one `handoff_sent` envelope per dependency. The metric sums UTF-8 byte lengths of serialized Pydantic event envelopes, including metadata. It excludes `handoff_received`, prompt text, context reads, and shared findings copied into prompts. Prompt usage comes separately from the model provider.
- **Relevant file and function** `workflow/runner.py` · `Execution.worker`. `evaluation/metrics.py` · `execution_efficiency`.
- **Actual execution evidence** Both runs report 5,766 bytes over the same four edges. Stable event field widths and equivalent payload structures, including fixed-length run-specific mapping IDs, account for the matched envelope sizes. Shared sent 3,162 input tokens; isolated sent 1,813.
- **Implementation status** FULLY_IMPLEMENTED for the stated envelope byte count.
- **Identified limitation** The dashboard label can be mistaken for total communication or context cost. It measures event serialization overhead as well as payload and excludes contextual information reintroduced via prompts.
- **Recommended improvement** Report explicit payload bytes, envelope bytes, injected context bytes, history replay bytes and prompt tokens as distinct measures.
- **Priority** P1.

## 9. Iteration and execution efficiency

- **Requirement** Explain PASS/null and validate thresholds.
- **Current implementation** Iteration checks repeated fingerprints among repair iterations and compares iteration number with `max_repair_iterations`. A communication cycle is reported as a Boolean and does not affect status. Execution efficiency counts signal events, calculates durations and token totals, and compares fields against configured `budgets`. Neither function sets a score. With evidence and no failed checks, the generic result helper gives PASS. An unavailable configured measurement returns INSUFFICIENT_EVIDENCE when no other checks fail. Pricing requires both pricing inputs and measured tokens.
- **Relevant file and function** `evaluation/metrics.py` · `Evidence.result`, `iteration_efficiency`, `execution_efficiency`, `cross_agent_redundancy`, `error_recovery`. `main.py` · evaluate branch. `workflow/runner.py` · `Execution.run`. `config/evaluation.yaml`.
- **Actual execution evidence** Both runs recorded five state fingerprints and zero repair iterations, with no configured budgets. Saved specs contain only `max_retries=3` and `max_repair_iterations=3`. Both efficiency metrics were PASS/null. The productive-loop test detects repeated fingerprints. The scenario matrix and replay checks below distinguish configured checks from the no-budget default.
- **Implementation status** PARTIALLY_IMPLEMENTED.
- **Identified limitation** PASS can mean no efficiency target was applied, or that only initial state snapshots were seen. There is no default requirement for generation coverage, cost, memory or throughput. Counts assume missing events reflect zero work. Workflow success and timing compliance are independent. The executor accepts repair iteration up to the loop boundary and the evaluator flags tagged iterations over the configured limit. Redundancy defaults to zero tolerance, with no automatic loading of the YAML for plain runs. Retry limit checks look at the maximum failed attempt index, which can miss a successful final attempt above budget.
- **Recommended improvement** Use explicit `MEASURED_ONLY` or NOT_APPLICABLE semantics where no benchmark or repair exists. Validate budget keys, distinguish runtime limits from evaluation limits, and add measurable baseline thresholds before producing efficiency scores.
- **Priority** P0.

## 10. Aggregate score and interpretation

- **Requirement** Explain inclusion, exclusion and relationship to success.
- **Current implementation** The arithmetic mean includes every non-null score unless its status is NOT_APPLICABLE. A FAIL can contribute a non-null score. `success` is separate: the business gate must pass and no metric may have FAIL or INSUFFICIENT_EVIDENCE.
- **Relevant file and function** `evaluation/engine.py` · `Evaluator.evaluate`. `evaluation/metrics.py` · metric functions.
- **Actual execution evidence** Both runs include handoff completeness 1.0, context preservation 1.0, coordination 1.0, cross-agent redundancy 1.0 and output consistency 1.0. Recovery is NOT_APPLICABLE with null; both efficiency metrics are PASS with null. Calculation is `(1+1+1+1+1)/5 = 1.0`.
- **Implementation status** FULLY_IMPLEMENTED for the documented aggregation rule.
- **Identified limitation** 1.0 can coexist with failed checks. Examples include a delegation-only coordination violation with a task-completion score of 1.0, an efficiency budget breach on an unscored metric, or a semantic failure that retains the deterministic score. A single number obscures breadth, criticality and missing coverage.
- **Recommended improvement** Show score denominator and per-metric coverage with the aggregate. Report mandatory gates prominently and distinguish descriptive metrics from scored checks.
- **Priority** P0.

## 11. Business correctness and independent target verification

- **Requirement** Verify the target against an independently defined business outcome.
- **Current implementation** SQLite `finalize` reads the rows for prepared keys, compares each value to the in-memory prepared output, and writes a load audit. The replay gate checks a `workflow_completed` event with `reconciled=true`, required event kinds and reported validation dependencies. Optional `reference` compares fields from the terminal summary to supplied values. The default workflow spec supplies no reference and the evaluator never opens the target DB. The experiment runner performs a separate manifest disposition comparison after evaluation. It does not feed those results back into the business gate.
- **Relevant file and function** `etl/target.py` · `finalize`, `load`, `load_resumable`. `etl/pipeline.py` · `Prepared.reconcile`, `target_checksums`. `evaluation/engine.py` · `Evaluator.evaluate`, `evaluate_saved`. `experiments/runner.py` · `manifest_checks`. `etl/reference.py` · `verify_manifest`.
- **Actual execution evidence** The paired artifacts have identical expected target counts/checksums and validated-then-commit events. These checksums are calculated from prepared rows, not obtained by hashing an independent reference snapshot. The recorded baseline experiment matched 151 row-level manifest dispositions. A read-only current DB check and counterfactual terminal-report replay below distinguish load integrity from acceptance.
- **Implementation status** PARTIALLY_IMPLEMENTED. Independent target-to-business-oracle validation is NOT_IMPLEMENTED in the normal evaluator path.
- **Identified limitation** The loader proves persistence of prepared keys, not correctness of the preparation itself or absence of stale extra rows. The same upstream bug can affect preparation and expected readback. File-level manifest defects are excluded from manifest verification. The replay gate can accept a false terminal target count without a reference. Required events only need to exist under the specified gate logic. The agent called `reconcile` only checks prepared lineage and cached counts.
- **Recommended improvement** Use a reference adapter to independently query and reconcile the target snapshot, including values, expected keys, aggregate invariants, rejected data and obsolete records according to load mode. Require its result in acceptance and record independent evidence IDs.
- **Priority** P0.


## 12. Evidence versus fault injection labels and recovery

- **Requirement** Detect observed violations without reading fault definitions. Explain recovery on the paired runs.
- **Current implementation** The generic evaluator consumes events, workflow expectations, contracts, config thresholds and an optional reference. The event schema and metric engine have no dependency on `Fault` or a scenario's fault type. The runner mutates activity and emits evidence. Recovery groups tool/agent failures by incident, looks for successful retry evidence and terminal reconciliation, and checks reported recoverability and escalation.
- **Relevant file and function** `workflow/faults.py` · `Fault.matches`, `raise_for`. `workflow/runner.py` · `Execution.worker`, `run_tool`, `dispatch`. `evaluation/metrics.py` · `error_recovery` and other metric functions. `evaluation/engine.py` · `Evaluator.evaluate`.
- **Actual execution evidence** The compared trajectories have no `tool_failed` or `agent_failed` events, so recovery is NOT_APPLICABLE. The offline suite saw a real injected write failure and verified rollback and committed-batch resumption in SQLite. The matrix observed successful recoveries for transient tool timeout and agent exception, and FAIL for permanent tool failure and excessive retries. The replay check detected a removed handoff without any scenario label.
- **Implementation status** PARTIALLY_IMPLEMENTED.
- **Identified limitation** The evaluator relies on the trustworthiness and completeness of the runner's self-reported evidence. Some faults inject synthetic evidence, such as an overridden version, a fabricated conflicting claim, or a repeated delegation, without necessarily changing the data or scheduling another agent. The recovery metric accepts terminal reconciliation plus retry events rather than proving undo, restore or integrity itself. A failed workflow with no captured failure events can yield NOT_APPLICABLE.
- **Recommended improvement** Add independent fault-agnostic invariant checks that validate restored values, rollback state and incident boundaries. Mark synthetic claims in the experiment record and test missing or contradictory recovery evidence.
- **Priority** P1.

## 13. Selective semantic evaluation

- **Requirement** Verify the judge and specify when it runs.
- **Current implementation** `Evaluator.evaluate` calls `judge_claims` when effective evaluation config has a truthy `semantic` value and at least two events include `semantic_claim`. Enable it with `evaluate --config` or scenario `evaluation.semantic`. It sends decision summaries, their event IDs and dataset versions to the configured Chat Completions endpoint, validates a Pydantic response, checks cited IDs and requires at least two cited IDs for a contradiction. It keeps deterministic failures, records a semantic finding on success, and can change output-consistency status without updating the numeric score.
- **Relevant file and function** `evaluation/engine.py` · `Evaluator.evaluate`, `evaluate_saved`. `evaluation/semantic.py` · `judge_claims`, `SemanticFinding`. `workflow/runner.py` · `Execution.worker`. `main.py` · evaluate branch.
- **Actual execution evidence** Both saved specs omit `semantic` and their consistency results contain no semantic finding. In an in-memory replay with a mocked judge, the judge received five claims exactly once. A contradiction with judge score 0 produced consistency FAIL, aggregate 1.0 and overall success false. A separate read-only replay used the actual configured loopback model endpoint. The judge timed out with `APITimeoutError`, returned no finding, and output consistency became INSUFFICIENT_EVIDENCE. Successful real-model semantic evaluation remains unverified.
- **Implementation status** PARTIALLY_IMPLEMENTED.
- **Identified limitation** Enablement is selective, but claim selection is broad: the implementation sends all recorded summaries once enabled. It does not group by subject and scope, or select ambiguous comparisons after deterministic checks. The score and final explanation can disagree with status. Judge calls are not collected as original-run generation events and replay writes an evaluation report without sending Langfuse scores.
- **Recommended improvement** Select genuinely comparable claims and use a declared policy for decision thresholds and score integration. Validate findings against grounded examples and trace judge latency, usage, provider and cited claims separately.
- **Priority** P1.

## 14. Langfuse delivery

- **Requirement** Verify remote receipt of agent and tool spans, generations, handoffs and numeric/status scores.
- **Current implementation** The recorder always writes JSONL. If three Langfuse variables are set, it attempts to create observations for workflow, agents, generations, tools and handoff events, using local trace IDs. It attempts categorical status scores and numeric scores for non-null metrics with deterministic IDs, then flushes. Export exceptions disable the client or are swallowed. There is no persisted acknowledgement or upload failure record.
- **Relevant file and function** `workflow/telemetry.py` · `Recorder.__init__`, `emit`, `export`, `finish`. `workflow/runner.py` · `Execution.run`.
- **Actual execution evidence** Both JSONL files have five agent starts, five generation events, five tool starts and four send/receive pairs, plus saved evaluations. A read-only authenticated lookup against the configured Langfuse Cloud project's v2 observations endpoint returned zero observations for each trace ID. The installed SDK's legacy trace and v2 score routes returned HTTP 410. Remote delivery is not established for either run, and an empty result alone cannot distinguish transport, project, recording or trace-routing problems.
- **Implementation status** NOT_VERIFIED for remote ingestion.
- **Identified limitation** Local trace IDs and scores are not remote receipts. The exporter starts each generation observation after the generation has completed, so exported span wall time is not the measured generation duration. Handoff source/target IDs are not explicitly mapped into observation metadata and are not guaranteed recoverable as remote fields.
- **Recommended improvement** Persist export status and SDK errors without credentials. Verify by querying known remote IDs for observation types, parent links, role metadata, latency and score IDs. Use the active SDK/API version and capture generation timing at the call boundary.
- **Priority** P0.

## 15. All 28 experiment scenarios

- **Requirement** Verify the configurations are present, executable and produce behavior matching their stated purpose.
- **Current implementation** Each YAML supplies an experiment definition with optional evaluator settings, injected faults, recovery options and source defect settings. The existing runner generates real sources and writes to scenario-local SQLite and JSONL. It executes agent workflows, the baseline or both. The runner returns results even when a workflow reports `failed`, which is necessary for failure scenarios but does not provide scenario-level assertions.
- **Relevant file and function** `experiments/scenarios/*.yaml`; `experiments/runner.py` · `Experiment`, `run_experiment`, `compare_runs`, `manifest_checks`; `workflow/runner.py` · `run_workflow`.
- **Actual execution evidence** See the per-scenario matrix below. The only substituted component was the agent decision callable. It supplied each required tool, available aliases/delegation and fixed token counts. The generator, orchestrator, evaluator, fault code and SQLite loader executed normally.
- **Implementation status** PARTIALLY_IMPLEMENTED for full experimental validation.
- **Identified limitation** There is no assertion harness that pairs expected fault outcomes with reported detections. Configurations 013 and 014 are separate experiments. The comparison CLI groups by experiment ID and matches baseline to agent via dataset version rather than producing a controlled cross-ID context comparison. Repetitions increment the seed, so they vary the dataset. The 25 configuration exercises one large baseline size rather than a scaling curve or a large agent run. The catalog does not cover every orchestration and count combination, and 5-agent hierarchical is explicitly unsupported. The supplied real model runs are five-agent sequential.
- **Recommended improvement** Add expected assertions and postconditions per scenario, fixed comparison cohorts, and run provenance. Pair shared/isolated and baseline/agent runs on explicit identical input artifacts. Report mocked and model-backed runs separately.
- **Priority** P1.

## 16. Existing automated tests

- **Requirement** Run and report the actual existing suite.
- **Current implementation** The suite includes contract faults, schema drift, baseline and target checks, resumable writes, evaluator behavior, scheduler patterns, and an opt-in model integration test.
- **Relevant file and function** `tests/test_contracts.py`, `test_etl.py`, `test_evaluation.py`, `test_workflow.py` and `test_live.py`.
- **Actual execution evidence** Executed `.\.venv\Scripts\python.exe -m pytest -v --basetemp results/audit-pytest` from the project directory. Python 3.13.0, Pytest 9.2.0 on Windows. **21 passed, 1 skipped in 38.79 s**, exit code 0. The skipped test was `tests/test_live.py::test_openai_workflow`, which requires `AGENTIC_ETL_LIVE_TEST=1`. No hosted model call was enabled.
- **Implementation status** FULLY_IMPLEMENTED for executing and reporting the existing suite.
- **Identified limitation** The tests cover key positive and negative cases but not the depth or completeness of all reported metrics. No existing test establishes paid OpenAI or Langfuse delivery, nested contract rejection, mandatory context-read coverage, independent target acceptance, or all catalog paths. The audit adds no permanent tests.
- **Recommended improvement** Add negative tests for missing whole trace stages, changed business payloads, target/reference mismatch, duplicate event correlation, absent budgets, and Langfuse export errors.
- **Priority** P1.

## 17. Remaining functionality and false-positive risks

- **Requirement** Identify placeholders, missing functionality, misleading passes and insufficient test coverage.
- **Current implementation** Existing evidence supports deterministic ETL, bounded operation selection, replay, shallow contracts, scheduler/DB invariants and several demonstrated fault detections. Remaining risks concern the strength and provenance of evaluated claims.
- **Relevant file and function** `workflow/runner.py` · `tool`, `worker`, `run`. `evaluation/metrics.py` · all metric functions. `evaluation/engine.py` · `Evaluator.evaluate`. `etl/target.py` · `finalize`. `workflow/telemetry.py` · `Recorder`.
- **Actual execution evidence** Counterfactuals below changed only copies of saved events in memory. Original artifacts were kept intact. The scorer accepted a nested empty handoff, an omitted context read and a false terminal target count at aggregate 1.0. A configured budget failure and mocked semantic contradiction also retained aggregate 1.0 while overall success failed.
- **Implementation status** PARTIALLY_IMPLEMENTED.
- **Identified limitation** The criteria currently measure instrumented checks, and a passing metric can have shallow or missing evidence. The static rule/key outputs are inspection placeholders for independent transformation roles.
- **Recommended improvement** Prioritize the acceptance and evidence gaps below before expanding agents or restructuring ETL.
- **Priority** P0.

| Priority | Finding | Recommended acceptance check |
| --- | --- | --- |
| P0 | The business gate trusts locally generated results and events. | Require independent target values and counts, expected rejects and business-rule invariants. Reject incomplete or mismatched loads when authoritative evidence is available. |
| P0 | Perfect scores over narrow schemas can misrepresent coverage. | Publish score denominator, required versus observed facts, policy coverage and mandatory checks. Separate a detected violation from missing evidence and descriptive measurement. |
| P0 | Isolated mode has shared-state tool access. | Document the current prompt boundary or enforce and test strict capability-scoped data access. |
| P0 | Remote telemetry may disappear without a visible failure. | Record export acknowledgement and verify receipt for a named run and project. |
| P1 | Coordination locates completion and dependency paths and detects duplicate delegation, but does not measure quality, necessity or ownership of decisions. | Require agent/role attribution, actual dependency consumption and provenance-backed supervisor choices. Test invalid relationships that retain all completion events. |
| P1 | Redundancy groups identical tool/version/arguments/scope and skips every retry. It misses equivalent work done using different tool names, nested operations and redundant repeated attempts. | Trace stable operation semantics and compare input/output fingerprints. Justify exemptions per retry or verification action. Report denominator and excluded operations. |
| P1 | Iteration evidence is a result hash and repair tag. A cycle flag is informational. | Record progress signals, reasons, retried tasks and contracting states. Distinguish productive exploration, repeated work, and abnormal terminal states. |
| P1 | Configuration uses permissive dictionaries for fault and evaluation settings. Unknown fault names can silently do nothing and unrecognized budget measurements yield missing evidence. | Validate configuration with versioned schemas, positive and negative assertions, and explicit unsupported-combination errors. |
| P1 | Failures are stored in JSON, but the run CLI can exit zero after a failed workflow. | Set a failure exit code for ordinary workflow commands and separate intentional negative experiment outcomes from execution errors. |
| P2 | Local generation events lack provider/model identity and some reported durations and counts reflect only instrumented events. | Log safe model identity and request identifiers, start/end times, execution instrumentation coverage and clock methodology. |

## Controlled read-only replay checks

These checks called the existing evaluator directly on copies of the shared run in memory. The observed `.evaluation.json` file was not rewritten.

| Replay change | Actual result |
| --- | --- |
| Remove both sides of profile → mapping and remove references to the deleted event IDs | Handoff FAIL, 6/8 and score 0.75. Business gate unchanged, aggregate 0.95. |
| Keep both sides of that handoff but replace the nested profile with an empty dictionary under its field name | Handoff passes and aggregate stays 1.0. |
| Remove the mapping context read | Context preservation passes and aggregate stays 1.0. |
| Set `budgets.tokens=1` | Execution efficiency FAIL/null. Aggregate stays 1.0, business gate true, overall success false. |
| Supply an expected terminal target count different from the recorded count | Business gate false, aggregate 1.0. |
| Change only the reported terminal employee count to an invalid number, with default config and no reference | Business gate true and aggregate 1.0. |
| Return a contradiction from a mocked semantic judge with cited events | Consistency FAIL with retained numeric 1.0, aggregate 1.0, overall success false. |

A read-only SQLite connection confirmed the current target counts of 10 / 920 / 993 / 911 for departments, employees, salary and attendance. Each audited execution ID had 2,744 loaded, 90 updated, 287 rejected and 10 deduplicated source lineage rows. This confirms recorded database state and both run IDs' lineage, with no independent validation of every target value. Recomputing handoff envelope sizes yielded 1,672 / 2,262 / 936 / 896 bytes per edge for both runs. The first, second and fourth payload values match exactly. The third differs in run-specific mapping ID.



## Scenario execution matrix

Executed all 28 repository YAMLs once through `experiments.runner.run_experiment` using their configured seed, size, mode, recovery, evaluation and fault settings. Used the installed project interpreter and an in-process mock `decider`; the existing runner was otherwise unmodified. The mock selected the required tool, all available approved aliases and the enumerated supervisor workers. Isolated temporary sources, SQLite databases and output directories were used. The 100,000-employee case ran at full configured size. This check establishes configuration execution and representative deterministic behavior, with no claim that the model can make comparable choices. Counts below are observed agent starts, including retry attempts.

| ID | Scenario | Observed audit outcome |
| --- | --- | --- |
| EXP-001 | Normal | Baseline and 5-agent run completed. Agent evaluation passed. Both manifest checks matched 151 row dispositions. |
| EXP-002 | Incomplete handoff | ETL completed. Handoff completeness FAIL and overall evaluation failed. |
| EXP-003 | Context corruption | ETL completed. Context preservation FAIL and overall evaluation failed. |
| EXP-004 | Incorrect order | Workflow failed after one agent start. Business gate false and coordination FAIL. Missing work also affected other metrics. |
| EXP-005 | Repeated source retrieval | ETL completed. Cross-agent redundancy FAIL. Five agent starts; the fault repeats the tool within extraction. |
| EXP-006 | Unnecessary collaboration | ETL completed with 10 agent starts. Coordination FAIL. The fault repeats delegation evidence, while the work graph still runs each task once. |
| EXP-007 | Conflicting outputs | ETL completed. Output consistency FAIL on the injected version claim. |
| EXP-008 | Temporary tool failure | Completed and passed. Two retries, 12 agent starts, and two parallel merge events. |
| EXP-009 | Permanent tool failure | Workflow failed after three retries. Recovery FAIL and business gate false. |
| EXP-010 | Agent execution failure | Completed and passed after one retry. Six agent starts. |
| EXP-011 | Excessive retries | ETL completed after four retries. Recovery FAIL under the two-retry evaluation budget. |
| EXP-012 | Non-progressing loop | Workflow failed. Iteration efficiency and redundancy FAIL, with coordination and handoff failures from the premature stop. |
| EXP-013 | Shared context | Completed with five agent starts and passing evaluation. |
| EXP-014 | Isolated context | Completed with five agent starts and passing evaluation. |
| EXP-015 | Sequential | Completed with five agent starts and passing evaluation. |
| EXP-016 | Parallel | Completed with 10 agent starts and two parallel merges. Evaluation passed. |
| EXP-017 | Conditional | Completed with nine agent starts out of ten configured. Evaluation passed. |
| EXP-018 | Hierarchical | Completed with 10 agent starts. Evaluation passed. |
| EXP-019 | Five agents | Completed with five starts. Evaluation passed. |
| EXP-020 | Ten agents | Completed with ten starts. Evaluation passed. |
| EXP-021 | Twenty agents | Completed with twenty starts. Evaluation passed. |
| EXP-022 | Alternative trajectory | Twenty-agent parallel/isolated run completed, with five parallel merges and a passing evaluation. |
| EXP-023 | Partial commit and recovery | Completed and passed. One rollback, one retry, three checkpoint-restore events and 21 agent starts. |
| EXP-024 | Simultaneous failures | Completed and passed. Two retries, two parallel merges and 12 agent starts. |
| EXP-025 | Volume | The 100,000-employee baseline completed. All 15,110 row-level manifest dispositions matched. |
| EXP-026 | Baseline comparison | Baseline and 5-agent run both completed. Agent evaluation passed and both matched 151 manifest dispositions. |
| EXP-027 | Schema drift | The approved-alias fixture completed and passed. Manifest matched 151 row-level entries and excluded two file-level entries. The mock supplied the alias instead of discovering it with a real model. |
| EXP-028 | Missing evidence | ETL completed. Handoff completeness FAIL after both sides of the expected edge were suppressed. |

All 28 configurations executed without a runner exception. The matrix produced 30 executions, including 3 successful baselines and 27 agent workflows. Of the agent workflows, 24 completed and 3 failed as negative scenarios. Seven completed workloads still failed evaluation on a detected defect. Seventeen agent workflows passed the overall evaluation. These are scenario observations, not formal per-scenario assertions embedded in the project.

