from dataclasses import dataclass
import json
from hashlib import sha256
from datetime import datetime, timezone
from pathlib import Path
from math import isfinite
from collections import Counter, defaultdict, deque

import pandas as pd

from .source import SCHEMAS, discover, profile, qualify
from .transform import dates, total_salary
from .instrumentation import fingerprint, operation

EMP, DEPT, SAL, UPD, ATT = SCHEMAS
KEYS = {EMP: ["employee_id"], DEPT: ["department_id"], SAL: ["employee_id", "effective_date"],
        UPD: ["employee_id", "update_timestamp"], ATT: ["employee_id", "attendance_date"]}
TABLE = {EMP: "dim_employee", DEPT: "dim_department", SAL: "fact_salary", ATT: "fact_attendance"}
DATE_FIELD = {EMP: "hire_date", SAL: "effective_date", ATT: "attendance_date"}
STATUSES = {"ACTIVE", "INACTIVE", "TERMINATED", "LEAVE"}


def invalid_managers(candidates):
    parent = {key: (row["manager_id"],) for key, (_, row) in candidates.items() if row["manager_id"]}
    children = defaultdict(list)
    invalid = {key for key, manager in parent.items() if manager not in candidates}
    for key, manager in parent.items():
        children[manager].append(key)
    visited = set()
    for key in parent:
        path = set()
        cursor = key
        while cursor in parent and cursor not in visited:
            if cursor in path:
                invalid.add(cursor)
                break
            path.add(cursor)
            cursor = parent[cursor]
        visited.update(path)
    queue = deque(invalid)
    while queue:
        for child in children[queue.popleft()]:
            if child not in invalid:
                invalid.add(child)
                queue.append(child)
    return invalid


@dataclass
class Prepared:
    tables: dict
    lineage: list
    rejected: list
    source_counts: dict
    conflicts: dict

    def reconcile(self):
        observed = Counter(row["source_file"] for row in self.lineage)
        identifiers = {(row["source_file"], row["source_row"]) for row in self.lineage}
        return len(identifiers) == len(self.lineage) and all(
            observed[name] == count for name, count in self.source_counts.items()
        )

    def target_checksums(self):
        result = {}
        for name, records in self.tables.items():
            checksum = sha256()
            for key in sorted(records):
                checksum.update(json.dumps(records[key], sort_keys=True, separators=(",", ":")).encode())
                checksum.update(b"\n")
            result[name] = checksum.hexdigest()
        return result


def extract(landing):
    landing = Path(landing)
    checksums = discover(landing)
    frames = {}
    for name in SCHEMAS:
        with operation("source_qualifier", scope=name, input_fingerprint=checksums[name]) as evidence:
            frames[name] = qualify(landing / name)
            evidence.update(output_records=len(frames[name]), output_fingerprint=fingerprint(frames[name]))
    if discover(landing) != checksums:
        raise ValueError("Source files changed during extraction")
    return frames, checksums


def profiles(frames):
    output = {}
    for name, frame in frames.items():
        with operation("profile", scope=name, input_fingerprint=fingerprint(frame), input_records=len(frame)) as evidence:
            output[name] = profile(frame)
            evidence["output_fingerprint"] = sha256(json.dumps(output[name], sort_keys=True).encode()).hexdigest()
    return output


