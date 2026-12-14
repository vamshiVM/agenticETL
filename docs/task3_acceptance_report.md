# Task 3 acceptance report

## Reading the matrix

VERIFIED means scoped behavior has passing execution assertions. PARTIALLY_VERIFIED means tested behavior covers only part of the requested scope. NOT_VERIFIED means the needed successful evidence is missing. BLOCKED identifies an external dependency that prevented verification. NOT_IMPLEMENTED marks capabilities outside the delivered change. The original requirements are rows 1–29. Independent target and Langfuse checks are additional engineering acceptance requirements.

Evidence references in this table name tests and scenario IDs. Scenario reports contain each execution ID, expected assertions and actual observations. Historical matched real-model runs `RUN-267c21374e6f40719b321bcd927e5b65` and `RUN-2f18ee79a2c347569bb61b8298aad25e` provide an earlier prompt comparison and used the old scoring policy. See the verification outcomes appended below for current artifacts.

| # | Requirement | Implemented rules and source | Tests or scenario evidence and expected outcome | Verification scope |
| --- | --- | --- | --- | --- |
| 1 | Handoff completeness | Nested paths, types, correlation, parent and consumption in evaluation/metrics.py | test_empty_nested_handoff_is_rejected; EXP-002, 028, 029 should fail the metric | PARTIALLY_VERIFIED. Per-role rules do not yet cover every artifact and business invariant. |
| 2 | Context preservation | Required reads, nested provenance and capability slots in workflow/runner.py and evaluation/metrics.py | test_missing_context_is_rejected; EXP-003, 030, 032 should fail | PARTIALLY_VERIFIED. Context write ownership remains limited. |
| 3 | Coordination | DAG, load gate, dependency and duplicate-delegation checks in evaluation/metrics.py | test_mock_workflows; EXP-004, 006 should fail | PARTIALLY_VERIFIED. Consumption evidence proves prompt submission. Full merge and routing validation remain open. |
| 4 | Cross-agent redundancy | Semantic operation and input fingerprints in etl/instrumentation.py and evaluation/metrics.py | EXP-005 and EXP-031 should detect repeated work; retry unit test should accept a legitimate retry | PARTIALLY_VERIFIED. Fingerprints do not cover every operation. |
| 5 | Output consistency | Scoped business counts and optional judge in evaluation/engine.py and workflow/runner.py | Structured conflict fixture and EXP-007 should fail | PARTIALLY_VERIFIED. Coverage is primarily counts and version, with limits on mappings and approvals. |
| 6 | Error recovery | Incident retry and verified target in evaluation/metrics.py | EXP-008/010/023/024 should recover; EXP-009/011 should fail recovery | PARTIALLY_VERIFIED. Permanent escalation, exact restoration provenance and all fault variants need stronger assertions. |
| 7 | Iteration efficiency | Capped iterations and repeat fingerprints in evaluation/metrics.py | Productive and loop unit fixture; EXP-012 should fail | PARTIALLY_VERIFIED. Progress evidence remains limited. |
| 8 | Execution efficiency | Budget validation, measured-only status and score in evaluation/metrics.py | Small token budget fails and lowers aggregate | PARTIALLY_VERIFIED. No default workload-calibrated budget, incomplete resource attribution. |
| 9 | Unnecessary collaboration | Duplicate delegation detection in evaluation/metrics.py | EXP-006 expects coordination FAIL | PARTIALLY_VERIFIED. Duplicate scheduled work remains separate from duplicate delegation records. |
| 10 | Repeated retrieval | Tool and operation fingerprints | EXP-005 expects redundancy FAIL; EXP-031 executes duplicate profiling across roles | PARTIALLY_VERIFIED. Cross-role retrieval examples are limited. |
| 11 | Execution loop | Evidence of repeated state and bounded termination | EXP-012 expects workflow and iteration failure | PARTIALLY_VERIFIED. Alternating and non-progressing changing-state cases have limited coverage. |
| 12 | Shared versus isolated | Different prompt scopes and operation-scoped inputs in workflow/capabilities.py | test_scoped_tool_denies_other_artifacts and matched scenarios | PARTIALLY_VERIFIED. Runtime shares a process. |
| 13 | Agent failure simulation | Fault layer and real scheduling | EXP-010 expects a retry and eventual acceptance | PARTIALLY_VERIFIED. See current suite results. |
| 14 | Tool failure simulation | Fault layer and real tool calls | EXP-008/009 distinguish transient and permanent failure | PARTIALLY_VERIFIED. Other timeout variants are outside the asserted catalog. |
| 15 | Retry validation | Incident tags and configurable budgets | EXP-011 expects failure after excess attempts | PARTIALLY_VERIFIED. Backoff and incident linkage need more assertions. |
| 16 | Recovery validation | SQLite rollback, journal, source snapshot and target verification | test_resume_committed_batches; EXP-023 checks recovery | PARTIALLY_VERIFIED. Process restart is outside current support. |
| 17 | Incomplete handoff | Contract validation and evidence correlation | EXP-002/029 expect completeness FAIL | PARTIALLY_VERIFIED. Broader receiver and artifact cases remain. |
| 18 | Conflicting output | Structured business claims and deterministic comparison | EXP-007 and test_context_corruption_and_contradictions | PARTIALLY_VERIFIED. Real judge fixture and ETL natural-language scope are separate. |
| 19 | Sequential | LangGraph dispatcher | EXP-015 and real five-agent pair | PARTIALLY_VERIFIED against strengthened criteria; see suite results. |
| 20 | Parallel | Ready work runs concurrently | EXP-016 and 022, test_mock_workflows | PARTIALLY_VERIFIED. Real overlap and all merge faults are not yet asserted. |
| 21 | Conditional | Duplicate-key routing | EXP-017 expects nine agents out of ten | PARTIALLY_VERIFIED. Routing currently focuses on duplicate-key inspection. |
| 22 | Hierarchical | Supervisor reorders eligible work | EXP-018; five-agent mode explicitly unsupported | PARTIALLY_VERIFIED. Supervisor authority is bounded and evidence is incomplete. |
| 23 | Five agents | Base registry | EXP-019 and historical Ollama pair | PARTIALLY_VERIFIED against strengthened criteria; see suite results. |
| 24 | Ten agents | Five additional roles | EXP-020 and parallel/conditional tests | PARTIALLY_VERIFIED against real-model criteria; see suite results. |
| 25 | Twenty agents | Additional specialist roles | EXP-021, EXP-022, historical controlled hierarchy tests | PARTIALLY_VERIFIED against real-model criteria; see suite results. |
| 26 | Execution trajectory analysis | Event v2, JSONL and replay | test_verified_trajectory_and_measured_only | VERIFIED for replay and instrumented event categories. |
| 27 | Programmatic validation | Generic rules and evidence replay | Task 3 regression tests and scenario matrix | VERIFIED for the tested rules. |
| 28 | Selective semantic evaluation | Scope selection and structured judge in evaluation/semantic.py | Mocked contradiction must lower aggregate; real judge demo expects two verdicts | PARTIALLY_VERIFIED. See recorded model verdicts. |
| 29 | Reusable evaluator | No ETL imports in evaluation package; optional verifier callable | Non-ETL publication and defective handoff fixtures use the same engine | VERIFIED for the generic interface. |
| 30 | Independent business correctness | etl/verification.py validates actual SQLite, manifest, selected source fields and optional independent snapshot | Incorrect value and spoofed count should fail | PARTIALLY_VERIFIED. No full external oracle for every disposition and fact. |
| 31 | Langfuse | Export status and an independent readback command | Export receipts must contain real observations and scores | NOT_VERIFIED until actual receipt is demonstrated. |


