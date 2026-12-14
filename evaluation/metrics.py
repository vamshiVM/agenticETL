import json
from collections import Counter, defaultdict

import networkx as nx

from .schema import Metric


def at_path(payload, path):
    for key in path.split("/" if "/" in path else "."):
        if not isinstance(payload, dict) or key not in payload:
            return None
        payload = payload[key]
    return payload


class Evidence:
    def __init__(self, events, spec, contracts, config):
        self.events = events
        self.spec = spec
        self.contracts = contracts
        self.config = config
        self.index = defaultdict(list)
        for event in events:
            self.index[event.kind].append(event)

    def result(self, metric, rows=(), failures=(), actual=None, score=None, status=None, expected=None,
               required=None, executed=None, passed=None):
        failures = list(failures)
        rows = list(rows)
        coverage = {}
        if required is not None:
            coverage = {"required": required, "executed": executed, "passed": passed,
                        "failed": executed - passed, "missing": required - executed,
                        "fraction": executed / required if required else None}
        return Metric(execution_id=self.events[0].execution_id, metric=metric, coverage=coverage,
                      status=status or ("FAIL" if failures else "PASS" if rows else "INSUFFICIENT_EVIDENCE"),
                      score=score, actual=actual or {}, expected=expected or {}, failed_checks=failures,
                      evidence_event_ids=list(dict.fromkeys(row.event_id for row in rows)),
                      responsible_agents=sorted({agent for row in rows
                                                 for agent in (row.agent_id, row.source_agent, row.target_agent)
                                                 if agent}),
                      reason="; ".join(failures),
                      recommendations=[f"Review {metric} for the cited evidence."] if failures else [])


def handoff_completeness(e):
    sent, received = defaultdict(list), defaultdict(list)
    for index, kind in ((sent, "handoff_sent"), (received, "handoff_received")):
        for row in e.index[kind]:
            index[row.source_agent, row.target_agent].append(row)
    consumed = {dependency for row in e.index["dependency_consumed"] for dependency in row.dependency_ids
                if row.agent_id == row.target_agent}
    valid = total = executed = 0
    failures, rows = [], []
    for edge, fields in e.contracts.items():
        pair = tuple(edge.split("->", 1))
        outgoing, incoming = sent[pair], received[pair]
        origin = outgoing[0] if len(outgoing) == 1 else None
        destination = incoming[0] if len(incoming) == 1 else None
        rows.extend(row for row in (origin, destination) if row)
        if len(outgoing) > 1 or len(incoming) > 1:
            failures.append(f"{edge} has duplicate exchanges")
        if e.spec.get("correlated_handoffs"):
            total += 1
            if origin and destination:
                executed += 1
                if (origin.correlation_id and origin.correlation_id == destination.correlation_id
                        and origin.event_id in destination.dependency_ids and destination.event_id in consumed
                        and origin.timestamp <= destination.timestamp
                        and origin.dataset_version == destination.dataset_version
                        and destination.summary.get("dataset_version") == (destination.dataset_version or "unversioned")):
                    valid += 1
                else:
                    failures.append(f"{edge} has invalid correlation, version, ordering, or consumption")
            else:
                failures.append(f"{edge} has no complete exchange")
        for field, expected_type in fields.items():
            total += 1
            value = at_path(destination.summary, field) if destination else None
            source = at_path(origin.summary, field) if origin else None
            executed += int(value is not None and source is not None)
            rule = expected_type if isinstance(expected_type, dict) else {"type": expected_type}
            good = (
                origin and destination and value not in (None, "", [], {}) and
                source == value and
                (rule.get("type") is None or type(value).__name__ == rule["type"]) and
                ("equals" not in rule or value == rule["equals"]) and
                ("minimum" not in rule or (isinstance(value, (int, float)) and value >= rule["minimum"]))
            )
            if good:
                valid += 1
            else:
                failures.append(f"{edge} missing or invalid {field}")
    if e.spec.get("correlated_handoffs"):
        expected_edges = {tuple(edge.split("->", 1)) for edge in e.contracts}
        failures.extend(f"Unexpected exchange {pair}" for pair in (sent.keys() | received.keys()) - expected_edges)
    return e.result("handoff_completeness", rows, failures, {"valid": valid, "required": total},
                    valid / total if total else None, required=total, executed=executed, passed=valid,
                    status="NOT_APPLICABLE" if not total and e.spec.get("tasks") else None)


