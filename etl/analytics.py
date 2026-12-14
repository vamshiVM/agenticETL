import pandas as pd

from .transform import aggregator, joiner, rank, sorter


def summarize(prepared):
    tables = prepared.tables
    employees = pd.DataFrame(list(tables["dim_employee"].values()),
                             columns=["employee_id", "department_id"])
    departments = pd.DataFrame(list(tables["dim_department"].values()),
                               columns=["department_id", "department_name"])
    salary = pd.DataFrame(list(tables["fact_salary"].values()),
                          columns=["employee_id", "effective_date", "total_salary"])
    attendance = pd.DataFrame(list(tables["fact_attendance"].values()),
                              columns=["employee_id", "working_hours"])
    roster = joiner(employees, departments, ["department_id"]).drop(columns="_merge")
    employment = aggregator(roster, ["department_id"], {"employee_id": "count"})
    salaries = joiner(salary, employees, ["employee_id"]).drop(columns="_merge")
    recent = sorter(salaries, ["effective_date"]).drop_duplicates("employee_id", keep="last")
    recent = recent.assign(rank=rank(recent, "department_id", "total_salary"))
    salary_statistics = {
        key: {"mean": float(part["total_salary"].mean()), "min": float(part["total_salary"].min()),
              "max": float(part["total_salary"].max()), "employees_ranked": int(part["rank"].count())}
        for key, part in recent.groupby("department_id")
    }
    attendance = joiner(attendance, employees, ["employee_id"]).drop(columns="_merge")
    hours = aggregator(attendance, ["department_id"], {"working_hours": "sum"})
    return {"employees_by_department": dict(zip(employment["department_id"], employment["employee_id"], strict=True)),
            "salary_by_department": salary_statistics,
            "attendance_hours_by_department": dict(zip(hours["department_id"], hours["working_hours"], strict=True))}

