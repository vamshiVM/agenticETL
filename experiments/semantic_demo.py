"""A two-case, real-judge verification using documented synthetic claims."""

from datetime import datetime, timezone
import json
from uuid import uuid4

from evaluation.semantic import judge_claims


CASES = {
    "consistent": ("Exactly 10 employees passed validation.", "The number of validated employees is ten."),
    "contradiction": ("Exactly 10 employees passed validation.", "Exactly 12 employees passed validation."),
}


def verify_semantic(root):
    output = root / "results"
    output.mkdir(parents=True, exist_ok=True)
    cases = []
    for name, statements in CASES.items():
        claims = [{"event_id": f"e{index}", "scope": "validated employee count",
                   "version": "fixture-v1", "text": statement}
                  for index, statement in enumerate(statements, 1)]
        expected = name == "contradiction"
        try:
            answer = judge_claims(claims)
        except Exception as error:
            cases.append({"case": name, "status": "blocked", "error_type": type(error).__name__,
                          "claims": claims, "expected_contradiction": expected})
        else:
            cases.append({"case": name, "status": "verified" if answer.contradictory == expected else "failed",
                          "claims": claims, "expected_contradiction": expected,
                          "finding": {**answer.model_dump(), **answer._telemetry}})
    identifier = uuid4().hex
    report = {"verification_id": identifier, "finished_at": datetime.now(timezone.utc).isoformat(),
              "decision_source": "model", "claims_source": "controlled_fixture", "cases": cases}
    (output / f"semantic-verification-{identifier}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report

