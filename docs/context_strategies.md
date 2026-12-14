# Context strategies

Shared mode copies accumulated findings into each prompt. Isolated mode supplies direct dependency findings from explicit handoff receipts. Both use the same task graph and deterministic ETL rules.

`workflow.capabilities.ScopedInputs` projects tool inputs from an explicit operation allowlist. An undeclared artifact raises a permission error and records the attempted access when used through the workflow. Authorized computation may access a larger data frame than the compact findings visible in the prompt. The controller still owns the artifacts, and Python executes in one process. This is an application-level capability boundary and does not provide security sandboxing or process isolation.

Run the shared and isolated scenarios together with a fixed seed and identical model configuration. Compare context bytes, input tokens, total tokens, duration and the independent business gate. Handoff envelopes can be the same size because both modes send the same direct edges. More repetitions are necessary before interpreting wall-time differences as a model or scheduling effect.

