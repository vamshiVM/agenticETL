import json
from pathlib import Path
import shutil

import pytest
from sqlalchemy import text

from etl.generator import generate
from etl.target import engine_for
from etl.verification import verify_target
from evaluation.engine import Evaluator
from evaluation.semantic import SemanticFinding
from workflow.agents import Decision
from workflow.capabilities import ScopedInputs
from workflow.runner import run_workflow


async def fixture_decision(prompt):
    return Decision(tool=prompt.required_tool, summary="Controlled decision", aliases=prompt.available_aliases,
                    delegation=prompt.available_workers), 12, 5


@pytest.fixture(scope="module")
def completed(tmp_path_factory):
    root = tmp_path_factory.mktemp("task3-evidence")
    generate(root / "data", 20, defect_rate=0)
    url = f"sqlite:///{root / 'target.db'}"
    run = run_workflow(root, url, decider=fixture_decision)
    assert run["status"] == "completed", run
    identifier = run["execution_id"]
    events = [json.loads(line) for line in (root / "results" / f"{identifier}.jsonl").read_text().splitlines()]
    spec = json.loads((root / "results" / f"{identifier}.spec.json").read_text())
    return root, url, run, events, spec


def assess(completed, change=lambda events: events, **override):
    _, _, _, events, spec = completed
    return Evaluator().evaluate(change(events), **(spec | override))


def test_verified_trajectory_and_measured_only(completed):
    report = assess(completed)
    assert report["success"]
    assert report["business_verification"]["oracle_scope"] == "manifest_and_sql_invariants"
    assert next(m for m in report["metrics"] if m["metric"] == "execution_efficiency")["status"] == "MEASURED_ONLY"
    assert any(row["kind"] == "operation_completed" for row in completed[3])


def test_empty_nested_handoff_is_rejected(completed):
    def change(events):
        return [row | {"summary": row["summary"] | {"findings": row["summary"]["findings"] | {"profiles": {}}}}
                if row["kind"] in {"handoff_sent", "handoff_received"} and row["source_agent"] == "profile" else row
                for row in events]
    report = assess(completed, change)
    metric = next(m for m in report["metrics"] if m["metric"] == "handoff_completeness")
    assert metric["status"] == "FAIL"
    assert any("findings.profiles" in reason for reason in metric["failed_checks"])


def test_missing_context_is_rejected(completed):
    report = assess(completed, lambda events: [row for row in events
                                               if not (row["agent_id"] == "mapping" and row["kind"] == "context_read")])
    assert "context_preservation" in report["failed_metrics"]
    assert not report["success"]


def test_false_terminal_count_and_budget_are_rejected(completed):
    report = assess(completed, lambda events: [
        row | {"summary": row["summary"] | {"target_counts": {"dim_employee": 0}}}
        if row["kind"] == "workflow_completed" else row for row in events])
    assert not report["business_gate"] and report["aggregate_score"] < 1
    report = assess(completed, config={"budgets": {"tokens": 1}})
    assert "execution_efficiency" in report["failed_metrics"] and report["aggregate_score"] < 1


def test_independent_readback_detects_wrong_values(completed, tmp_path):
    root, url, run, _, _ = completed
    database = tmp_path / "target.db"
    shutil.copyfile(Path(url.removeprefix("sqlite:///")), database)
    engine = engine_for(f"sqlite:///{database}")
    try:
        with engine.begin() as connection:
            connection.execute(text("UPDATE dim_employee SET first_name='False'"))
        result = verify_target(engine, run["execution_id"], run["source_counts"], run, root / "data" / "reference")
        assert not result["verified"]
        assert "Reported target checksums differ from actual target values" in result["failures"]
        assert result["source_value_checks"]["mismatched"] > 0
        spoofed = run | {"target_checksums": result["target_checksums"]}
        result = verify_target(engine, run["execution_id"], run["source_counts"], spoofed, root / "data" / "reference")
        assert not result["verified"]
        assert any("Retained values differ" in failure for failure in result["failures"])
    finally:
        engine.dispose()


