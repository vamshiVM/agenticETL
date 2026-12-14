from pathlib import Path

import pytest

from etl.generator import generate
from evaluation.engine import evaluate_saved
from workflow.agents import Decision, registry
from workflow.runner import run_workflow


async def mock_decider(prompt):
    delegation = prompt.available_workers if prompt.task == "supervisor" else []
    return Decision(tool=prompt.tools[0], summary="Mock decision for a controlled test",
                    delegation=delegation), 15, 4


@pytest.mark.parametrize("count,pattern,context", [(5, "sequential", "shared"), (10, "parallel", "isolated"),
                                                   (10, "conditional", "shared"), (20, "hierarchical", "shared")])
def test_mock_workflows(tmp_path, count, pattern, context):
    generate(tmp_path / "data", 30, defect_rate=0)
    result = run_workflow(tmp_path, f"sqlite:///{tmp_path / 'test.db'}", count, pattern, context,
                          decider=mock_decider)
    assert result["status"] == "completed", result
    assert result["target_counts"]["dim_employee"] == 30
    assessment = evaluate_saved(tmp_path, result["execution_id"])
    metrics = {metric["metric"]: metric for metric in assessment["metrics"]}
    assert metrics["coordination"]["status"] == "PASS"
    assert metrics["execution_efficiency"]["actual"]["unique_agents"] == count - (pattern == "conditional")
    assert assessment["business_gate"]


def test_injected_transaction_retry(tmp_path):
    generate(tmp_path / "data", 30, defect_rate=0)
    result = run_workflow(tmp_path, f"sqlite:///{tmp_path / 'test.db'}", 5, "sequential", "shared",
                          decider=mock_decider, fault={"enabled": True, "target": "load",
                          "failure_type": "partial_load_failure", "trigger": {"batch_number": 2}})
    assert result["status"] == "completed", result
    assessment = evaluate_saved(tmp_path, result["execution_id"])
    metric = next(metric for metric in assessment["metrics"] if metric["metric"] == "error_recovery")
    assert metric["actual"]["recovered"] == 1


def test_registry():
    assert [len(registry(count)) for count in (5, 10, 20)] == [5, 10, 20]


def test_extraction_tool_scope_after_discovery(tmp_path):
    generate(tmp_path / "data", 20, defect_rate=0)
    extraction_choices = []

    async def inspect_then_extract(prompt):
        if prompt.task == "extract":
            extraction_choices.append(prompt.tools)
            assert prompt.required_tool == "extract"
            if len(extraction_choices) == 1:
                return Decision(tool="discover", summary="Inspect available input files"), 15, 4
        return await mock_decider(prompt)

    result = run_workflow(tmp_path, f"sqlite:///{tmp_path / 'test.db'}", decider=inspect_then_extract)
    assert result["status"] == "completed", result
    assert extraction_choices == [["extract", "discover"], ["extract"]]