def context_preservation(e):
    writes = e.index["context_updated"]
    reads = e.index["context_read"]
    known = {(row.context_version, field): value for row in writes
             for field, value in row.summary.get("state", {}).items()}
    immutable = set(e.spec.get("immutable_fields", ()))
    immutable_values = {}
    failures = []
    for row in writes:
        for field, value in row.summary.get("state", {}).items():
            if field in immutable and immutable_values.setdefault(field, value) != value:
                failures.append(f"Immutable field changed: {field}")
        allowed = e.spec.get("context_owners", {})
        for field in row.summary.get("state", {}):
            if field in allowed and row.agent_id not in allowed[field]:
                failures.append(f"Unauthorized context write: {field}")
    checked = mismatches = 0
    unknown = []
    required_reads = set(e.spec.get("required_context_reads", ()))
    reads_by_agent = {row.agent_id: row for row in reads}
    required_writes = e.spec.get("required_context_fields", ())
    for agent in sorted(required_reads):
        read = reads_by_agent.get(agent)
        if not read:
            failures.append(f"Missing context read for {agent}")
        elif any(field not in read.summary.get("state", {}) for field in required_writes):
            failures.append(f"Missing required context field for {agent}")
        elif e.spec.get("correlated_handoffs") and not read.dependency_ids:
            failures.append(f"Unlinked context read for {agent}")
        if read:
            missing = set(e.spec.get("required_context_findings", {}).get(agent, ())) - read.summary.get("findings", {}).keys()
            if missing:
                failures.append(f"Missing context findings for {agent}: {', '.join(sorted(missing))}")
    by_id = {row.event_id: row for row in e.events}
    for read in reads:
        for name, finding in read.summary.get("findings", {}).items():
            checked += 1
            sources = [by_id[parent] for parent in read.dependency_ids if parent in by_id]
            if not any((row.kind == "handoff_received" and row.source_agent == name
                        and row.target_agent == read.agent_id and row.summary.get("findings") == finding)
                       or (row.kind == "context_updated" and row.agent_id == name
                           and row.summary.get("finding") == finding)
                       for row in sources):
                mismatches += 1
                failures.append(f"Context finding mismatch: {read.agent_id}/{name}")
    for row in reads:
        for field, value in row.summary.get("state", {}).items():
            key = (row.context_version, field)
            if key in known:
                checked += 1
                if known[key] != value:
                    mismatches += 1
                    failures.append(f"Context mismatch: {field}")
            else:
                unknown.append(field)
    status = "INSUFFICIENT_EVIDENCE" if not failures and (not checked or unknown) else None
    return e.result("context_preservation", writes + reads, failures,
                    {"fields_checked": checked, "unverifiable_fields": unknown},
                    score=1 - mismatches / checked if checked and not unknown else None, status=status)


