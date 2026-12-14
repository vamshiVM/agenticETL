# Stakeholder demo

Use Windows PowerShell and the existing virtual environment. Start in the project directory.

```powershell
.\.venv\Scripts\python.exe main.py verify-suite --scenario normal --scenario shared_context --scenario isolated_context --scenario nested_handoff --scenario conflicting_outputs --scenario cross_agent_profile --scenario rollback --scenario non_progressing_loop --scenario parallel --scenario conditional --scenario hierarchical --scenario valid_alternative
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py
```

Select the new suite under **Execution collection**. The commands use controlled model decisions while performing real ETL, SQL, orchestration and trace evaluation. These runs are suitable for repeatable review.

| Time | Show | Evidence |
| --- | --- | --- |
| 0–4 min | Problem, four orchestration patterns, and the distinction between model choices and mandatory deterministic tools | Architecture and agent inventory |
| 4–8 min | Successful normal run with defective inputs | Trajectory operations, load evidence, ETL data quality and business verification |
| 8–11 min | Shared/isolated configuration and actual prompt scope | Handoff and context, context comparison. Use model-backed token comparisons only when tokens are measured. |
| 11–15 min | Nested handoff and conflicting outputs | Expected contracts, event IDs and failed metrics |
| 15–18 min | Real repeated profiling and a non-progressing loop | Redundancy and iteration view with operation fingerprints |
| 18–21 min | Rollback, retry and verified target | Failure and recovery and its linked target evidence |
| 21–25 min | 5/10/20 agents, orchestration and acceptance limitations | Experiment details and acceptance report |

For an Ollama-backed comparison, run the two named scenarios with `verify-suite --live --records 20 --scenario shared_context --scenario isolated_context` from the same model configuration. For the real judge use `verify-semantic`. Both commands require an available configured endpoint. The dashboard can replay saved runs without model calls.

Earlier Ollama artifacts include shared `RUN-267c21374e6f40719b321bcd927e5b65` and isolated `RUN-2f18ee79a2c347569bb61b8298aad25e`. They use the historical evaluation policy. Check the acceptance report for the updated artifacts. Use the local trajectory view when Langfuse receipt has not been confirmed.

**Reviewer questions**

- **Does a negative scenario fail the demo?** The workflow or evaluator may fail by design. The experiment passes only when its assertions match the observed result.
- **Does a score of 1 establish acceptance?** Use the business gate, coverage and individual metric statuses. Descriptive measurements are separate.
- **Can an isolated tool see another agent's data?** Tools receive authorized artifacts declared for the operation. The model prompt sees direct dependency findings. The runtime shares a process.
- **How independent is the verifier?** It reads the actual SQLite target, checks SQL invariants and manifests, and compares selected values against independent source projections. The report lists which rules remain outside the oracle.