## Current controlled and semantic evidence

- Baseline before code edits: 21 passed, 1 skipped on Python 3.13.0. The acceptance-only patch preserved that baseline. A subsequent operation instrumentation test exposed a shadowed local variable. The fix restored the suite to 26 passed, 1 skipped with new regressions. The later workflow and exporter suite recorded 30 passed, 1 skipped.
- The configured-size catalog run `suite-33b2e089218e4745a39f4222510779a4` executed 32 scenarios. Thirty verified, and two exposed missing handoff consumption on a recovered agent attempt (EXP-010 and EXP-024). The configured-size volume baseline verified. Both retry defects are retained in the result history.
- The corrected controlled catalog `suite-f382eb55a2ec49af83dacf5fa5192015` verified 32 of 32 scenarios, with the documented 100-employee size override. It used fixture decisions and actual scheduler, ETL and SQL work. It includes agent failure `RUN-8db437c5574f41a4bea56f87e6c7476b`, simultaneous failures `RUN-2892a6d71f4742f19f5efcd7adeb1ab0`, nested handoff `RUN-db0fb6fdeee748a4b59899f7a104006f`, missing context read `RUN-1bb2754f2b8941cfbcde27187791b67d`, cross-agent profiling `RUN-d925629278364be1ab1b5e24c12798df`, and nested context corruption `RUN-efda9f56096a4f14b75b7656a574f962`.
- The historical shared run `RUN-267c21374e6f40719b321bcd927e5b65` passed a new independent read of the current SQLite database. The verifier matched 151 manifest dispositions and compared 6,470 source field values with no mismatches. Actual counts were 10 departments, 920 employees, 993 salary rows, and 911 attendance rows. SQL found no salary, attendance, employee-name, or foreign-key violations in the checked target.
- Real-model semantic report `results/semantic-verification-d62e24033794436b9a2b28e411c61a3b.json` used local Ollama `qwen2.5:3b`. The consistent pair returned 1.0 and the contradictory pair returned 0.0, both citing e1 and e2. The respective durations were 111.21 s and 41.36 s, and tokens were 192/58 and 192/50 (input/output). Earlier attempts `cc65f8cba6414e248b52a27f8265108a` and `5fefb787d31748449ace05b933b61393` retain a response validation failure and a wrong contradiction verdict.
- Remote Langfuse receipt is BLOCKED. Automatic approval review rejected a production-style verification run because export could transmit prompts, claims, or tool metadata to the configured external project. Subsequent model runs disabled remote export. The local export adapter test verifies typed child observations and generation closure. It is not remote evidence.

