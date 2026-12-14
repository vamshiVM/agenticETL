import json

import pandas as pd
import pytest
from sqlalchemy import func, select

from etl.baseline import execute
from etl.generator import generate
from etl.pipeline import extract, prepare
from etl.target import batches, engine_for, load, tables
from etl.transform import dates, joiner


@pytest.fixture
def source(tmp_path):
    generate(tmp_path / "data", 100, seed=18, defect_rate=.02)
    return tmp_path


def test_csv_excel_manifest_and_reconciliation(source):
    frames, checksums = extract(source / "data" / "landing")
    assert len(checksums) == 5
    assert len(frames["departments.xlsx"]) == 10
    manifest = json.loads((source / "data" / "reference" / "defects.json").read_text())
    assert manifest
    prepared = prepare(frames)
    assert prepared.reconcile()
    assert prepared.rejected
    assert any(row["action"] == "deduplicated" for row in prepared.lineage)


def test_target_upsert_and_rollback(source):
    frames, _ = extract(source / "data" / "landing")
    prepared = prepare(frames)
    engine = engine_for(f"sqlite:///{source / 'target.db'}")
    employee = tables["dim_employee"]

    def interrupt(batch):
        if batch == 2:
            raise RuntimeError("interrupt")

    with pytest.raises(RuntimeError):
        load(engine, prepared, "run", "v1", batch_size=5, before_batch=interrupt)
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(employee)) == 0
    expected = load(engine, prepared, "run", "v1")
    assert load(engine, prepared, "run", "v1") == expected
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(employee)) == expected["dim_employee"]
    engine.dispose()


def test_baseline(source):
    result = execute(source, f"sqlite:///{source / 'test.db'}")
    assert result["reconciled"]
    assert result["target_counts"]["dim_employee"] > 0


def test_resume_committed_batches(source):
    frames, _ = extract(source / "data" / "landing")
    prepared = prepare(frames)
    engine = engine_for(f"sqlite:///{source / 'resume.db'}")
    resumed = []

    def fail_after_dimensions(number):
        if number == 3:
            raise RuntimeError("fact batch failure")

    with pytest.raises(RuntimeError):
        load(engine, prepared, "resume", "v1", before_batch=fail_after_dimensions, commit_batches=True)
    with engine.connect() as connection:
        employees = connection.scalar(select(func.count()).select_from(tables["dim_employee"]))
        assert employees == len(prepared.tables["dim_employee"])
        assert connection.scalar(select(func.count()).select_from(batches)) == 3
    counts = load(engine, prepared, "resume", "v1", commit_batches=True,
                  after_batch=lambda number, table, rows, replayed: resumed.append((number, replayed)))
    assert resumed[:3] == [(1, True), (2, True), (3, False)]
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(tables["fact_salary"])) == counts["fact_salary"]
    with pytest.raises(ValueError, match="different load plan"):
        load(engine, prepared, "resume", "changed", commit_batches=True)
    engine.dispose()


def test_dates_and_join_cardinality():
    assert dates(pd.Series(["01/05/2024", "2024-02-31"])).iloc[0] == "2024-01-05"
    assert pd.isna(dates(pd.Series(["2024-02-31"])).iloc[0])
    with pytest.raises(pd.errors.MergeError):
        joiner(pd.DataFrame({"id": [1]}), pd.DataFrame({"id": [1, 1]}), ["id"])

