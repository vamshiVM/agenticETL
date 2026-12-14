import pandas as pd

from .instrumentation import tracked


def expression(frame, columns):
    result = frame.copy()
    for name, operation in columns.items():
        values = result[name]
        if operation == "strip":
            result[name] = values.str.strip()
        elif operation == "upper":
            result[name] = values.str.strip().str.upper()
        elif operation == "number":
            result[name] = pd.to_numeric(values, errors="coerce")
        elif operation == "date":
            result[name] = dates(values)
        else:
            raise ValueError(f"Unsupported expression {operation}")
    return result


@tracked("expression", scope="date_normalization")
def dates(values):
    iso = pd.to_datetime(values, format="%Y-%m-%d", errors="coerce")
    american = pd.to_datetime(values, format="%m/%d/%Y", errors="coerce")
    return iso.fillna(american).dt.strftime("%Y-%m-%d")


def total_salary(basic, bonus, deductions):
    return basic + bonus - deductions


def filter_rows(frame, column, values):
    return frame.loc[frame[column].isin(values)]


def router(frame, categories):
    if not categories.index.equals(frame.index) or not categories.isin(
        ["valid", "repairable", "rejected"]
    ).all():
        raise ValueError("Each input row must have an approved route")
    return {name: frame.loc[categories.eq(name)] for name in ("valid", "repairable", "rejected")}


@tracked("joiner")
def joiner(left, right, keys, cardinality="many_to_one"):
    result = left.merge(right, on=keys, how="left", validate=cardinality, indicator=True)
    if len(result) != len(left):
        raise ValueError("Join multiplied records")
    return result


def lookup(frame, reference, key):
    return joiner(frame, reference, [key])


@tracked("sorter")
def sorter(frame, keys, remove_exact=False):
    result = frame.sort_values(keys, kind="stable")
    return result.drop_duplicates() if remove_exact else result


@tracked("aggregation")
def aggregator(frame, groups, measures):
    return frame.groupby(groups, dropna=False).agg(measures).reset_index()


def stable_keys(values, namespace):
    from uuid import NAMESPACE_URL, uuid5
    return values.map(lambda value: uuid5(NAMESPACE_URL, f"{namespace}/{value}").hex)


def union(frames):
    columns = list(frames[0])
    if any(list(frame) != columns for frame in frames):
        raise ValueError("Union requires compatible columns")
    return pd.concat(frames, ignore_index=True)


@tracked("rank")
def rank(frame, department, salary):
    return frame.groupby(department)[salary].rank(method="dense", ascending=False)


def normalize(frame, identifiers, repeated):
    return frame.melt(id_vars=identifiers, value_vars=repeated, var_name="field", value_name="value")