def coordination(e):
    graph = nx.DiGraph()
    event_ids = {row.event_id for row in e.events}
    graph.add_nodes_from(event_ids)
    failures = []
    for row in e.events:
        for parent in row.dependency_ids:
            if parent not in event_ids:
                failures.append(f"Missing dependency {parent}")
            graph.add_edge(parent, row.event_id)
    if not nx.is_directed_acyclic_graph(graph):
        failures.append("Cyclic execution dependencies")
    for kind, prerequisite in e.spec.get("event_gates", {}).items():
        ready = [row.event_id for row in e.index[prerequisite["kind"]]
                 if row.status == prerequisite["status"]]
        for row in e.index[kind]:
            if not any(nx.has_path(graph, event_id, row.event_id) for event_id in ready):
                failures.append(f"Gate violation: {kind} lacks prerequisite {prerequisite['kind']}")
    tasks = {row.summary.get("task"): row for row in e.index["agent_completed"]}
    skipped = {row.summary.get("task") for row in e.index["routing_decision"]
               if row.summary.get("skipped") is True}
    expected = e.spec.get("tasks", {})
    owners = e.spec.get("task_owners", {})
    task_failures = set()
    for task, dependencies in expected.items():
        completion = tasks.get(task)
        if completion is None:
            if task not in skipped or task not in e.spec.get("optional_tasks", []):
                failures.append(f"Missing task {task}")
                task_failures.add(task)
            continue
        if task in owners and completion.agent_id != owners[task]:
            failures.append(f"Unauthorized owner {completion.agent_id} for {task}")
            task_failures.add(task)
        for requirement in dependencies:
            prerequisite = tasks.get(requirement)
            if not prerequisite:
                if requirement not in skipped.intersection(e.spec.get("optional_tasks", [])):
                    failures.append(f"{task} lacks prerequisite {requirement}")
                    task_failures.add(task)
            elif not nx.has_path(graph, prerequisite.event_id, completion.event_id):
                failures.append(f"{task} lacks prerequisite {requirement}")
                task_failures.add(task)
    delegated = [row.summary.get("task") for row in e.index["delegation"]]
    for task in set(delegated):
        if task not in e.spec.get("tasks", {}) or delegated.count(task) > 1:
            failures.append(f"Unexpected delegation: {task}")
    permitted_delegators = e.spec.get("delegators")
    if permitted_delegators is not None:
        for row in e.index["delegation"]:
            if row.source_agent not in permitted_delegators or row.target_agent != row.summary.get("task"):
                failures.append(f"Unauthorized or mismatched delegation: {row.event_id}")
    merges = {row.correlation_id: row for row in e.index["parallel_merge"] if row.correlation_id}
    for group in e.index["parallel_group_started"]:
        merge = merges.get(group.correlation_id)
        group_tasks = set(group.summary.get("tasks", ()))
        expected_completions = {tasks[key].event_id for key in group_tasks if key in tasks}
        if (merge is None or set(merge.summary.get("tasks", ())) != group_tasks
                or not expected_completions <= set(merge.dependency_ids)
                or group.timestamp > merge.timestamp):
            failures.append(f"Missing or invalid parallel merge: {group.correlation_id}")
    unauthorized = [row for row in e.index["artifact_access"] if row.summary.get("authorized") is False]
    failures.extend(f"Unauthorized artifact access by {row.agent_id}" for row in unauthorized)
    return e.result("coordination", [*tasks.values(), *merges.values(), *unauthorized], failures, {"tasks_completed": len(tasks)},
                    score=1 - len(task_failures) / len(expected) if expected else None,
                    expected={"tasks": expected})


def cross_agent_redundancy(e):
    operations = [row for row in e.index["operation_completed"] if row.summary.get("input_fingerprint")]
    parents = {row.parent_event_id for row in operations}
    comparable = operations + [row for row in e.index["tool_completed"]
                               if row.tool_name and row.dataset_version and row.parent_event_id not in parents]
    failures_by_agent = {(row.agent_id, row.retry_attempt) for row in e.index["agent_failed"]}
    keys = set()
    duplicates = []
    exempt = 0
    for row in comparable:
        legacy_retry = row.schema_version == 1 and row.retry_attempt
        justified_retry = row.retry_attempt and (row.agent_id, row.retry_attempt - 1) in failures_by_agent
        if legacy_retry or justified_retry or row.summary.get("purpose") in {"verification", "required_repeat"}:
            exempt += 1
            continue
        key = ((row.summary["operation_type"], row.summary["input_fingerprint"], row.summary.get("scope"))
               if row.kind == "operation_completed" else
               (row.tool_name, row.dataset_id, row.dataset_version,
                json.dumps(row.arguments, sort_keys=True), row.summary.get("scope")))
        if key in keys:
            duplicates.append(row)
        keys.add(key)
    eligible = len(comparable) - exempt
    rate = len(duplicates) / eligible if eligible else None
    failures = ["Unnecessary repeated tool operations"] if rate is not None and rate > e.config.get("redundancy_limit", 0) else []
    return e.result("cross_agent_redundancy", duplicates or comparable, failures,
                    {"redundancy_rate": rate, "comparable_operations": eligible, "exempt_operations": exempt,
                     "observed_operations": len(comparable), "redundant_operations": len(duplicates),
                     "redundant_agents": len({row.agent_id for row in duplicates}),
                     "avoidable_seconds": sum(row.duration or 0 for row in duplicates)},
                    None if rate is None else 1 - rate)


