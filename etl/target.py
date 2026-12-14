from itertools import batched

from sqlalchemy import (
    JSON, Boolean, Column, Float, ForeignKey, Integer, MetaData, String, Table,
    create_engine, delete, event, select, update,
)
from sqlalchemy.dialects.sqlite import insert

from .source import SCHEMAS

metadata = MetaData()
KEYS = {
    "dim_department": ("department_id",),
    "dim_employee": ("employee_id",),
    "fact_salary": ("employee_id", "effective_date"),
    "fact_attendance": ("employee_id", "attendance_date"),
}
SOURCES = dict(zip(KEYS, ("departments.xlsx", "employees.csv", "salary_details.csv", "attendance.xlsx"), strict=True))
NUMERIC = {"basic_salary", "bonus", "deductions", "total_salary", "working_hours"}
finance_columns = SCHEMAS["salary_details.csv"] + ["total_salary"]
tables = {}
for name, key in KEYS.items():
    fields = finance_columns if name == "fact_salary" else SCHEMAS[SOURCES[name]]
    columns = []
    for field in fields:
        foreign = None
        if field == "department_id" and name == "dim_employee":
            foreign = ForeignKey("dim_department.department_id")
        if field == "employee_id" and name.startswith("fact_"):
            foreign = ForeignKey("dim_employee.employee_id")
        if field == "manager_id":
            foreign = ForeignKey("dim_employee.employee_id", deferrable=True, initially="DEFERRED")
        columns.append(Column(field, Float if field in NUMERIC else String,
                              *([foreign] if foreign else []), primary_key=field in key,
                              nullable=field == "manager_id"))
    tables[name] = Table(name, metadata, *columns)

lineage = Table("record_lineage", metadata,
                Column("execution_id", String, primary_key=True),
                Column("source_file", String, primary_key=True),
                Column("source_row", Integer, primary_key=True),
                Column("source_record_id", String), Column("action", String), Column("reason", String),
                Column("repaired", Boolean))
rejects = Table("rejected_records", metadata,
                Column("execution_id", String, primary_key=True),
                Column("source_file", String, primary_key=True),
                Column("source_row", Integer, primary_key=True),
                Column("source_record_id", String), Column("action", String), Column("reason", String),
                Column("repaired", Boolean),
                Column("failed_rule", String), Column("stage", String), Column("timestamp", String),
                Column("original_record", JSON))
audit = Table("etl_execution_audit", metadata, Column("execution_id", String, primary_key=True),
              Column("record_counts", JSON), Column("dataset_version", String))
batches = Table("etl_load_batches", metadata,
                Column("execution_id", String, primary_key=True),
                Column("batch_number", Integer, primary_key=True),
                Column("identity", JSON, nullable=False))


def engine_for(url):
    engine = create_engine(url)
    if engine.dialect.name != "sqlite":
        raise ValueError("Target database must be SQLite")

    @event.listens_for(engine, "connect")
    def set_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


def write_batch(connection, table, records):
    statement = insert(table)
    keys = [col.name for col in table.primary_key]
    statement = statement.on_conflict_do_update(
        index_elements=keys, set_={name: statement.excluded[name] for name in table.c.keys() if name not in keys}
    )
    connection.execute(statement, list(records))


def update_strategy(connection, table_name, action, values, *, approved):
    """Execute an explicit DML action under a caller-provided authorization policy."""
    if action not in approved or table_name not in tables:
        raise ValueError("Target action is not approved")
    table = tables[table_name]
    key = KEYS[table_name]
    if set(values) - set(table.c.keys()) or any(values.get(field) is None for field in key):
        raise ValueError("Target action requires a complete business key and known fields")
    conditions = [table.c[field] == values[field] for field in key]
    if action == "insert":
        return connection.execute(insert(table), values).rowcount
    if action == "update":
        changes = {field: value for field, value in values.items() if field not in key}
        if not changes:
            raise ValueError("Update requires at least one changed field")
        return connection.execute(update(table).where(*conditions).values(**changes)).rowcount
    if action == "delete":
        return connection.execute(delete(table).where(*conditions)).rowcount
    if action == "reject":
        return 0
    raise ValueError("Unknown target action")


