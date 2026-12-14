"""Read-only business checks. This adapter never calls the ETL preparation code."""

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json

from sqlalchemy import select

from .reference import verify_manifest
from .source import qualify
from .target import KEYS, lineage, rejects, tables

INVARIANTS = {
    "employee names": "SELECT count(*) FROM dim_employee WHERE trim(first_name)='' OR trim(last_name)=''",
    "salary amounts": """SELECT count(*) FROM fact_salary WHERE basic_salary < 0 OR bonus < 0
                         OR deductions < 0 OR total_salary < 0
                         OR abs(total_salary - basic_salary - bonus + deductions) > 0.001""",
    "attendance": """SELECT count(*) FROM fact_attendance WHERE working_hours < 0 OR working_hours > 24
                     OR (attendance_status='PRESENT' AND working_hours=0)
                     OR (attendance_status IN ('ABSENT','LEAVE') AND working_hours!=0)
                     OR attendance_status NOT IN ('PRESENT','ABSENT','LEAVE')""",
}


def verify_source_values(landing, dispositions, connection):
    """Check retained values against source records and dated update inputs."""
    sources = {name: qualify(landing / name).to_dict("records") for name in
               ("employees.csv", "departments.xlsx", "employee_updates.csv",
                "salary_details.csv", "attendance.xlsx")}
    checks = Counter()
    updates = {}
    salary_updates = {}
    for entry in dispositions:
        if entry["source_file"] == "employee_updates.csv" and entry["action"] == "updated":
            row = sources["employee_updates.csv"][entry["source_row"] - 2]
            date = datetime.fromisoformat(row["update_timestamp"].strip())
            date = date.astimezone(timezone.utc) if date.tzinfo else date.replace(tzinfo=timezone.utc)
            employee = row["employee_id"].strip()
            if employee not in updates or updates[employee][0] < date:
                updates[employee] = date, row
            key = employee, date.date().isoformat()
            if key not in salary_updates or salary_updates[key][0] < date:
                salary_updates[key] = date, float(row["updated_salary"])

    def normalized_date(value):
        value = value.strip()
        if "/" in value:
            return datetime.strptime(value, "%m/%d/%Y").date().isoformat()
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()

    def compare(observed, expected):
        for field, value in expected.items():
            checks["compared"] += 1
            if observed is None or observed[field] != value:
                checks["mismatched"] += 1

    target = {}
    for source, table in (("employees.csv", "dim_employee"), ("departments.xlsx", "dim_department"),
                          ("salary_details.csv", "fact_salary"), ("attendance.xlsx", "fact_attendance")):
        target[source] = {tuple(row[key] for key in KEYS[table]): row
                          for row in connection.execute(select(tables[table])).mappings()}
    for entry in dispositions:
        source = entry["source_file"]
        if source not in target or entry["action"] != "loaded":
            continue
        identifier = entry["source_record_id"].strip()
        row = sources[source][entry["source_row"] - 2]
        key = (identifier,)
        if source == "employees.csv":
            expected = {
                "first_name": row.get("first_name", row.get("given_name", "")).strip(),
                "last_name": row.get("last_name", row.get("surname", "")).strip(),
                "email": row.get("email", row.get("email_address", "")).strip().lower(),
                "city": row["city"].strip(), "country": row["country"].strip(),
                "department_id": row["department_id"].strip(),
                "employment_status": row["employment_status"].strip().upper(),
                "hire_date": normalized_date(row["hire_date"]),
                "phone_number": row["phone_number"].strip(),
                "manager_id": row["manager_id"].strip() or None,
            }
            if identifier in updates:
                _, update = updates[identifier]
                expected["department_id"] = update["updated_department_id"].strip()
                expected["employment_status"] = update["updated_employment_status"].strip().upper()
        elif source == "departments.xlsx":
            expected = {field: row[field].strip() for field in
                        ("department_name", "department_location", "department_manager")}
        elif source == "attendance.xlsx":
            key = identifier, normalized_date(row["attendance_date"])
            expected = {"working_hours": float(row["working_hours"]),
                        "attendance_status": row["attendance_status"].strip().upper()}
        else:
            key = identifier, normalized_date(row["effective_date"])
            expected = {"basic_salary": salary_updates[key][1] if key in salary_updates else float(row["basic_salary"]),
                        "bonus": float(row["bonus"]), "deductions": float(row["deductions"]),
                        "currency": row["currency"].strip().upper()}
        compare(target[source].get(key), expected)
    for key, (_, salary) in salary_updates.items():
        compare(target["salary_details.csv"].get(key), {"basic_salary": salary})
    observed_source_counts = Counter(row["source_file"] for row in dispositions)
    for source, rows in sources.items():
        checks["compared"] += 1
        if observed_source_counts[source] != len(rows):
            checks["mismatched"] += 1
    return dict(checks)