def output_consistency(e):
    facts = {}
    failures, rows, conflicting = [], [], set()
    for row in e.events:
        claims = row.summary.get("claims", {})
        items = list(claims.items())
        items.extend(((claim["entity"], claim["stage"], claim["scope"], claim["measure"]), claim["value"])
                     for claim in row.summary.get("business_claims", []))
        for key, value in items:
            rows.append(row)
            fact_key = (row.dataset_version, key)
            if fact_key in facts and facts[fact_key] != value:
                failures.append(f"Conflicting claim {key}")
                conflicting.add(fact_key)
            facts[fact_key] = value
    return e.result("output_consistency", rows, failures,
                    {"distinct_claims": len(facts), "conflicting_claims": len(conflicting)},
                    score=1 - len(conflicting) / len(facts) if facts else None)


def error_recovery(e):
    failures = e.index["tool_failed"] + e.index["agent_failed"]
    if not failures:
        terminal = e.index["workflow_completed"] or e.index["workflow_failed"]
        return e.result("error_recovery", terminal,
                        status="NOT_APPLICABLE" if e.index["workflow_completed"] else "INSUFFICIENT_EVIDENCE")
    by_incident = {}
    for row in failures:
        incident = row.summary.get("incident")
        by_incident.setdefault(incident or row.event_id, []).append(row)
    recovered = {row.summary.get("incident") for row in e.index["retry_completed"]
                 if row.status == "success"}
    reconciled = any(row.summary.get("reconciled") is True for row in e.index["workflow_completed"])
    if e.spec.get("independent_target_required"):
        reconciled = reconciled and any(row.status == "passed" and row.summary.get("verified") is True
                                       for row in e.index["target_verified"])
    escalated = {row.summary.get("incident") for row in e.index["workflow_failed"]}
    recoverable = {incident for incident, rows in by_incident.items()
                   if rows[-1].summary.get("recoverable", True)}
    checks = []
    for incident, rows in by_incident.items():
        retries = {row.retry_attempt for row in rows + e.index["retry_started"]
                   if row.summary.get("incident", row.event_id) == incident}
        if max(retries) > e.config.get("max_retries", 3):
            checks.append(f"Retry limit exceeded for {incident}")
        if incident in recoverable and (incident not in recovered or not reconciled):
            checks.append(f"Recovery unverified for {incident}")
        if incident not in recoverable and incident not in escalated:
            checks.append(f"Controlled escalation unverified for {incident}")
    count = len(recoverable & recovered) if reconciled else 0
    return e.result("error_recovery", failures + e.index["retry_completed"], checks,
                    {"recovered": count, "recoverable": len(recoverable), "escalated": len(escalated & by_incident.keys())},
                    count / len(recoverable) if recoverable else None)