def target_groups(prepared, batch_size):
    for name, table in tables.items():
        records = prepared.tables[name].values()
        if name == "dim_employee":
            records = ({**row, "manager_id": row["manager_id"] or None} for row in records)
        for batch in batched(records, batch_size):
            yield table, batch


def finalize(connection, prepared, execution_id, version, batch_size):
    from sqlalchemy import tuple_

    for table, records in [(lineage, prepared.lineage), (rejects, prepared.rejected)]:
        for batch in batched(records, batch_size):
            write_batch(connection, table, (dict(execution_id=execution_id, **row) for row in batch))
    target_counts = {}
    for name, table in tables.items():
        keys = list(table.primary_key)
        for batch in batched(prepared.tables[name], 200):
            result = connection.execute(select(table).where(tuple_(*keys).in_(batch))).mappings()
            actual = {tuple(row[col.name] for col in keys): dict(row) for row in result}
            for key in batch:
                expected = prepared.tables[name][key].copy()
                if name == "dim_employee":
                    expected["manager_id"] = expected["manager_id"] or None
                if actual.get(key) != expected:
                    raise ValueError(f"Target reconciliation failed for {name}")
        target_counts[name] = len(prepared.tables[name])
    write_batch(connection, audit, [dict(execution_id=execution_id, record_counts=target_counts,
                                        dataset_version=version)])
    return target_counts


def load(engine, prepared, execution_id, version, batch_size=1000, before_batch=None, *,
         commit_batches=False, after_batch=None):
    if batch_size < 1:
        raise ValueError("Batch size must be positive")
    if not prepared.reconcile():
        raise ValueError("Lineage reconciliation failed")
    metadata.create_all(engine)
    if commit_batches:
        return load_resumable(engine, prepared, execution_id, version, batch_size, before_batch, after_batch)
    with engine.begin() as connection:
        for number, (table, batch) in enumerate(target_groups(prepared, batch_size), 1):
            if before_batch:
                before_batch(number)
            write_batch(connection, table, batch)
        return finalize(connection, prepared, execution_id, version, batch_size)


def load_resumable(engine, prepared, execution_id, version, batch_size, before_batch, after_batch):
    import json
    from hashlib import sha256
    from itertools import groupby

    plan_identity = {"version": version, "batch_size": batch_size, "targets": prepared.target_checksums()}
    with engine.begin() as connection:
        previous = connection.scalar(select(batches.c.identity).where(
            batches.c.execution_id == execution_id, batches.c.batch_number == 0))
        if previous is not None and previous != plan_identity:
            raise ValueError("Committed batches belong to a different load plan")
        if previous is None:
            write_batch(connection, batches, [dict(execution_id=execution_id, batch_number=0, identity=plan_identity)])

    def apply(connection, items):
        outcomes = []
        for number, (table, batch) in items:
            fingerprint = sha256(json.dumps(batch, sort_keys=True).encode()).hexdigest()
            identity = {"table": table.name, "checksum": fingerprint}
            previous = connection.scalar(select(batches.c.identity).where(
                batches.c.execution_id == execution_id, batches.c.batch_number == number))
            if previous is not None and previous != identity:
                raise ValueError(f"Committed batch {number} differs from the current batch")
            if previous is None:
                if before_batch:
                    before_batch(number)
                write_batch(connection, table, batch)
                write_batch(connection, batches, [dict(execution_id=execution_id, batch_number=number,
                                                       identity=identity)])
            outcomes.append((number, table.name, len(batch), previous is not None))
        return outcomes

    groups = enumerate(target_groups(prepared, batch_size), 1)
    for dimensions, rows in groupby(groups, key=lambda item: item[1][0].name.startswith("dim_")):
        # Employee manager foreign keys can span dimension batches.
        transactions = [rows] if dimensions else ((row,) for row in rows)
        for transaction in transactions:
            with engine.begin() as connection:
                outcomes = apply(connection, transaction)
            if after_batch:
                for outcome in outcomes:
                    after_batch(*outcome)
    with engine.begin() as connection:
        return finalize(connection, prepared, execution_id, version, batch_size)

