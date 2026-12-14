import csv
import json
import random
from datetime import date
from pathlib import Path

from faker import Faker
from openpyxl import Workbook

from .source import SCHEMAS


def write_source(path, fields, rows):
    if path.suffix == ".xlsx":
        book = Workbook(write_only=True)
        sheet = book.create_sheet()
        sheet.append(fields)
        for row in rows:
            sheet.append([row.get(field, "") for field in fields])
        book.save(path)
    else:
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)


def generate(root, count, seed=42, defect_rate=.01, rates=None):
    if count < 1 or not 0 <= defect_rate <= 1:
        raise ValueError("Invalid record count or defect rate")
    fake = Faker("en_US")
    fake.seed_instance(seed)
    rng = random.Random(seed)
    employees, salaries, updates, attendance = [], [], [], []
    departments = [
        dict(department_id=f"D{i}", department_name=f"Department {i}",
             department_location=fake.city(), department_manager="")
        for i in range(1, 11)
    ]
    for index in range(1, count + 1):
        employee = f"E{index:07}"
        department = f"D{1 + (index - 1) % 10}"
        employees.append(dict(employee_id=employee, first_name=fake.first_name(),
                              last_name=fake.last_name(), email=f"{employee.lower()}@example.test",
                              phone_number=f"+1202{index:07}", department_id=department,
                              manager_id="E0000001" if index > 1 else "",
                              hire_date=fake.date_between_dates(date_start=date(2000, 1, 1),
                                                               date_end=date(2024, 1, 1)).isoformat(),
                              employment_status="ACTIVE", city=fake.city(), country="US"))
        salaries.append(dict(employee_id=employee, basic_salary=rng.randint(30000, 150000),
                             bonus=rng.randint(0, 5000), deductions=500, currency="USD",
                             effective_date="2024-01-01"))
        attendance.append(dict(employee_id=employee, attendance_date="2024-01-02",
                               working_hours=8, attendance_status="PRESENT"))
        if index % 10 == 0:
            updates.append(dict(employee_id=employee, updated_department_id=department,
                                updated_employment_status="ACTIVE", updated_salary=rng.randint(40000, 155000),
                                update_timestamp="2024-02-01T12:00:00"))
    sources = dict(zip(SCHEMAS, [employees, departments, salaries, updates, attendance], strict=True))
    landing, reference = Path(root) / "landing", Path(root) / "reference"
    landing.mkdir(parents=True, exist_ok=True)
    reference.mkdir(parents=True, exist_ok=True)
    for name, rows in sources.items():
        write_source(reference / name, SCHEMAS[name], rows)
    defects = [
        ("employees.csv", "first_name", "", "missing_mandatory", "MISSING_NAME"),
        ("employees.csv", "city", "", "missing_optional", None),
        ("employees.csv", "email", "invalid", "invalid_email", "EMAIL"),
        ("employees.csv", "phone_number", "unknown", "invalid_phone", "PHONE"),
        ("employees.csv", "hire_date", "01/02/2024", "date_format", None),
        ("employees.csv", "hire_date", "2024-02-31", "invalid_date", "DATE"),
        ("employees.csv", "department_id", "UNKNOWN", "department_reference", "DEPARTMENT"),
        ("employees.csv", "manager_id", "UNKNOWN", "manager_reference", "MANAGER"),
        ("employees.csv", "employment_status", " active ", "capitalization_spaces", None),
        ("employees.csv", "employment_status", "UNKNOWN", "invalid_status", "STATUS"),
        ("salary_details.csv", "bonus", "unknown", "incorrect_type", "AMOUNT"),
        ("salary_details.csv", "basic_salary", "-1", "negative_salary", "AMOUNT"),
        ("attendance.xlsx", "working_hours", "28", "invalid_attendance", "ATTENDANCE"),
        ("employees.csv", None, None, "exact_duplicate", None),
        ("employees.csv", "last_name", "Conflict", "conflicting_duplicate", "CONFLICT"),
        ("employee_updates.csv", "updated_salary", "99999", "conflicting_update", "CONFLICT"),
    ]
    manifest = []
    available = {name: list(range(len(rows))) for name, rows in sources.items()}
    # Preserve the root manager for ordinary row-defect experiments.
    if employees:
        available["employees.csv"].remove(0)
    for indices in available.values():
        rng.shuffle(indices)
    rates = rates or {}
    for name, field, replacement, category, reason in defects:
        rate = rates.get(category, defect_rate)
        if not 0 <= rate <= 1:
            raise ValueError(f"Invalid defect rate for {category}")
        indices = available[name]
        for _ in range(min(len(indices), round(len(sources[name]) * rate))):
            index = indices.pop()
            original = sources[name][index]
            changed = dict(original)
            if category == "date_format":
                replacement = date.fromisoformat(original[field]).strftime("%m/%d/%Y")
            if field:
                changed[field] = replacement
            if category in {"conflicting_duplicate", "conflicting_update"} and changed == original:
                changed[field] = f"{original[field]} Jr." if category == "conflicting_duplicate" else int(original[field]) + 1
            if category in {"exact_duplicate", "conflicting_duplicate", "conflicting_update"}:
                sources[name].append(changed)
                row_number = len(sources[name]) + 1
            else:
                sources[name][index] = changed
                row_number = index + 2
            manifest.append(dict(source_file=name, source_row=row_number,
                                 record_identifier=original.get("employee_id", original.get("department_id")),
                                 original_value=original.get(field) if field else original,
                                 corrupted_value=changed.get(field) if field else changed,
                                 defect_category=category, repairable=reason is None,
                                 expected_handling=("reject" if reason else "deduplicate" if category == "exact_duplicate"
                                                    else "retain_or_normalize"),
                                 expected_rejection_reason=reason))
    for name, rows in sources.items():
        fields = list(SCHEMAS[name])
        if name == "employees.csv":
            drift = [("schema_change", "first_name", "given_name", True, None),
                     ("unexpected_column", None, "source_system", True, None),
                     ("missing_column", "email", None, False, "MISSING_COLUMNS")]
            for category, original, changed, repairable, reason in drift:
                probability = rates.get(category, 0)
                if not 0 <= probability <= 1:
                    raise ValueError(f"Invalid defect rate for {category}")
                if rng.random() >= probability:
                    continue
                if original:
                    fields.remove(original)
                if changed:
                    fields.append(changed)
                    for row in rows:
                        row[changed] = row[original] if original else "SYNTHETIC_ERP"
                manifest.append(dict(source_file=name, source_row=None, record_identifier=name,
                                     original_value=original, corrupted_value=changed,
                                     defect_category=category, repairable=repairable,
                                     expected_handling="map_or_ignore" if repairable else "reject",
                                     expected_rejection_reason=reason))
        write_source(landing / name, fields, rows)
    corruption = rates.get("corrupted_source", 0)
    if not 0 <= corruption <= 1:
        raise ValueError("Invalid corrupted source rate")
    if rng.random() < corruption:
        name = "salary_details.csv"
        (landing / name).write_bytes(b'employee_id,basic_salary\n"unterminated\n')
        manifest.append(dict(source_file=name, source_row=None, record_identifier=name,
                             original_value="well-formed CSV", corrupted_value="unterminated quote",
                             defect_category="corrupted_source", repairable=False,
                             expected_handling="stop", expected_rejection_reason="SOURCE_PARSE_FAILURE"))
    (reference / "defects.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"employees": count, "defects": len(manifest), "landing": str(landing)}