def iteration_efficiency(e):
    rows = [row for row in e.events if "state_fingerprint" in row.summary]
    graph = nx.DiGraph((row.source_agent, row.target_agent) for row in e.index["handoff_sent"]
                       if row.source_agent and row.target_agent)
    repair = [row for row in rows if row.summary.get("repair_iteration")]
    counts = Counter((row.agent_id, row.summary.get("scope"), row.summary["state_fingerprint"]) for row in repair)
    failed = [key for key, count in counts.items() if count > 1]
    limit = e.config.get("max_repair_iterations", 3)
    checks = ["Repeated repair state"] if failed else []
    if any(row.summary.get("repair_iteration", 0) > limit for row in rows):
        checks.append("Repair iteration limit exceeded")
    if any(row.summary.get("progress") == "regressive" for row in repair):
        checks.append("Repair progress regressed")
    bad = sum(count - 1 for count in counts.values() if count > 1)
    return e.result("iteration_efficiency", rows, checks,
                    {"observed_states": len(rows), "repair_iterations": len(repair),
                     "repeated_iterations": bad, "communication_has_cycle": not nx.is_directed_acyclic_graph(graph)},
                    score=0.0 if checks else 1.0 if repair else None,
                    status="NOT_APPLICABLE" if rows and not repair else None)


def execution_efficiency(e):
    agents = e.index["agent_started"]
    generations = e.index["llm_generation"]
    end = e.index["workflow_completed"] + e.index["workflow_failed"]
    terminal = end[-1] if end else None
    input_tokens = [row.input_tokens for row in generations]
    output_tokens = [row.output_tokens for row in generations]
    token_measurement = sum(input_tokens + output_tokens) if None not in input_tokens + output_tokens else None
    duration = terminal.duration if terminal else None
    processed = terminal.summary.get("source_records") if terminal else None
    input_total = sum(input_tokens) if generations and None not in input_tokens else None
    output_total = sum(output_tokens) if generations and None not in output_tokens else None
    pricing = e.config.get("pricing_per_million", {})
    cost = None
    if input_total is not None and output_total is not None and {"input", "output"} <= pricing.keys():
        cost = (input_total * pricing["input"] + output_total * pricing["output"]) / 1_000_000
    actual = {
        "configured_agents": e.spec.get("configured_agents"),
        "unique_agents": len({row.agent_id for row in agents}),
        "agent_invocations": len(agents),
        "repeated_invocations": len(agents) - len({row.agent_id for row in agents}),
        "tool_calls": len(e.index["tool_started"]),
        "operations": len(e.index["operation_completed"]),
        "llm_calls": len(generations),
        "input_tokens": input_total,
        "output_tokens": output_total,
        "tokens": token_measurement if generations else None,
        "wall_seconds": duration,
        "agent_seconds": sum(row.duration or 0 for row in e.index["agent_completed"]),
        "tool_seconds": sum(row.duration or 0 for row in e.index["tool_completed"]),
        "retry_count": len(e.index["retry_started"]),
        "handoff_bytes": sum(len(row.model_dump_json().encode()) for row in e.index["handoff_sent"]),
        "handoff_payload_bytes": sum(len(json.dumps(row.summary, ensure_ascii=False, separators=(",", ":")).encode())
                                     for row in e.index["handoff_sent"]),
        "context_bytes": sum(row.summary.get("context_bytes", 0) for row in e.index["context_read"]),
        "records_per_second": processed / duration if duration and processed is not None else None,
        "peak_memory_bytes": terminal.summary.get("peak_memory_bytes") if terminal else None,
        "estimated_cost": cost,
    }
    budgets = e.config.get("budgets", {})
    checks = []
    known = 0
    for key, limit in budgets.items():
        field = key.removeprefix("min_")
        if field not in actual or type(limit) not in (int, float) or limit < 0:
            raise ValueError(f"Invalid efficiency budget: {key}")
        value = actual[field]
        if value is not None:
            known += 1
            if (value < limit if key.startswith("min_") else value > limit):
                checks.append(f"{key} violates budget")
    unknown = duration is None or known < len(budgets)
    status = ("FAIL" if checks else "INSUFFICIENT_EVIDENCE" if unknown
              else "MEASURED_ONLY" if not budgets else None)
    passed = known - len(checks)
    return e.result("execution_efficiency", end, checks, actual,
                    score=passed / len(budgets) if budgets else None, status=status, expected=budgets,
                    required=len(budgets), executed=known, passed=passed)


METRICS = (handoff_completeness, context_preservation, coordination, cross_agent_redundancy,
           output_consistency, error_recovery, iteration_efficiency, execution_efficiency)