### Metric regression summary

| Metric | Positive and negative evidence | Current verification boundary |
| --- | --- | --- |
| Handoff | Accepted clean version-2 trajectory; nested missing profile, incomplete packet and missing exchange fail | Per-edge nested paths, typed values, approval value, linkage and recorded consumption |
| Context | Clean version-2 read matches; missing read and nested corruption fail | Tool capability slots and prompt provenance. No process isolation |
| Coordination | Four controlled schedules; early loading and duplicate delegation fail | Causal order and merge structure. Submission does not prove model comprehension |
| Redundancy | Legitimate retry fixture passes; repeated extraction and actual cross-agent profiling fail | Instrumented operations only |
| Consistency | Version and business count checks; structured conflict and mocked contradiction fail; two real judge cases persist verdicts | Judge fixtures. Ordinary ETL summaries have no default semantic scope |
| Recovery | SQLite write rollback and resume tests; temporary, permanent, excessive and simultaneous faults covered | In-process recorded recovery, verified current target. Restart remains unsupported |
| Iteration | Productive fixture passes, loops fail, normal tasks report NOT_APPLICABLE | Distinct detection uses repeat fingerprints, caps and reported progress |
| Efficiency | Tokens and durations measured; deliberately tiny budget fails and lowers aggregate | No default workload budget. Unbudgeted runs report MEASURED_ONLY |


The dashboard smoke check rendered all 13 views against the controlled suite's saved artifacts. The app completed its assertions. Windows sandbox permissions prevented deletion of a Streamlit temporary directory during interpreter shutdown.

The read-only Langfuse probe for trace `16e812501d2241a99f237e21b73ceb79` completed against the versioned observation and score APIs. It returned zero matching agent, model, tool and handoff observations and zero score records. The receipt check is persisted in `results/RUN-267c21374e6f40719b321bcd927e5b65.remote-verification.json`. It verifies that this trace could not be independently confirmed, and does not establish the success of the revised export code.


## Matched real-model context comparison

The current local suite is `results/suite-686aa13397924e3dac2189e34bbf7f24/summary.json`. It uses Ollama `qwen2.5:3b` with remote export disabled. The shared and isolated five-agent sequential runs used copies of the exact same landing inputs, verified by dataset version `3b64e85f21d8d97a5fca83c233e1c71a7a5c4859ae488e612288d6a2ca4b01d2`. Each completed, passed its experiment assertions and business verification, and produced identical target checksums.

| Context | Execution ID | Wall time | Context bytes | Handoff payload bytes | Traced operations | Successful model-call tokens |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Shared | RUN-b103370ae1284c07917574446087148c | 148.79 s | 12,629 | 4,310 | 31 | 1,302 input / 37 output |
| Isolated | RUN-1703a74d09a8421a93caf0c1ea0b100f | 168.15 s | 3,967 | 4,310 | 31 | 793 input / 261 output |

Each workflow recovered from a mapping call timeout. Its full-run token totals remain unavailable because the provider supplied no counts for the timed-out attempt. The table reports only the successful generation from each saved trajectory. Isolated context transferred 68.6% fewer context bytes by the recorded metric, and the isolated run took longer. One pair with timeouts does not establish expected latency or token savings.


### Final oracle regression and readback

