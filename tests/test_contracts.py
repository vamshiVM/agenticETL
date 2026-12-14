import json

import pytest

from etl.generator import generate
from etl.pipeline import extract, prepare
from evaluation.engine import evaluate_saved
from workflow.agents import Decision
from workflow.runner import run_workflow


async def decide_for_fixture(prompt):
    aliases = {"employees.csv": {"given_name": "first_name"}} if prompt.task == "mapping" else {}
    return Decision(tool=prompt.tools[0], summary="Controlled fixture decision", aliases=aliases), 10, 5


def test_schema_drift_requires_approved_mapping(tmp_path):
    generate(tmp_path / "data", 12, defect_rate=0, rates={"schema_change": 1, "unexpected_column": 1})
    frames, _ = extract(tmp_path / "data" / "landing")
    assert not prepare(frames).tables["dim_employee"]
    repaired = prepare(frames, {"employees.csv": {"given_name": "first_name"}})
    assert len(repaired.tables["dim_employee"]) == 12
    assert repaired.reconcile()
    result = run_workflow(tmp_path, f"sqlite:///{tmp_path / 'target.db'}", decider=decide_for_fixture)
    assert result["target_counts"]["dim_employee"] == 12


@pytest.mark.parametrize("failure,metric", [
    ("missing_handoff", "handoff_completeness"),
    ("incomplete_handoff", "handoff_completeness"),
    ("context_corruption", "context_preservation"),
    ("conflicting_output", "output_consistency"),
])
def test_evaluator_uses_observed_trajectory(tmp_path, failure, metric):
    generate(tmp_path / "data", 12, defect_rate=0, rates={"schema_change": 1})
    result = run_workflow(tmp_path, f"sqlite:///{tmp_path / 'target.db'}", decider=decide_for_fixture,
                          fault={"enabled": True, "target": "mapping", "failure_type": failure})
    assessment = evaluate_saved(tmp_path, result["execution_id"])
    assert next(row["status"] for row in assessment["metrics"] if row["metric"] == metric) == "FAIL"

