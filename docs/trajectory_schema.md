# Trajectory schema

AgenticETL persists one typed JSON object per line through `evaluation.schema.Event`. Version 2 is emitted by the workflow. Readers treat a missing schema version as version 1 for historical replay.

| Evidence | Fields and relationships |
| --- | --- |
| Identity | Execution, trace, event and optional experiment IDs identify the evidence. Agent, tool, timestamps and duration describe execution. |
| Causality | Parent event describes instrumentation nesting. Dependency IDs describe workflow relationships. |
| Handoff | Paired send and receive share a correlation ID. Receive links to send. Consumption links to the receive and describes prompt submission. |
| Context | Read stores the exact findings snapshot supplied at that stage, context version and source-event links. Write publishes the completing role's finding. |
| Artifact access | Tool capability lookup emits the slot and authorization result. |
| Model | Generation includes decision source, provider, effective response model, selected tool, choices, mandatory flag, prompt bytes, latency and measured provider usage. A deterministic choice is a routing decision. |
| Operation | Actual deterministic processing emits child events with semantic type, scope, applicable input/output fingerprints, record counts and timings. |
| Claims | Agent completion names structured claims by entity, stage, scope and measure. Natural-language judge inputs require a declared semantic scope. |
| Target | Independent readback and SQL, source-value and manifest checks emit target counts and digests. Completion links to that event. |

Old artifacts retain their original policy. Do not compare an earlier shallow score directly with an evidence-version-2 score. Missing token usage, an untested remote export, and a task without repair iterations have different status meanings.

