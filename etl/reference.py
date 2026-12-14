from collections import Counter
import json

from sqlalchemy import select

from .target import lineage


def verify_manifest(connection, reference_dir, execution_id):
    """Compare observable dispositions with synthetic defect expectations offline."""
    manifest = json.loads((reference_dir / "defects.json").read_text(encoding="utf-8"))
    rows = connection.execute(select(lineage).where(lineage.c.execution_id == execution_id)).mappings()
    by_row = {(row["source_file"], row["source_row"]): row for row in rows}
    checks = Counter()
    deviations = []
    for defect in manifest:
        number = defect["source_row"]
        if number is None:
            checks["file_level_excluded"] += 1
            continue
        row = by_row.get((defect["source_file"], number))
        expected = defect["expected_handling"]
        if expected == "reject":
            valid = row and row["action"] == "rejected" and row["reason"] == defect["expected_rejection_reason"]
        elif expected == "deduplicate":
            valid = row and row["action"] == "deduplicated"
        else:
            valid = row and row["action"] in {"loaded", "updated"}
        checks["matched" if valid else "deviation"] += 1
        if not valid:
            deviations.append({"source_file": defect["source_file"], "source_row": number,
                               "category": defect["defect_category"], "expected": expected,
                               "observed": dict(row) if row else None})
    return {"checks": dict(checks), "deviations": deviations}

