# Task 3 reviewer demo

**Plan for 12–14 minutes.** Use the saved live run during the presentation so there is no wait for a model call. Keep the local Streamlit dashboard open and use Langfuse Tracing as a second view.

## 0:00–1:30 · Objective

**Say:** “Task 3 evaluates how the agents got to the result. I want to know whether they passed the right information, followed dependencies, avoided duplicate work, agreed on shared facts, and recovered from failures. A workflow can write the correct tables and still fail collaboration. In our incomplete-handoff and conflicting-output experiments, the target passed verification while the collaboration evaluation failed.”

**Show:** [workflow/runner.py](../workflow/runner.py) `Execution.worker` and [evaluation/engine.py](../evaluation/engine.py) `Evaluator.evaluate`. The first runs the agents and records evidence. The second judges that evidence. [etl/verification.py](../etl/verification.py) `verify_target` independently queries and checks target data against expected outcomes. The workflow records `target_verified` and links it to completion. Overall acceptance also requires the business gate.

## 1:30–4:30 · Follow one live execution

Use `RUN-4b9604dfbfc14c4e88bc7c9dc9bd63cd`. The [saved evidence folder](../results/suite-6b782f900f344b68b9222362f4baea46/results/) contains the run JSON, trajectory JSONL, spec, assessment and remote verification. This was a five-agent sequential workflow with shared context, synthetic input and a real Ollama `qwen2.5:3b` call through the OpenAI-compatible client.

| Agent | Input for this run | Decision and available tools | Output and next consumer |
| --- | --- | --- | --- |
| Extract | Configured landing files. It has no upstream agent. | Ran `extract` directly because the expected files existed. `discover` is an option when needed. | Source frames stay in the runtime. Counts, schemas, checksums and dataset version go to Profile as findings. |
| Profile | Extract findings and scoped access to source frames. | Ran `profile` directly because the source schemas matched. `inspect_schema` is available when schema evidence is needed. | Profiles include row counts, columns, types and quality indicators. Mapping receives the profiles. |
| Mapping | Profile handoff and shared Extract findings. Approved tools also get scoped source frames. | Ollama selected `approve_mapping` from `approve_mapping` and `inspect_mapping`. It returned no aliases. Inspection can precede the required approval. | The tool runs the coded transformations and produces prepared tables plus a mapping ID, prepared counts and rejection count. Validate receives the summary. |
| Validate | Mapping findings and scoped access to prepared tables. | Ran `validate` directly because there were no prepared rejections. `inspect_rules` is an option when needed. | Validation approval and approved counts go to Load. |
| Load | Validation approval and scoped prepared tables. | Ran the required `load` tool. The commit requires a passed validation dependency. | Produces target counts. The workflow independently verifies the target before completion. There is no next agent in this five-agent run. |

**Show:** [workflow/agents.py](../workflow/agents.py) `BASE`, `registry`, `AgentInput`, and `openai_decider`; [workflow/runner.py](../workflow/runner.py) `Execution.worker`, `Execution.tool`, and `Execution.run`; [workflow/capabilities.py](../workflow/capabilities.py) `ScopedInputs`.

These JSON excerpts omit fields for readability. Inputs are reconstructed from the recorded findings and tool choices, not quoted as a full model message.

```json
{"agent_id":"extract","summary":{"source_counts":{"employees.csv":20},"extraction_status":"complete"}}
{"agent_id":"profile","summary":{"profiles":{"employees.csv":{"rows":20}}}}
{"agent_id":"mapping","model_id":"qwen2.5:3b","summary":{"available_tools":["approve_mapping","inspect_mapping"],"selected_tool":"approve_mapping","prompt_bytes":4005}}
{"source_agent":"mapping","target_agent":"validate","summary":{"findings":{"mapping_id":"MAP-RUN-4b9604dfbfc14c4e88bc7c9dc9bd63cd","aliases":{},"rejected_count":0,"prepared_counts":{"dim_employee":20}}}}
{"source_agent":"validate","target_agent":"load","summary":{"findings":{"validated":true,"rejected":0,"approved_counts":{"dim_employee":20}}}}
{"agent_id":"load","summary":{"target_counts":{"dim_department":10,"dim_employee":20,"fact_salary":22,"fact_attendance":20}}}
```

**Say:** “Profile’s output is part of Mapping’s input. Here Mapping received a profile showing 20 employees. The next agent got Mapping’s prepared counts, and Load got validation approval. On the trajectory, a send and receipt share a correlation ID. The receipt references the send and the consumer references the receipt. The events labelled `dependency_consumed` also occur for deterministic agents. In this run there were five agent starts, five tool starts, four sends, four receipts and one model generation.”

## 4:30–8:30 · Eight metrics in plain English

Each function below is in [evaluation/metrics.py](../evaluation/metrics.py). Examples marked “illustrative” describe how the source evaluates an input. The other examples come from the saved live run above or the saved mocked suite below.

