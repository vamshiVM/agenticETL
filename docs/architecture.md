# Architecture

```mermaid
flowchart LR
    G[Synthetic sources] --> L[Landing files]
    G --> R[Evaluator references]
    L --> Q[Source qualifier and profiler]
    Q --> W[LangGraph agent workflow]
    Q --> B[Baseline]
    W --> T[Deterministic ETL]
    B --> T
    T --> D[SQLite target and lineage]
    W --> E[JSONL trajectory]
    E --> V[Independent evaluator]
    R -. reference inputs .-> V
    V --> S[Streamlit]
    W --> F[Langfuse]
```

```mermaid
flowchart LR
    Tool[Deterministic tool call] --> Op[Child operation spans]
    H[Handoff and context evidence] --> Local[Versioned JSONL]
    Op --> Local
    Db[SQLite readback] --> V[Application-specific verifier]
    Ref[Manifest, landing inputs and optional expected snapshot] --> V
    V --> Local
    Local --> Eval[Application-independent evaluator]
    Policy[Contracts, required events and budgets] --> Eval
    Eval --> Report[Scores, coverage and mandatory gates]
    Local -. export attempt .-> Remote[Langfuse]
    Report -. score export .-> Remote
    Remote -. independent receipt check .-> Delivery[Local delivery report]
```

| PowerCenter concept | Project implementation |
| --- | --- |
| Source Analyzer and Event Wait Task | Landing discovery and schema inspection |
| Target Designer | SQLAlchemy target tables |
| Mapping Designer and Mapping | Validated alias mapping and transform sequence |
| Transformations and Integration Service | Pandas tools and database writer |
| Session and Workflow | Execution ID and LangGraph scheduler |
| Workflow Manager and Monitor | CLI orchestration, Langfuse, Streamlit |
| Repository and Parameter File | Local execution artifacts and YAML |
| Session Recovery and Reject Files | Retry and checkpoint snapshots, SQLite rejection table |

```mermaid
flowchart LR
    E[Extract] --> P[Profile] --> M[Map] --> V[Validate] --> L[Load]
```

```mermaid
flowchart LR
    P[Profile] --> A[Duplicate analysis]
    P --> B[Reference analysis]
    A --> M[Merge and map]
    B --> M
```

```mermaid
flowchart LR
    P[Profile] --> D{Duplicate keys?}
    D -->|Yes| A[Duplicate analysis]
    D -->|No| M[Map]
    A --> M
    M --> V{Validate}
    V -->|Pass| L[Load]
    V -->|Fail| X[Stop]
```

```mermaid
flowchart LR
    S[Supervisor priorities] --> W[Ready worker tasks]
    D[Dependency constraints] --> W
    W --> T[Validated transformation and load]
```

```mermaid
flowchart LR
    A[Agent A] --> S[Versioned shared findings]
    S --> B[Agent B]
    X[Agent X private context] --> H[Explicit handoff]
    H --> Y[Agent Y private context]
```

```mermaid
flowchart LR
    F[Failed operation] --> Q{Retry eligible?}
    Q -->|Yes| C[Restore snapshot when available]
    C --> R[Backoff and retry]
    R --> V[Reconcile DB]
    Q -->|No| E[Record failure and end]
```
