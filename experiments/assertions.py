"""Expected observations for the shipped catalog, independent of injected fault settings."""

NEGATIVE_METRICS = {
    "EXP-002": "handoff_completeness", "EXP-003": "context_preservation",
    "EXP-004": "coordination", "EXP-005": "cross_agent_redundancy",
    "EXP-006": "coordination", "EXP-007": "output_consistency",
    "EXP-009": "error_recovery", "EXP-011": "error_recovery",
    "EXP-012": "iteration_efficiency", "EXP-028": "handoff_completeness",
    "EXP-029": "handoff_completeness", "EXP-030": "context_preservation",
    "EXP-031": "cross_agent_redundancy", "EXP-032": "context_preservation",
}
TERMINATED = {"EXP-004", "EXP-009", "EXP-012"}
RETRY_COUNTS = {"EXP-008": 2, "EXP-009": 3, "EXP-010": 1, "EXP-011": 4,
                "EXP-023": 1, "EXP-024": 2}


def expectations(identifier):
    return {
        "status": "failed" if identifier in TERMINATED else "completed",
        "evaluation_success": identifier not in NEGATIVE_METRICS,
        "business_gate": identifier not in TERMINATED,
        "metrics": {NEGATIVE_METRICS[identifier]: "FAIL"} if identifier in NEGATIVE_METRICS else {},
        **({"retries": RETRY_COUNTS[identifier]} if identifier in RETRY_COUNTS else {}),
        **({"unique_agents": 9} if identifier == "EXP-017" else {}),
    }


def assert_run(result, evaluation, expected):
    checks = []
    metrics = {metric["metric"]: metric for metric in evaluation.get("metrics", [])}
    actual = {"status": result["status"], "evaluation_success": evaluation.get("success"),
              "business_gate": evaluation.get("business_gate"), "retries": result.get("retries"),
              "unique_agents": metrics.get("execution_efficiency", {}).get("actual", {}).get("unique_agents")}
    if result.get("mode") == "baseline":
        expected = {"status": "completed"}
        checks.append({"check": "baseline reconciled", "passed": result.get("reconciled") is True})
    for field, value in expected.items():
        if field == "metrics":
            for metric, status in value.items():
                observed = metrics.get(metric, {}).get("status")
                checks.append({"check": metric, "expected": status, "actual": observed, "passed": observed == status})
        else:
            checks.append({"check": field, "expected": value, "actual": actual.get(field),
                           "passed": actual.get(field) == value})
    if "reference_checks" in result:
        deviations = result["reference_checks"]["checks"].get("deviation", 0)
        checks.append({"check": "manifest deviations", "expected": 0, "actual": deviations, "passed": deviations == 0})
    return {"verified": bool(checks) and all(item["passed"] for item in checks), "checks": checks}

