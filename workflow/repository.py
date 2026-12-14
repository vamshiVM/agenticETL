import json
import sqlite3


def record_session(directory, run, specification, evaluation, mapping=None):
    """Store workflow and evaluation metadata independently of the ETL target database."""
    with sqlite3.connect(directory / "metadata.db") as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                execution_id TEXT PRIMARY KEY,
                experiment_id TEXT,
                dataset_version TEXT,
                status TEXT NOT NULL,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workflow_artifacts (
                execution_id TEXT NOT NULL REFERENCES sessions(execution_id),
                kind TEXT NOT NULL,
                payload TEXT NOT NULL,
                PRIMARY KEY (execution_id, kind)
            );
        """)
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("""
            INSERT INTO sessions VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(execution_id) DO UPDATE SET payload=excluded.payload, status=excluded.status
        """, (run["execution_id"], run.get("experiment_id"), run.get("dataset_version"),
              run["status"], json.dumps(run)))
        artifacts = {"workflow_specification": specification, "evaluation": evaluation}
        if mapping:
            artifacts["mapping"] = mapping.model_dump(mode="json")
        connection.executemany("""
            INSERT INTO workflow_artifacts VALUES (?, ?, ?)
            ON CONFLICT(execution_id, kind) DO UPDATE SET payload=excluded.payload
        """, [(run["execution_id"], kind, json.dumps(payload)) for kind, payload in artifacts.items()])