def prepare(frames, aliases=None):
    tables = {name: {} for name in TABLE.values()}
    lineage, rejected = [], []
    counts = {name: len(frame) for name, frame in frames.items()}
    conflicts = {}
    for name in (DEPT, EMP, SAL, ATT, UPD):
        frame = frames[name]
        raw = frame.to_dict("records")
        frame = frame.rename(columns=(aliases or {}).get(name, {}))
        if not frame.columns.is_unique:
            raise ValueError(f"Ambiguous source mapping for {name}")
        missing = set(SCHEMAS[name]) - set(frame.columns)
        with operation("expression", scope=f"trim:{name}", input_fingerprint=fingerprint(frame),
                       input_records=len(frame)) as evidence:
            normalized = frame.reindex(columns=SCHEMAS[name], fill_value="").apply(lambda col: col.str.strip())
            evidence.update(output_records=len(normalized), output_fingerprint=fingerprint(normalized))
        if name in DATE_FIELD:
            field = DATE_FIELD[name]
            normalized[field] = dates(normalized[field]).fillna("")
        if name == UPD:
            normalized["update_timestamp"] = pd.to_datetime(
                normalized["update_timestamp"], format="ISO8601", errors="coerce", utc=True
            ).dt.strftime("%Y-%m-%dT%H:%M:%SZ").fillna("")
        fields = {"email": str.lower, "employment_status": str.upper, "currency": str.upper,
                  "attendance_status": str.upper, "updated_employment_status": str.upper}
        for field, normalize_value in fields.items():
            if field in normalized:
                normalized[field] = normalized[field].map(normalize_value)
        with operation("deduplication", scope=name, input_fingerprint=fingerprint(normalized),
                       input_records=len(normalized), keys=KEYS[name]) as evidence:
            duplicates = normalized.duplicated()
            conflicting = normalized.loc[~duplicates].duplicated(KEYS[name], keep=False)
            evidence.update(duplicates=int(duplicates.sum()), conflicts=int(conflicting.sum()),
                            output_fingerprint=fingerprint(duplicates))
        conflicts[name] = int(conflicting.sum())
        rows = normalized.to_dict("records")
        outcomes = {}
        candidates = {}
        for index, record in enumerate(rows):
            key = tuple(record[field] for field in KEYS[name])
            reason = "MISSING_COLUMNS" if missing else validate(name, record, tables)
            if missing:
                outcomes[index] = ("rejected", reason)
            elif duplicates.iat[index]:
                outcomes[index] = ("deduplicated", "EXACT_DUPLICATE")
            elif conflicting.get(index, False):
                outcomes[index] = ("rejected", "CONFLICT")
            elif reason:
                outcomes[index] = ("rejected", reason)
            else:
                candidates[key] = (index, record)

        if name == EMP:
            for key in invalid_managers(candidates):
                index, _ = candidates.pop(key)
                outcomes[index] = ("rejected", "MANAGER")
        ordered = candidates.items()
        salary_history = defaultdict(list)
        if name == UPD:
            ordered = sorted(ordered, key=lambda entry: entry[0][1])
            for employee_id, effective_date in sorted(tables["fact_salary"]):
                salary_history[employee_id].append(effective_date)
        for key, (index, row) in ordered:
            if name == UPD:
                from bisect import bisect_right, insort
                employee_id = row["employee_id"]
                day = row["update_timestamp"][:10]
                history = salary_history[employee_id]
                previous = bisect_right(history, day)
                if not previous:
                    outcomes[index] = ("rejected", "SALARY_REFERENCE")
                    continue
                salary_key = (employee_id, day)
                salary = tables["fact_salary"].get(salary_key)
                if salary is None:
                    salary = dict(tables["fact_salary"][(employee_id, history[previous - 1])], effective_date=day)
                    tables["fact_salary"][salary_key] = salary
                    insort(history, day)
                employee = tables["dim_employee"][(row["employee_id"],)]
                employee.update(department_id=row["updated_department_id"],
                                employment_status=row["updated_employment_status"])
                salary["basic_salary"] = row["updated_salary"]
                salary["total_salary"] = total_salary(salary["basic_salary"], salary["bonus"], salary["deductions"])
                outcomes[index] = ("updated", "TIMESTAMP_ORDER")
            else:
                tables[TABLE[name]][key] = row
                outcomes[index] = ("loaded", None)
        repair_fields = ({"hire_date", "email", "employment_status"} if name == EMP
                         else {"currency", "effective_date"} if name == SAL
                         else {"attendance_date", "attendance_status"} if name == ATT else set())
        for index, original in enumerate(raw):
            action, reason = outcomes[index]
            record = rows[index]
            repaired = action == "loaded" and any(
                original.get(field) != record[field] for field in repair_fields if field in original
            )
            entry = dict(source_file=name, source_row=index + 2,
                         source_record_id=original.get("employee_id", original.get("department_id", "")),
                         action=action, reason=reason, repaired=repaired)
            lineage.append(entry)
            if action == "rejected":
                rejected.append({**entry, "original_record": original, "failed_rule": reason,
                                 "stage": "validation", "timestamp": datetime.now(timezone.utc).isoformat()})
    return Prepared(tables, lineage, rejected, counts, conflicts)


def validate(name, row, tables):
    import re
    if not row[KEYS[name][0]]:
        return "MISSING_ID"
    if name in DATE_FIELD and not row[DATE_FIELD[name]]:
        return "DATE"
    if name == DEPT:
        return None if row["department_name"] else "MISSING_NAME"
    if name == EMP:
        if not row["first_name"] or not row["last_name"]:
            return "MISSING_NAME"
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", row["email"]):
            return "EMAIL"
        if row["phone_number"] and not re.fullmatch(r"\+?[0-9]{7,15}", row["phone_number"]):
            return "PHONE"
        if (row["department_id"],) not in tables["dim_department"]:
            return "DEPARTMENT"
        return None if row["employment_status"] in STATUSES else "STATUS"
    missing_employee = (row["employee_id"],) not in tables["dim_employee"]
    if name == SAL:
        if not re.fullmatch(r"[A-Z]{3}", row["currency"]):
            return "CURRENCY"
        if amount(row, ["basic_salary", "bonus", "deductions"]):
            row["total_salary"] = total_salary(row["basic_salary"], row["bonus"], row["deductions"])
            if row["total_salary"] < 0:
                return "AMOUNT"
            return "EMPLOYEE" if missing_employee else None
        return "AMOUNT"
    if name == ATT:
        if not amount(row, ["working_hours"]) or not 0 <= row["working_hours"] <= 24:
            return "ATTENDANCE"
        valid = ((row["attendance_status"] == "PRESENT" and row["working_hours"] > 0)
                 or (row["attendance_status"] in {"ABSENT", "LEAVE"} and row["working_hours"] == 0))
        if not valid:
            return "ATTENDANCE"
        return "EMPLOYEE" if missing_employee else None
    if not row["update_timestamp"]:
        return "DATE"
    if (row["updated_department_id"],) not in tables["dim_department"]:
        return "DEPARTMENT"
    if row["updated_employment_status"] not in STATUSES:
        return "STATUS"
    if not amount(row, ["updated_salary"]):
        return "AMOUNT"
    return "EMPLOYEE" if missing_employee else None


def amount(row, fields):
    try:
        numbers = [float(row[field]) for field in fields]
    except (ValueError, TypeError):
        return False
    if any(not isfinite(number) or number < 0 for number in numbers):
        return False
    row.update(zip(fields, numbers, strict=True))
    return True

