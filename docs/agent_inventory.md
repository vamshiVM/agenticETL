# Agent inventory

The scheduler configures the roles in `workflow/agents.py`. The first five roles are always present. The ten-agent registry adds five specialists, and the twenty-agent registry adds ten more. The dependency lists below use registry task IDs.

| Role | Required inputs and dependencies | Authorized operation and completion evidence |
| --- | --- | --- |
| extract | Landing files. After recovery in the 20-agent graph. | `extract` loads frames and records schemas, counts and checksums. It can inspect with `discover` first. |
| profile | Extracted frames and extraction handoff | `profile` emits frame findings. Optional `inspect_schema`. |
| mapping | Profile in the base graph. Schema, duplicates, lookup and supervisor in the 10-agent graph. Schema, duplicates, missing, expression, joiner and supervisor in the 20-agent graph. | `approve_mapping` checks supported aliases, writes a mapping artifact and prepares target rows. Optional `inspect_mapping`. |
| validate | Prepared artifact, mapping in the base and 10-agent graphs, rules and updates in the 20-agent graph | `validate` confirms row disposition reconciliation and emits approval counts. Optional `inspect_rules`. |
| load | Prepared artifact and validation approval | `load` commits target and lineage rows. The workflow independently verifies the target afterward. |
| schema | Extracted frames | `inspect_schema` compares observed and canonical columns and reports supported aliases. |
| duplicates | Profile and extracted frames | `inspect_duplicates` examines candidate keys. It can be skipped in conditional workflows when the evidence shows no duplicated keys. |
| lookup | Profile and extracted frames | `inspect_references` reports unmatched department and manager references. |
| reconcile | Loaded counts and prepared artifact | `reconcile` compares in-memory lineage totals and reports loaded counts. |
| supervisor | Extraction and authorized worker IDs | `delegate` prioritizes eligible workers and emits delegation events. The scheduler enforces prerequisites. |
| monitor | Landing files | `discover` reports available files. |
| missing | Profile artifact | `inspect_missing` reports existing missing counts by source. |
| types | Extracted frames and profile | `inspect_types` checks date parsing. |
| expression | Type inspection | `expression_rules` describes the configured trimming, case and salary rules. The actual expressions run in the mapping tool. |
| joiner | Lookup inspection | `inspect_keys` describes keys and join policy. Analytics executes the joins. |
| aggregation | Validated prepared artifact | `aggregate` groups, joins and ranks prepared records for the report. |
| rules | Prepared artifact and mapping | `inspect_rules` reports rejected records grouped by rule. |
| updates | Prepared lineage and mapping | `inspect_updates` reports applied updates. Preparation owns mutation. |
| recovery | Source monitor and landing files | `checkpoint` copies the verified input snapshot. Runtime recovery checks its digest. |
| report | Reconciliation and aggregation | `report` produces the counts and audit summary from authorized artifacts. |

A role completes when its mandatory operation succeeds. The model can select optional inspections, eligible aliases, or supervisor ordering. In a real-model workflow, a singleton action with no decision arguments is selected by the scheduler. Decision-source fields distinguish these cases from model calls and tests. Errors are correlated to the owning task, and eligible failures get bounded retries. Specialist inspection and bulk execution can still examine related evidence for different purposes.