def verify_target(engine, execution_id, source_counts, claims, reference_dir, expected_snapshot=None):
    failures = []
    counts, checksums, stale = {}, {}, {}
    with engine.connect() as connection:
        dispositions = list(connection.execute(select(lineage).where(lineage.c.execution_id == execution_id)).mappings())
        rejected = list(connection.execute(select(rejects).where(rejects.c.execution_id == execution_id)).mappings())
        observed_source = Counter(row["source_file"] for row in dispositions)
        if dict(observed_source) != {key: value for key, value in source_counts.items() if value}:
            failures.append("Source counts do not match persisted lineage")
        rejected_index = {(row["source_file"], row["source_row"]): row["reason"] for row in rejected}
        expected_rejects = {(row["source_file"], row["source_row"]): row["reason"]
                            for row in dispositions if row["action"] == "rejected"}
        if rejected_index != expected_rejects:
            failures.append("Reject details do not match persisted dispositions")
        if claims.get("rejected") != len(rejected):
            failures.append("Reported reject count does not match the target")
        accepted = {}
        for source in ("departments.xlsx", "employees.csv", "salary_details.csv", "attendance.xlsx"):
            accepted[source] = Counter(row["source_record_id"].strip() for row in dispositions
                                       if row["source_file"] == source and row["action"] == "loaded")
        source_names = ("departments.xlsx", "employees.csv", "salary_details.csv", "attendance.xlsx")
        updates = {row["source_record_id"].strip() for row in dispositions
                   if row["source_file"] == "employee_updates.csv" and row["action"] == "updated"}
        for (name, table), source in zip(tables.items(), source_names, strict=True):
            keys = KEYS[name]
            records = connection.execute(select(table).order_by(*(table.c[key] for key in keys))).mappings()
            digest = sha256()
            actual_ids = Counter()
            for record in records:
                row = dict(record)
                actual_ids[row[keys[0]]] += 1
                if name == "dim_employee":
                    row["manager_id"] = row["manager_id"] or ""
                digest.update(json.dumps(row, sort_keys=True, separators=(",", ":")).encode() + b"\n")
            counts[name] = sum(actual_ids.values())
            checksums[name] = digest.hexdigest()
            missing = accepted[source] - actual_ids
            excess = actual_ids - accepted[source]
            if name == "fact_salary":
                excess = Counter({key: value for key, value in excess.items() if key not in updates})
            if missing:
                failures.append(f"{name} is missing identifiers from accepted lineage")
            stale[name] = sum(excess.values())
            if stale[name] and expected_snapshot is not None:
                failures.append(f"{name} has unexpected rows")
        observed_invariants = {name: connection.exec_driver_sql(sql).scalar_one() for name, sql in INVARIANTS.items()}
        observed_invariants["foreign keys"] = len(connection.exec_driver_sql("PRAGMA foreign_key_check").all())
        failures.extend(f"Business invariant violated: {name}" for name, count in observed_invariants.items() if count)
        manifest = verify_manifest(connection, reference_dir, execution_id) if (reference_dir / "defects.json").exists() else None
        if manifest and manifest["deviations"]:
            failures.append("Expected manifest dispositions differ from persisted lineage")
        landing = reference_dir.parent / "landing"
        source_verification = verify_source_values(landing, dispositions, connection) if landing.exists() else {}
        if source_verification.get("mismatched"):
            failures.append("Retained values differ from independently checked source fields or updates")
    if counts != claims.get("target_counts"):
        failures.append("Reported target counts differ from actual target counts")
    if checksums != claims.get("target_checksums"):
        failures.append("Reported target checksums differ from actual target values")
    if expected_snapshot is not None and any(expected_snapshot.get(key) != actual for key, actual in
                                             (("target_counts", counts), ("target_checksums", checksums))):
        failures.append("Actual target differs from the independent expected snapshot")
    if manifest is None and expected_snapshot is None:
        failures.append("Independent reference evidence is unavailable")
    return {"verified": not failures, "failures": failures, "target_counts": counts,
            "target_checksums": checksums, "invariants": observed_invariants, "stale_candidates": stale,
            "manifest_checks": manifest["checks"] if manifest else None,
            "source_value_checks": source_verification,
            "oracle_scope": "independent_snapshot" if expected_snapshot is not None else "manifest_and_sql_invariants"}

