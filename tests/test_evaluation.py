from evaluation.engine import Evaluator
from evaluation.schema import Event


def event(kind, **fields):
    return Event(kind=kind, execution_id="article", trace_id="test", **fields)


def metrics(events, **spec):
    data = Evaluator().evaluate(events, **spec)
    return {metric["metric"]: metric for metric in data["metrics"]}


def test_independent_publication_workflow():
    draft = event("agent_completed", agent_id="writer", summary={"task": "draft"})
    edit = event("agent_completed", agent_id="editor", summary={"task": "edit"},
                 dependency_ids=[draft.event_id])
    sent = event("handoff_sent", source_agent="writer", target_agent="editor", summary={"document": "v1"})
    received = event("handoff_received", source_agent="writer", target_agent="editor", summary={"document": "v1"})
    params = {"workflow_spec": {"tasks": {"draft": [], "edit": ["draft"]}},
              "contracts": {"writer->editor": {"document": "str"}}}
    assert metrics([edit, sent, draft, received], **params)["coordination"]["status"] == "PASS"
    results = metrics([edit, sent, draft], **params)
    assert results["handoff_completeness"]["status"] == "FAIL"
    assert results["execution_efficiency"]["status"] == "INSUFFICIENT_EVIDENCE"


def test_redundancy_distinguishes_retries_and_changed_inputs():
    def tool(version, attempt=0):
        return event("tool_completed", tool_name="review", dataset_version=version, retry_attempt=attempt)
    events = [tool("1"), tool("1", 1), tool("2")]
    assert metrics(events)["cross_agent_redundancy"]["status"] == "PASS"
    assert metrics(events + [tool("1")])["cross_agent_redundancy"]["status"] == "FAIL"


def test_context_corruption_and_contradictions():
    write = event("context_updated", context_version=1, summary={"state": {"policy": "v1"}})
    read = event("context_read", context_version=1, summary={"state": {"policy": "v2"}})
    first = event("agent_completed", summary={"claims": {"count": 25}})
    second = event("agent_completed", summary={"claims": {"count": 26}})
    result = metrics([write, read, first, second])
    assert result["output_consistency"]["status"] == "FAIL"
    assert result["context_preservation"]["status"] == "FAIL"


def test_productive_and_nonprogressing_loops():
    def repair(fingerprint, iteration):
        return event("routing_decision", agent_id="editor", summary={
            "state_fingerprint": fingerprint, "repair_iteration": iteration})
    assert metrics([repair("1", 1), repair("2", 2)])["iteration_efficiency"]["status"] == "PASS"
    assert metrics([repair("1", 1), repair("1", 2)])["iteration_efficiency"]["status"] == "FAIL"


def test_incident_workflow_uses_the_same_evaluator():
    tasks = {"intake": [], "diagnose": ["intake"], "resolve": ["diagnose"], "verify": ["resolve"]}
    rows, completions, contracts = [], {}, {}
    for task, dependencies in tasks.items():
        completed = event("agent_completed", agent_id=task, dataset_version="incident-v1",
                          dependency_ids=[completions[name].event_id for name in dependencies],
                          summary={"task": task, "claims": {"ticket": "INC-42"}})
        rows.append(completed)
        completions[task] = completed
        for upstream in dependencies:
            contracts[f"{upstream}->{task}"] = {"artifact": "str"}
            fields = {"source_agent": upstream, "target_agent": task,
                      "summary": {"artifact": f"INC-42/{upstream}"}}
            rows.extend([event("handoff_sent", **fields), event("handoff_received", **fields)])
        rows.append(event("tool_completed", agent_id=task, dataset_version="incident-v1", tool_name=task))
    rows.extend([
        event("context_updated", agent_id="intake", context_version=1, summary={"state": {"ticket": "INC-42"}}),
        event("context_read", agent_id="diagnose", context_version=1, summary={"state": {"ticket": "INC-42"}}),
        event("routing_decision", agent_id="resolve", summary={"state_fingerprint": "resolution-proposed"}),
        event("resolution_verified", agent_id="verify", status="passed",
              dependency_ids=[completions["verify"].event_id]),
        event("workflow_completed", duration=4.2, summary={"reconciled": True, "outcome": "restored"}),
    ])
    config = {"workflow_spec": {"tasks": tasks, "required_terminal_events": ["resolution_verified"]},
              "contracts": contracts, "reference": {"outcome": "restored"}}
    assert Evaluator().evaluate(rows, **config)["success"]
    defective = [row for row in rows if not (row.kind.startswith("handoff_") and row.target_agent == "resolve")]
    assert "handoff_completeness" in Evaluator().evaluate(defective, **config)["failed_metrics"]

