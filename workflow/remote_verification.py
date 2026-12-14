"""Read-only delivery check for a saved Langfuse trace."""

import json
import os
from collections import Counter
from uuid import UUID
from urllib.parse import urlsplit

import httpx


def verify_delivery(root, execution_id):
    if not execution_id.startswith("RUN-") or UUID(execution_id[4:]).hex != execution_id[4:]:
        raise ValueError("Invalid execution identifier")
    directory = root / "results"
    run = json.loads((directory / f"{execution_id}.json").read_text(encoding="utf-8"))
    trace_id = run["trace_id"]
    events = [json.loads(line) for line in (directory / f"{execution_id}.jsonl").read_text(encoding="utf-8").splitlines()]
    required = {"agent_started", "llm_generation", "tool_started", "handoff_sent", "handoff_received"}
    expected = Counter(event["kind"] for event in events if event["kind"] in required)
    host = os.getenv("LANGFUSE_HOST", "")
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY")
    secret_key = os.getenv("LANGFUSE_SECRET_KEY")
    report = {"execution_id": execution_id, "trace_id": trace_id, "expected": dict(expected), "verified": False}
    if not public_key or not secret_key or urlsplit(host).scheme != "https":
        report["status"] = "configuration_unavailable"
    else:
        actual = Counter()
        scores = []
        errors = {}
        with httpx.Client(base_url=host.rstrip("/"), auth=(public_key, secret_key), timeout=15) as client:
            for resource in ("observations", "scores"):
                versions = (2,) if resource == "observations" else (3, 2)
                try:
                    for version in versions:
                        response = client.get(f"/api/public/v{version}/{resource}",
                                              params={"traceId": trace_id, "limit": 100, **(
                                                  {"fields": "core,basic"} if resource == "observations"
                                                  else {"fields": "subject"} if version == 3 else {})})
                        if response.status_code not in {404, 410}:
                            break
                    response.raise_for_status()
                    rows = response.json()["data"]
                    if resource == "observations":
                        actual.update(row.get("name") for row in rows if row.get("traceId") == trace_id)
                    else:
                        scores = [row["name"] for row in rows if row.get("name") and (
                            row.get("traceId") == trace_id
                            or ((subject := row.get("subject") or {}).get("kind") == "trace"
                                and subject.get("id") == trace_id))]
                except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
                    errors[resource] = (error.response.status_code if isinstance(error, httpx.HTTPStatusError)
                                        else type(error).__name__)
        report.update(observations={key: actual[key] for key in sorted(required)}, scores=scores, errors=errors)
        assessment = json.loads((directory / f"{execution_id}.evaluation.json").read_text(encoding="utf-8"))
        expected_scores = {f"{row['metric']}.status" for row in assessment["metrics"]}
        expected_scores.update(row["metric"] for row in assessment["metrics"] if row["score"] is not None)
        report["verified"] = not errors and all(actual[key] >= count for key, count in expected.items()) and expected_scores <= set(scores)
        report["status"] = "verified" if report["verified"] else "not_verified"
    (directory / f"{execution_id}.remote-verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report

