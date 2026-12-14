# Agent responsibilities

Five agents cover extraction, profiling, mapping and transformation, validation, and loading. The 10-agent configuration assigns schema inspection, duplicate analysis, reference analysis, post-load reconciliation, and supervision to distinct roles. The 20-agent configuration adds file monitoring, missing values, types, expressions, key-cardinality analysis, aggregation, business-rule findings, update analysis, recovery snapshots, and audit reporting.

LLM decisions are parsed and checked against each task's tool allowlist. Mapping can inspect schema evidence before committing aliases. Supervisor decisions prioritize eligible tasks in hierarchical mode. Dependencies and the database validation gate are applied independently of model choices.

Shared mode sees accumulated findings. Isolated mode receives direct upstream findings through explicit handoffs. Both modes preserve tool access to the task's authorized data.

The [agent inventory](agent_inventory.md) names each role's actual tool and data dependencies. The [context strategy](context_strategies.md) describes the application-level capability boundary. During model-backed runs, mandatory singleton actions can execute deterministically when no choice or arguments require a model.
