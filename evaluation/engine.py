import json
import re
from collections import defaultdict

from .metrics import Evidence, METRICS
from .schema import Event


class Evaluator:
    def evaluate(self, trajectory, workflow_spec=None, contracts=None, reference=None, config=None,
                 reference_verifier=None):
        events = [row if isinstance(row, Event) else Event.model_validate(row) for row in trajectory]
        if not events:
            raise ValueError("Trajectory contains no events")
        execution = events[0].execution_id
        if any(row.execution_id != execution for row in events):
            raise ValueError("A trajectory must contain a single execution")
        if len({row.event_id for row in events}) != len(events):
            raise ValueError("Duplicate event IDs")
        evidence = Evidence(events, workflow_spec or {}, contracts or {}, config or {})
        outcomes = [metric(evidence) for metric in METRICS]
        if evidence.config.get("semantic"):
            from .semantic import judge_claims
            groups = defaultdict(list)
            for row in events:
                scope = row.summary.get("semantic_scope")
                if scope and row.summary.get("semantic_claim"):
                    groups[row.dataset_version, scope].append(
                        {"event_id": row.event_id, "version": row.dataset_version,
                         "scope": scope, "text": row.summary["semantic_claim"][:600]})
            claims = next((members[:2] for members in groups.values() if len(members) >= 2), [])
            if len(claims) >= 2:
                consistency = next(metric for metric in outcomes if metric.metric == "output_consistency")
                try:
                    finding = judge_claims(claims)
                except Exception as error:
                    if consistency.status != "FAIL":
                        consistency.status = "INSUFFICIENT_EVIDENCE"
                        consistency.reason = f"Semantic check unavailable ({type(error).__name__})"
                else:
                    consistency.actual["semantic"] = {**finding.model_dump(), **finding._telemetry,
                                                       "selected_claims": claims}
                    consistency.evidence_event_ids.extend(finding.evidence_event_ids)
                    if finding.contradictory:
                        consistency.status = "FAIL"
                        consistency.score = 0.0
                        consistency.failed_checks.append(finding.explanation)
                    elif consistency.status != "FAIL":
                        consistency.status = "PASS"
            elif evidence.config.get("semantic_required"):
                consistency = next(metric for metric in outcomes if metric.metric == "output_consistency")
                if consistency.status != "FAIL":
                    consistency.status = "INSUFFICIENT_EVIDENCE"
                    consistency.reason = "No comparable semantic claims"
        terminal = evidence.index["workflow_completed"]
        business_gate = bool(terminal and terminal[-1].summary.get("reconciled") is True)
        business_gate = business_gate and all(evidence.index[kind] for kind in
                                               evidence.spec.get("required_terminal_events", []))
        coordination = next(metric for metric in outcomes if metric.metric == "coordination")
        business_gate = business_gate and not any(check.startswith("Gate violation:")
                                                  for check in coordination.failed_checks)
        if reference is not None:
            business_gate = business_gate and all(terminal[-1].summary.get(key) == value for key, value in reference.items())
        verification = None
        if reference_verifier is not None:
            verification = reference_verifier(execution, terminal[-1].summary if terminal else {})
            business_gate = business_gate and verification.get("verified") is True
        elif evidence.spec.get("independent_target_required"):
            checks = evidence.index["target_verified"]
            if checks and terminal:
                check = checks[-1]
                verification = check.summary
                business_gate = (business_gate and check.status == "passed"
                                 and check.event_id in terminal[-1].dependency_ids
                                 and check.summary.get("verified") is True
                                 and check.summary.get("target_counts") == terminal[-1].summary.get("target_counts")
                                 and check.summary.get("target_checksums") == terminal[-1].summary.get("target_checksums"))
            else:
                business_gate = False
        blocking = {"FAIL", "INSUFFICIENT_EVIDENCE"}
        applicable = [metric for metric in outcomes if metric.status != "NOT_APPLICABLE"]
        scores = [0.0 if metric.status in blocking else metric.score for metric in applicable
                  if metric.score is not None or metric.status in blocking]
        failed = [metric.metric for metric in applicable if metric.status == "FAIL"]
        missing = [metric.metric for metric in applicable if metric.status == "INSUFFICIENT_EVIDENCE"]
        assessed = sum(metric.status not in {"INSUFFICIENT_EVIDENCE", "MEASURED_ONLY"} for metric in applicable)
        if not business_gate and evidence.spec.get("independent_target_required"):
            scores.append(0.0)
        return {"execution_id": execution, "business_gate": business_gate,
                "success": business_gate and not any(metric.status in blocking for metric in outcomes),
                "aggregate_score": sum(scores) / len(scores) if scores else None,
                "numerically_scored_metrics": sum(metric.score is not None for metric in applicable),
                "aggregate_denominator": len(scores),
                "applicable_metrics": len(applicable), "coverage": assessed / len(applicable) if applicable else None,
                "failed_metrics": failed, "missing_evidence_metrics": missing,
                "business_verification": verification,
                "metrics": [metric.model_dump(mode="json") for metric in outcomes]}


def evaluate_saved(root, execution_id, config=None):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", execution_id):
        raise ValueError("Invalid execution identifier")
    directory = root / "results"
    trajectory = [json.loads(line) for line in (directory / f"{execution_id}.jsonl").read_text(encoding="utf-8").splitlines()]
    specification = json.loads((directory / f"{execution_id}.spec.json").read_text(encoding="utf-8"))
    if config is not None:
        specification["config"] = {**specification.get("config", {}), **config}
    result = Evaluator().evaluate(trajectory, **specification)
    (directory / f"{execution_id}.evaluation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result