| Metric and function | What it checks, evidence and score | PASS and FAIL examples |
| --- | --- | --- |
| Handoff completeness · `handoff_completeness` | For each expected edge, compare send and receive to the field contract and confirm correlation, order, dataset version and consumption. Checks passed ÷ required checks. Walking expected edges also catches a completely absent exchange. | **PASS:** live run 50/50. **FAIL:** mocked `incomplete_handoff` or `missing_evidence`. |
| Context preservation · `context_preservation` | Compare versioned `context_updated` and `context_read` state and the findings each read cites. Check required reads, ownership and immutable fields. Score is 1 − mismatches ÷ comparable fields/findings. Required-read or ownership failures can fail the metric separately. | **PASS:** 14 comparisons in the live run, four dataset-version reads and ten upstream findings. **FAIL:** mocked `context_corruption` or `missing_context_read`. |
| Coordination · `coordination` | Build a dependency graph from event IDs. Validate task owners and prerequisites, skipped tasks, merges, delegation and access. Score is 1 − failed expected tasks ÷ expected tasks. Other violations such as duplicate delegation can fail the status even when this raw ratio is 1. | **PASS:** five completed tasks followed their dependencies. **FAIL:** mocked `unnecessary_collaboration` duplicates delegation. |
| Cross-agent redundancy · `cross_agent_redundancy` | Compare completed operation fingerprints and scope, or comparable tool calls. Exempt justified retries and required repeats. Score is 1 − unnecessary repeats ÷ eligible operations. Default allowed duplicate rate is zero. | **PASS:** zero duplicates among 32 comparable operations. **FAIL:** mocked `repeated_source_retrieval` repeats the same retrieval. |
| Output consistency · `output_consistency` | Compare structured claims for the same dataset version and claim identity. Score is 1 − conflicting claim identities ÷ distinct claim identities. A selected semantic contradiction also scores zero. | **PASS:** zero conflicts among 10 distinct claims. **FAIL:** saved `conflicting_outputs` produced conflicting evidence even though target verification passed. |
| Error recovery · `error_recovery` | Group observed tool and agent failures by incident. Check retry completion, reconciliation/target verification, retry caps and escalation. Score is recovered recoverable incidents ÷ recoverable incidents, when there are any. | **PASS:** recoverable tool failure followed by verified completion in the mocked suite. **FAIL:** mocked `permanent_tool_failure` stopped after three retries without recovery. The main live run had no failures and is `NOT_APPLICABLE`. |
| Iteration efficiency · `iteration_efficiency` | Use repair-state fingerprints, progress and iteration count. Score 1 for a clean observed repair, 0 for repeat/regression/limit breach, null when no repair applies. A communication cycle is reported separately. | **PASS:** illustrative, one repair with a new state within the limit. **FAIL:** saved `non_progressing_loop` repeated a repair state. The main run had five observed states and zero repairs. |
| Execution efficiency · `execution_efficiency` | Measure agent, tool and model calls, resource use, bytes, timing and retries. If budgets exist, score is budget checks passed ÷ configured checks. Unknown measurements needed by a budget can give insufficient evidence. No budgets gives `MEASURED_ONLY`. | **PASS:** illustrative, a five-call run against `budgets: {tool_calls: 5}`. **FAIL:** the same evidence against `budgets: {tool_calls: 4}`. Main run measured 1,417 tokens and 58.43 seconds with no budget. |

## 8:30–10:00 · Approach and scoring

**Say:** “Trajectory analysis records who did what and in what order. Programmatic validation compares those events to the expected workflow and contracts. Selective semantic evaluation can ask a model whether two comparable text claims mean the same thing.”

- [workflow/telemetry.py](../workflow/telemetry.py) `Recorder.emit` writes the JSONL trajectory. `Recorder.export` and `Recorder.finish` export observations and available score entries to Langfuse when enabled.
- [evaluation/engine.py](../evaluation/engine.py) `Evaluator.evaluate` runs the eight checks. The metric inputs are event evidence and workflow rules. Fault injection creates test conditions. The evaluator checks the resulting behavior.
- With `semantic: true`, the evaluator selects the first comparable pair of tagged claims in the same dataset version and scope. [evaluation/semantic.py](../evaluation/semantic.py) `judge_claims` checks meaning and validates cited event IDs. This is off by default and was off in the main demonstration run. A [separate saved judge demo](../results/semantic-verification-d62e24033794436b9a2b28e411c61a3b.json) used real Ollama with controlled claims. “10” versus “ten” got 1.0. “10” versus “12” got 0.0.

**Show Evaluation in Streamlit.** The live assessment scores handoff, context, coordination, redundancy and consistency at 1 each. Error recovery and iteration efficiency are `NOT_APPLICABLE` and excluded. Execution efficiency is `MEASURED_ONLY` with a null score and excluded from the score denominator. Thus **(1 + 1 + 1 + 1 + 1) ÷ 5 = 1.0**, with **coverage 5 ÷ 6 = 83.33%**. The target gate passed, so overall acceptance was true.

**Say:** “PASS contributes its numeric score when present. FAIL and INSUFFICIENT_EVIDENCE contribute zero and block overall acceptance, even if a raw metric ratio looks good. NOT_APPLICABLE is excluded. MEASURED_ONLY stays in the applicability count but supplies no numeric score when its score is null. If required independent target verification fails, the evaluator adds a zero to the score list and rejects the run. A 1.0 therefore needs the denominator and coverage beside it.”

