import json
import shutil
from pathlib import Path

import yaml
from pydantic import BaseModel, Field
from typing import Literal

from etl.baseline import execute
from etl.generator import generate
from etl.reference import verify_manifest
from etl.target import engine_for
from workflow.runner import run_workflow
from workflow.agents import Decision
from .assertions import assert_run, expectations


class Experiment(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    name: str
    dataset_size: Literal[1000, 10000, 100000] = 1000
    seed: int = 42
    agent_count: Literal[5, 10, 20] = 5
    orchestration: Literal["sequential", "parallel", "conditional", "hierarchical"] = "sequential"
    context_mode: Literal["shared", "isolated"] = "shared"
    repetitions: int = Field(default=1, ge=1)
    defect_rate: float = Field(default=.01, ge=0, le=1)
    mode: Literal["agent", "baseline", "both"] = "agent"


async def fixture_decider(prompt):
    return Decision(tool=prompt.required_tool, summary="Controlled experiment fixture",
                    aliases=prompt.available_aliases, delegation=prompt.available_workers), None, None


def run_experiment(root, config_path, *, mocked=False, employee_count=None, dataset_template=None):
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    spec = Experiment.model_validate(config["experiment"])
    output = root / "results"
    output.mkdir(parents=True, exist_ok=True)
    expected = config.get("assertions", expectations(spec.id))
    config["verification"] = {"decision_source": "mock" if mocked else "model",
                              "employee_count": employee_count or spec.dataset_size, "assertions": expected}
    (output / f"{spec.id}.config.json").write_text(json.dumps(config, indent=2))
    runs = []
    for repetition in range(spec.repetitions):
        working = root / "experiments" / "runs" / spec.id / f"seed-{spec.seed}-repeat-{repetition + 1}"
        if dataset_template is None:
            generate(working / "data", employee_count or spec.dataset_size, spec.seed, spec.defect_rate,
                     config.get("defect_rates"))
        else:
            shutil.copytree(dataset_template, working / "data", dirs_exist_ok=True)
        if spec.mode in {"baseline", "both"}:
            url = f"sqlite:///{(working / 'data' / 'baseline.db').as_posix()}"
            baseline = execute(working, url)
            baseline["experiment_id"] = spec.id
            baseline["reference_checks"] = manifest_checks(working, url, baseline["execution_id"])
            baseline["experiment_assertions"] = assert_run(baseline, {}, expected)
            (output / f"{baseline['execution_id']}.json").write_text(json.dumps(baseline, indent=2))
            runs.append(baseline)
        if spec.mode in {"agent", "both"}:
            url = f"sqlite:///{(working / 'data' / 'target.db').as_posix()}"
            result = run_workflow(working, url,
                                  spec.agent_count, spec.orchestration, spec.context_mode, spec.id,
                                  config.get("failure_injection"), recovery=config.get("recovery"),
                                  evaluation_config=config.get("evaluation"),
                                  decider=fixture_decider if mocked else None)
            for artifact in (working / "results").glob(f"{result['execution_id']}.*"):
                (output / artifact.name).write_bytes(artifact.read_bytes())
            if result["status"] == "completed":
                result["reference_checks"] = manifest_checks(working, url, result["execution_id"])
            evaluation = json.loads((output / f"{result['execution_id']}.evaluation.json").read_text())
            result["experiment_assertions"] = assert_run(result, evaluation, expected)
            (output / f"{result['execution_id']}.json").write_text(json.dumps(result, indent=2))
            runs.append(result)
    return runs


def verify_suite(root, scenarios, *, mocked, employee_count=None):
    from datetime import datetime, timezone
    from uuid import uuid4

    suite_id = uuid4().hex
    directory = root / "results" / f"suite-{suite_id}"
    outcomes = []
    result = {"suite_id": suite_id, "decision_source": "mock" if mocked else "model",
              "planned_scenarios": [path.name for path in scenarios], "complete": False, "outcomes": outcomes}
    directory.mkdir(parents=True, exist_ok=True)
    summary_path = directory / "summary.json"
    summary_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    pair = {"shared_context", "isolated_context"}
    paired_template = None
    if pair <= {path.stem for path in scenarios}:
        paired_template = directory / "paired-inputs"
        generate(paired_template, employee_count or 1000, 42, .01)
    for path in scenarios:
        try:
            runs = run_experiment(directory, path, mocked=mocked, employee_count=employee_count,
                                  dataset_template=paired_template if path.stem in pair else None)
        except Exception as error:
            outcomes.append({"scenario": path.name, "status": "blocked", "error_type": type(error).__name__})
        else:
            verified = all(run["experiment_assertions"]["verified"] for run in runs)
            outcomes.append({"scenario": path.name, "status": "verified" if verified else "failed",
                             "runs": [{key: run.get(key) for key in
                                       ("execution_id", "status", "mode", "decision_source", "model_id",
                                        "agents", "orchestration", "context", "duration_seconds",
                                        "experiment_assertions")} for run in runs]})
        result["context_comparison"] = compare_context_pair(directory)
        summary_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    result.update(complete=True, finished_at=datetime.now(timezone.utc).isoformat())
    summary_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def compare_context_pair(root):
    measurements = []
    for identifier in ("EXP-013", "EXP-014"):
        for run in compare_runs(root, identifier)["runs"]:
            evaluation = run.get("evaluation", {})
            metrics = {row["metric"]: row for row in evaluation.get("metrics", [])}
            actual = metrics.get("execution_efficiency", {}).get("actual", {})
            measurements.append({key: run.get(key) for key in (
                "execution_id", "context", "dataset_version", "target_checksums", "model_id", "status")} |
                {key: actual.get(key) for key in ("input_tokens", "output_tokens", "tokens", "wall_seconds",
                                                  "handoff_payload_bytes", "context_bytes", "operations")} |
                {"business_gate": evaluation.get("business_gate")})
    if len(measurements) != 2:
        return {"measurements": measurements, "paired": False}
    left, right = measurements
    return {"measurements": measurements,
            "paired": bool(left["dataset_version"] and all(left[key] == right[key] for key in
                                                            ("dataset_version", "model_id"))),
            "same_target_checksums": bool(left["target_checksums"] and
                                          left["target_checksums"] == right["target_checksums"])}


def manifest_checks(working, database, execution_id):
    engine = engine_for(database)
    try:
        with engine.connect() as connection:
            return verify_manifest(connection, working / "data" / "reference", execution_id)
    finally:
        engine.dispose()


def compare_runs(root, experiment_id):
    directory = root / "results"
    results = []
    for artifact in directory.glob("RUN-*.json"):
        if artifact.name.count(".") != 1:
            continue
        row = json.loads(artifact.read_text(encoding="utf-8"))
        if row.get("experiment_id") == experiment_id:
            evaluation = directory / f"{row['execution_id']}.evaluation.json"
            if evaluation.exists():
                row["evaluation"] = json.loads(evaluation.read_text(encoding="utf-8"))
            results.append(row)
    baseline = {row.get("dataset_version"): row for row in results if row.get("mode") == "baseline"}
    comparisons = []
    for row in results:
        reference = baseline.get(row.get("dataset_version"))
        if row.get("mode") == "baseline" or reference is None:
            continue
        comparison = {"agent_run": row["execution_id"], "baseline_run": reference["execution_id"],
                      "same_target_contents": (row.get("target_checksums") == reference["target_checksums"]
                                               if row.get("target_checksums") else None),
                      "wall_seconds_delta": row["duration_seconds"] - reference["duration_seconds"]}
        comparisons.append(comparison)
    return {"experiment_id": experiment_id, "run_count": len(results), "runs": results,
            "baseline_comparisons": comparisons}


def smoke():
    import pytest

    code = pytest.main(["-q", str(Path(__file__).resolve().parents[1] / "tests")])
    if code:
        raise SystemExit(code)
    return {"status": "passed", "scope": "local tests, with explicitly mocked agent decisions"}

