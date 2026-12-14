import json
from collections import Counter
from hashlib import sha256
from time import perf_counter
from uuid import uuid4

from .analytics import summarize
from .pipeline import extract, prepare, profiles
from .target import engine_for, load


def execute(root, database_url, before_batch=None):
    start = perf_counter()
    execution_id = f"RUN-{uuid4().hex}"
    frames, checksums = extract(root / "data" / "landing")
    source_profiles = profiles(frames)
    prepared = prepare(frames)
    version = sha256(json.dumps(checksums, sort_keys=True).encode()).hexdigest()
    engine = engine_for(database_url)
    try:
        targets = load(engine, prepared, execution_id, version, before_batch=before_batch)
    finally:
        engine.dispose()
    result = {
        "execution_id": execution_id, "mode": "baseline", "status": "completed",
        "dataset_version": version, "source_counts": prepared.source_counts,
        "target_counts": targets, "source_profiles": source_profiles,
        "target_checksums": prepared.target_checksums(),
        "rejected": len(prepared.rejected),
        "duplicates": sum(row["action"] == "deduplicated" for row in prepared.lineage),
        "repaired": sum(row["repaired"] for row in prepared.lineage),
        "rejection_reasons": dict(Counter(row["reason"] for row in prepared.rejected)),
        "analytics": summarize(prepared),
        "reconciled": prepared.reconcile(), "duration_seconds": perf_counter() - start,
    }
    output = root / "results"
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{execution_id}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result