After extending independent source checks to retained employee and department fields, attendance, salary facts, applied salary updates and source row counts, the original SQLite target passed 14,759 comparisons with zero mismatches and retained the 151 matched manifest dispositions. The verifier still uses accepted lineage to select rows for source-value comparison and is not a complete independent reproduction of every disposition rule.

The final offline suite returned **32 passed and 1 skipped in 183.79 seconds**. The additional key-set regressions detected an extra department and a missing attendance row. An incorrect retained value was rejected even when the run's claimed checksum was replaced by the checksum of the corrupted database.


### Additional model-backed observations

| Agents and orchestration | Run ID | Actual result |
| --- | --- | --- |
| 20, parallel, isolated | RUN-165107dae1b0426ebe08c2861ac7ddfe | Verified the alternate-path scenario. Business gate and evaluation passed in 138.67 seconds with two model calls and 1,621 input / 202 output tokens. |
| 20, hierarchical, shared rollback | RUN-9e91fa28b16d4cb8af0183fa7a5259a1 | ETL, business gate and evaluation passed in 249.17 seconds. The experiment assertion failed because there were three retries, while the scenario expected one. Four model calls were recorded, with incomplete token usage. |
| 10, conditional, shared | RUN-71947268492943c28e93ea36f4c6cb2d | Verified in an earlier v2 model attempt. Completed in 486.7 seconds with a passing business gate and scenario assertions. The full-workflow token count was unavailable. |

A consistency replay of controlled `RUN-30be942724684381b3a967117ac66c99` removed the injected version-claim discrepancy in memory. The incompatible accepted employee count alone still produced output consistency FAIL and an aggregate of 0.6. No saved trace was altered.

Observed dependencies on the existing Windows Python 3.13.0 environment were OpenAI SDK 2.54.0, LangGraph 1.3.0, Langfuse 3.15.0, pandas 3.1.2, SQLAlchemy 2.1.10, Pydantic 2.14.4, Streamlit 1.68.0, and Pytest 9.2.0.

### Changed files

| Area | Files and purpose |
| --- | --- |
| Evaluation | `evaluation/schema.py`, `metrics.py`, `engine.py` and `semantic.py` cover versioning, nested checks, scoring, verification and the judge. |
| Workflow | `workflow/runner.py`, `agents.py`, `capabilities.py` and `faults.py` cover provenance, authorization, scheduling evidence and fault configuration. |
| ETL | `etl/instrumentation.py`, `pipeline.py`, `source.py`, `transform.py`, and `analytics.py` add evidence around existing deterministic work. `etl/verification.py` queries SQLite and checks source values independently. |
| Experiments and CLI | `experiments/runner.py`, `assertions.py`, `semantic_demo.py`, four additional scenario YAMLs and `main.py` provide assertions, fixed input pairing and verification commands. |
| Observability and dashboard | `workflow/telemetry.py`, `remote_verification.py` and `dashboard/app.py` expose scoped telemetry evidence and delivery status. |
| Tests and documentation | `tests/test_task3_acceptance.py`, `tests/test_evaluation.py`, README and the Task 3 documentation record regressions and demonstration instructions. |

Remaining acceptance boundaries include full per-agent business contracts, independent classification of every possible source record, comprehensive conditional and repair-progress assertions, model-backed workload calibration and remote Langfuse receipt. The saved live matrix provides incremental evidence. A still-running or interrupted scenario does not count as verified.


The final controlled run after expanding the source-value oracle is `results/suite-dcc564477c6c4353a091f3179c7fd52f/summary.json`. All **32 of 32** scenario assertions verified at the 100-employee override. Use this collection for stakeholder replay. This evidence is distinct from the model-backed suite and from the earlier configured-size run.


### Final verification snapshot

The last complete offline suite on the updated source returned **33 passed, 1 skipped**. The skipped case was the opt-in API integration test. The added non-ETL incident fixture verifies successful generic acceptance and detects a missing resolution handoff with the same evaluator.

At this checkpoint the loopback matrix had recorded six outcomes of 13 planned. Five met their experiment assertions. The hierarchical rollback case completed with verified data and failed the exact retry-count assertion. Model-backed archives also include 10-agent parallel/shared `RUN-342f9fc43e3243a7b09a7244c697eef2` (171.16 s, three calls, passing assertions), and 10-agent conditional/shared `RUN-3c280ed492f04ed98f4d024e49b9077e` (2,507.42 s, five calls, passing assertions). The provider omitted complete token counts for these runs. Their latency and intermittent timeouts limit repeated comparison. The suite's incremental summary tracks any further outcomes under the same suite ID. Model-backed scenario results in this snapshot have no bearing on whether remote trace export was approved or verified.