## 10:00–12:00 · Show the experiment evidence

Open the [32-scenario mocked suite summary](../results/suite-dcc564477c6c4353a091f3179c7fd52f/summary.json). The YAML files are in [experiments/scenarios](../experiments/scenarios). [experiments/runner.py](../experiments/runner.py) `run_experiment` and `verify_suite` execute them. [experiments/assertions.py](../experiments/assertions.py) `expectations` and `assert_run` compare observations to expected outcomes. **32 of 32 scenario assertions verified with fixture decisions.** A verified negative test means the expected problem was detected.

| Scenario files | What to show |
| --- | --- |
| `unnecessary_collaboration`, `repeated_source_retrieval`, `non_progressing_loop` | Duplicate delegation failed coordination, repeated retrieval failed redundancy, and a repeated repair state failed iteration efficiency. |
| `shared_context`, `isolated_context` | On matched mocked inputs, target checksums matched. Both handed off 4,322 payload bytes, while context findings measured 12,663 bytes in shared and 3,979 in isolated. Shared reads accumulated findings. Isolated reads incoming handoff findings. Built-in tools still use runtime artifacts through declared capabilities. This is prompt-context isolation inside one process. |
| `agent_failure`, `tool_failure`, `permanent_tool_failure` | Mocked recoverable runs finished after one and two retries respectively. Permanent failure stopped after three retries and failed recovery and the business gate. |
| `incomplete_handoff`, `missing_evidence`, `conflicting_outputs` | Handoff failures and claim conflicts were detected while the business gate still passed. |
| `sequential`, `parallel`, `conditional`, `hierarchical` | Dependency order, parallel merge, optional routing and supervisor scheduling were exercised. The conditional scenario configured 10 agents and ran nine as expected. |
| `five_agents`, `ten_agents`, `twenty_agents` | The mocked suite completed the three workflow sizes. This verifies the configurations with controlled decisions. |

**Live verification limits:** A [separate 13-scenario Ollama suite](../results/suite-686aa13397924e3dac2189e34bbf7f24/summary.json) verified nine scenarios, including matched shared and isolated executions, parallel, conditional, hierarchical, and the 20-agent `valid_alternative`. Four scenario assertions failed: `rollback`, `agent_failure`, `tool_failure` and `cross_agent_profile`. The first three recorded more retries than expected. The last terminated and did not detect the expected redundancy. Present the two suites separately.

## 12:00–14:00 · Reuse and demo commands

**Say:** “The reusable part is the evaluator, event schema and contracts. Another application implements the events in [evaluation/schema.py](../evaluation/schema.py) and calls `Evaluator().evaluate(trajectory, workflow_spec=spec, contracts=contracts, config=config)`. It can supply a reference or independent target verifier. It gets per-metric status, score, actual and expected values, failed checks, evidence IDs, aggregate, coverage and overall acceptance. Checks that rely on particular events need equivalent instrumentation in the new application.”

Run from `agentic_etl`:

```powershell
$suiteRoot = 'results/suite-6b782f900f344b68b9222362f4baea46'
$executionId = 'RUN-4b9604dfbfc14c4e88bc7c9dc9bd63cd'
.\.venv\Scripts\python.exe main.py --root $suiteRoot evaluate --execution-id $executionId
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py
```

Replay reads the saved JSONL and spec and writes the evaluation JSON again. The dashboard implementation is [dashboard/app.py](../dashboard/app.py). In its sidebar, choose **Execution collection → suite-6b782f900f344b68b9222362f4baea46** and select the execution ID. Open these sections in order:

1. **Trajectory** for the timeline, agent edges and recorded events.
2. **Handoff and context** for the contracts, sends, receipts and consumption.
3. **Evaluation** for the business gate, coverage, denominator and eight checks.
4. **Failure and recovery** on a mocked failure run if time permits. The mocked suite collection contains `RUN-9d9ec208f93349eba4e323f57f94e5d2` for the recoverable agent failure.

Optional commands to run before the presentation:

```powershell
# Quick mocked fault examples
.\.venv\Scripts\python.exe main.py verify-suite --records 20 --scenario incomplete_handoff --scenario conflicting_outputs
# Real model with the configured Ollama endpoint
.\.venv\Scripts\python.exe main.py verify-suite --live --records 20 --scenario shared_context
# Read-only cloud verification of the saved demonstration run
.\.venv\Scripts\python.exe main.py --root $suiteRoot verify-langfuse --execution-id $executionId
```

**Close:** “The same execution is visible in the [verified Langfuse trace](https://cloud.langfuse.com/project/cmwneqblr05gpad0jj5ffdotv/traces/c9d1ec2b861d4c0a9441adedf9067553), with the agent/tool observations, handoffs, generation and 13 score entries. Streamlit is where I’ll show the full evaluation report. The named Langfuse dashboard’s widget rendering is unresolved, so for the cloud portion I’ll open the trace and its Scores panel directly.”
