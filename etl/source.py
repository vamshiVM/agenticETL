import csv
from pathlib import Path
from hashlib import sha256

import pandas as pd

SCHEMAS = {
    "employees.csv": "employee_id first_name last_name email phone_number department_id manager_id hire_date employment_status city country",
    "departments.xlsx": "department_id department_name department_location department_manager",
    "salary_details.csv": "employee_id basic_salary bonus deductions currency effective_date",
    "employee_updates.csv": "employee_id updated_department_id updated_employment_status updated_salary update_timestamp",
    "attendance.xlsx": "employee_id attendance_date working_hours attendance_status",
}
SCHEMAS = {name: fields.split() for name, fields in SCHEMAS.items()}
APPROVED_ALIASES = {"employees.csv": {"given_name": "first_name", "surname": "last_name",
                                     "email_address": "email"}}


def qualify(source, columns=None, equals=None, connection=None):
    if connection is not None:
        frame = pd.read_sql_table(source, connection).fillna("").astype(str)
    elif Path(source).suffix == ".xlsx":
        frame = pd.read_excel(source, engine="openpyxl", dtype=str, keep_default_na=False)
    else:
        with Path(source).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            header = next(reader, [])
            if not header or len(header) != len(set(header)):
                raise ValueError("CSV header must contain distinct columns")
            records = []
            for row in reader:
                if len(row) != len(header):
                    raise ValueError(f"CSV width mismatch at line {reader.line_num}")
                records.append(row)
        frame = pd.DataFrame(records, columns=header, dtype=str)
    for column, value in (equals or {}).items():
        frame = frame.loc[frame[column].eq(value)]
    return frame if columns is None else frame.loc[:, columns]


def discover(landing):
    return {
        name: sha256((landing / name).read_bytes()).hexdigest()
        for name in SCHEMAS
    }


def profile(frame):
    return {
        "rows": len(frame),
        "columns": list(frame.columns),
        "pandas_dtypes": {name: str(dtype) for name, dtype in frame.dtypes.items()},
        "missing": {col: int(frame[col].str.strip().eq("").sum()) for col in frame},
        "exact_duplicates": int(frame.duplicated().sum()),
    }

