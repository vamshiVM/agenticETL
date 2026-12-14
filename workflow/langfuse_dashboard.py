"""Provision the shared Langfuse evaluation dashboard on demand."""

import os
from itertools import count
from urllib.parse import urlsplit

import httpx


DASHBOARD_NAME = "AgenticETL Task 3 Evaluation"
API = "/api/public/unstable"
METRICS = (
    "handoff_completeness", "context_preservation", "coordination", "cross_agent_redundancy",
    "output_consistency", "error_recovery", "iteration_efficiency", "execution_efficiency",
)


def _request(client, method, path, **kwargs):
    response = client.request(method, f"{API}/{path}", **kwargs)
    response.raise_for_status()
    return response.json()


def _find(client, resource, name):
    limit = 50
    for page in count(1):
        result = _request(client, "GET", resource, params={"page": page, "limit": limit})
        rows = result["data"]
        match = next((row for row in rows if row["name"] == name), None)
        if match is not None or len(rows) < limit:
            return match


def provision_dashboard(client):
    existing = _find(client, "dashboards", DASHBOARD_NAME)
    if existing is not None:
        return {"status": "reused", "name": DASHBOARD_NAME, "dashboard_id": existing["id"]}

    placements = []
    for index, (label, view, measure, aggregation, dimension, names) in enumerate((
        ("Average scores", "scores-numeric", "value", "avg", "name", METRICS),
        ("Status counts", "scores-categorical", "count", "count", "stringValue",
         [f"{metric}.status" for metric in METRICS]),
    )):
        name = f"AgenticETL Task 3 — {label}"
        widget = _find(client, "dashboard-widgets", name)
        if widget is None:
            widget = _request(client, "POST", "dashboard-widgets", json={
                "name": name,
                "view": view,
                "metrics": [{"measure": measure, "agg": aggregation}],
                "dimensions": [{"field": dimension}],
                "filters": [{"column": "name", "type": "stringOptions", "operator": "any of", "value": names}],
                "chartType": "HORIZONTAL_BAR",
            })
        placements.append({
            "id": f"agentic-etl-evaluation-{index}",
            "type": "widget",
            "widgetId": widget["id"],
            "x": 6 * index,
            "y": 0,
            "width": 6,
            "height": 6,
        })
    dashboard = _request(client, "POST", "dashboards", json={
        "name": DASHBOARD_NAME,
        "description": "Task 3 collaboration and execution evaluation scores across AgenticETL runs.",
        "definition": {"widgets": placements},
    })
    return {"status": "created", "name": DASHBOARD_NAME, "dashboard_id": dashboard["id"]}


def setup_dashboard():
    host = os.getenv("LANGFUSE_HOST", "").rstrip("/")
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY")
    secret_key = os.getenv("LANGFUSE_SECRET_KEY")
    url = urlsplit(host)
    if not public_key or not secret_key or url.scheme != "https" or not url.hostname:
        return {"status": "failed", "error": "Set LANGFUSE_HOST (HTTPS), LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY."}

    try:
        with httpx.Client(base_url=host, auth=(public_key, secret_key), timeout=20) as client:
            return provision_dashboard(client)
    except httpx.HTTPStatusError as error:
        return {"status": "failed", "http_status": error.response.status_code,
                "error": "Langfuse rejected the dashboard request. Check project permissions and dashboard API support."}
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
        return {"status": "failed", "error": type(error).__name__}
