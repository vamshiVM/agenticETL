# Metric definitions

| Metric | Evidence and calculation |
| --- | --- |
| Handoff completeness | Valid required fields divided by total required fields across expected edges |
| Context preservation | Versioned reads compared to writes, immutable values, and configured owners |
| Coordination | Required task dependency paths, optional routing and supervisor delegation |
| Cross-agent redundancy | Repeated comparable operations divided by all comparable operations, with version and retry exceptions |
| Output consistency | Structured claims on the same version, plus explicitly enabled semantic evaluation |
| Error recovery | Verified recovered incidents divided by recoverable incidents |
| Iteration efficiency | Repair states and iteration caps, with communication cycles reported separately |
| Execution efficiency | Counts, tokens, wall and summed durations, throughput, and configured resource budgets |

Metrics can return PASS, FAIL, WARNING, NOT_APPLICABLE, INSUFFICIENT_EVIDENCE, or MEASURED_ONLY. Coverage and the score denominator are reported alongside the aggregate. A blocking metric contributes zero and prevents acceptance. A failed mandatory independent business gate also prevents acceptance. Unbudgeted resource measurements are labeled MEASURED_ONLY. An execution with no repair iterations or relevant failures can report NOT_APPLICABLE for the corresponding metric. See [Evaluation methodology](evaluation_methodology.md) for evidence and scoring details.
