"""Optional child operation events for deterministic data processing."""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from hashlib import sha256
from time import perf_counter

from pandas import DataFrame, Series
from pandas.util import hash_pandas_object

operation_recorder = ContextVar("etl_operation_recorder", default=None)


def fingerprint(value):
    if isinstance(value, (DataFrame, Series)):
        digest = sha256(hash_pandas_object(value, index=True).values.tobytes())
        digest.update(repr(getattr(value, "columns", None)).encode())
        return digest.hexdigest()
    return None


@contextmanager
def operation(kind, **inputs):
    callback = operation_recorder.get()
    result = {}
    if callback is None:
        yield result
        return
    started = perf_counter()
    event_id = callback("operation_started", summary={"operation_type": kind, **inputs})
    try:
        yield result
    except Exception as error:
        callback("operation_failed", dependency_ids=[event_id], duration=perf_counter() - started,
                 status="failed", error=type(error).__name__, summary={"operation_type": kind, **inputs})
        raise
    else:
        callback("operation_completed", dependency_ids=[event_id], duration=perf_counter() - started,
                 status="success", summary={"operation_type": kind, **inputs, **result})


def tracked(kind, *, scope=None):
    def decorate(function):
        @wraps(function)
        def invoke(*args, **kwargs):
            if operation_recorder.get() is None:
                return function(*args, **kwargs)
            value = args[0] if args else None
            tabular = isinstance(value, (DataFrame, Series))
            fingerprints = [fingerprint(arg) or repr(arg) for arg in args]
            identity = sha256(repr((fingerprints, sorted(kwargs.items()))).encode()).hexdigest() if tabular else None
            with operation(kind, scope=scope or function.__name__,
                           input_fingerprint=identity,
                           input_records=len(value) if tabular else None) as evidence:
                result = function(*args, **kwargs)
                if isinstance(result, (DataFrame, Series)):
                    evidence.update(output_records=len(result), output_fingerprint=fingerprint(result))
                return result
        return invoke
    return decorate