@pytest.mark.parametrize("statement,expected", [
    ("INSERT INTO dim_department VALUES ('EXTRA','Unexpected','test','')",
     "Reported target counts differ from actual target counts"),
    ("DELETE FROM fact_attendance WHERE employee_id = (SELECT min(employee_id) FROM fact_attendance)",
     "fact_attendance is missing identifiers from accepted lineage"),
])
def test_independent_readback_detects_wrong_key_set(completed, tmp_path, statement, expected):
    root, url, run, _, _ = completed
    database = tmp_path / "target.db"
    shutil.copyfile(Path(url.removeprefix("sqlite:///")), database)
    engine = engine_for(f"sqlite:///{database}")
    try:
        with engine.begin() as connection:
            connection.execute(text(statement))
        result = verify_target(engine, run["execution_id"], run["source_counts"], run, root / "data" / "reference")
        assert not result["verified"]
        assert expected in result["failures"]
    finally:
        engine.dispose()


def test_semantic_contradiction_lowers_aggregate(completed, monkeypatch):
    event_ids = []

    def comparable(events):
        rows = []
        for row in events:
            if row["kind"] == "agent_completed" and row["agent_id"] in {"extract", "profile"}:
                event_ids.append(row["event_id"])
                row = row | {"summary": row["summary"] | {"semantic_scope": "source employee count",
                                                           "semantic_claim": f"Count is {len(event_ids)}"}}
            rows.append(row)
        return rows

    def judge(claims):
        assert [claim["event_id"] for claim in claims] == event_ids
        return SemanticFinding(score=0, contradictory=True, evidence_event_ids=event_ids, explanation="Counts differ")

    monkeypatch.setattr("evaluation.semantic.judge_claims", judge)
    report = assess(completed, comparable, config={"semantic": True})
    assert "output_consistency" in report["failed_metrics"]
    assert not report["success"] and report["aggregate_score"] < 1


def test_scoped_tool_denies_other_artifacts():
    accesses = []
    inputs = ScopedInputs("profile", {"frames": {"source": []}, "prepared": object()},
                          lambda name, allowed: accesses.append((name, allowed)))
    assert inputs["frames"] == {"source": []}
    with pytest.raises(PermissionError):
        inputs["prepared"]
    assert accesses == [("frames", True), ("prepared", False)]


def test_assertion_harness_distinguishes_defect_from_experiment_failure():
    from experiments.assertions import assert_run, expectations

    run = {"status": "completed"}
    expected = expectations("EXP-029")
    evaluation = {"success": False, "business_gate": True,
                  "metrics": [{"metric": "handoff_completeness", "status": "FAIL"}]}
    assert assert_run(run, evaluation, expected)["verified"]
    evaluation["metrics"][0]["status"] = "PASS"
    assert not assert_run(run, evaluation, expected)["verified"]


def test_export_closes_generation_and_uses_sdk_child_observation_type(tmp_path):
    from workflow.telemetry import Recorder

    class Observation:
        def __init__(self):
            self.children = []
            self.closed = False

        def start_observation(self, *, name, as_type, **fields):
            child = Observation()
            self.children.append((name, as_type, child))
            return child

        def update(self, **fields):
            self.fields = fields

        def end(self):
            self.closed = True

    recorder = Recorder(tmp_path, "test", "trace", remote_enabled=False)
    recorder.client = Observation()
    root = recorder.emit("workflow_started")
    start = recorder.emit("llm_generation_started", parent_event_id=root)
    recorder.emit("llm_generation", parent_event_id=root, correlation_id=start, input_tokens=4)
    _, _, remote_root = recorder.client.children[0]
    name, kind, remote_generation = remote_root.children[0]
    assert (name, kind) == ("llm_generation", "generation")
    assert remote_generation.closed and remote_generation.fields["usage_details"] == {"input": 4}

