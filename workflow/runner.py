import asyncio
import json
import os
import shutil
import tempfile
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from uuid import uuid4
from urllib.parse import urlsplit

from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from etl.analytics import summarize
from etl.instrumentation import operation, operation_recorder
from etl.pipeline import extract, prepare, profiles
from etl.source import APPROVED_ALIASES, SCHEMAS, discover
from etl.target import engine_for, load, tables
from etl.verification import verify_target
from evaluation.engine import evaluate_saved
from .agents import AgentInput, Decision, MappingPlan, openai_decider, registry
from .capabilities import ScopedInputs
from .faults import Fault
from .telemetry import Recorder
from .repository import record_session


class GraphState(TypedDict):
    finished: list[str]


class Execution:
    def __init__(self, root, database, count, pattern, context, experiment, fault, decider, recovery,
                 evaluation_config):
        if pattern == "hierarchical" and count == 5:
            raise ValueError("Hierarchical orchestration requires 10 or 20 agents")
        self.root = root
        self.landing = root / "data" / "landing"
        self.output = root / "results"
        self.output.mkdir(parents=True, exist_ok=True)
        self.execution_id = f"RUN-{uuid4().hex}"
        self.database = database
        self.registry = registry(count)
        self.pattern = pattern
        self.context = context
        self.fault = Fault(fault)
        if any(spec.get("enabled") and spec.get("target") not in self.registry for spec in self.fault.specs):
            raise ValueError("Fault target is absent from the selected agent registry")
        self.evaluation_config = evaluation_config or {}
        self.decide = decider or openai_decider()
        self.decision_source = "mock" if decider else "model"
        host = urlsplit(os.getenv("OPENAI_BASE_URL") or "").hostname
        self.provider = ("fixture" if decider else "local_openai_compatible"
                         if host in {"localhost", "127.0.0.1", "::1"} else
                         "openai" if host in {None, "api.openai.com"} else "openai_compatible")
        self.limit = int(os.getenv("MAX_WORKFLOW_STEPS", "100"))
        self.retries = (recovery or {}).get("max_retries", int(os.getenv("MAX_AGENT_RETRIES", "3")))
        self.fallback_enabled = (recovery or {}).get("fallback_enabled", False)
        self.commit_batches = (recovery or {}).get("commit_batches", False)
        self.repair_limit = int(os.getenv("MAX_REPAIR_ITERATIONS", "3"))
        if self.limit < 1 or self.retries < 0 or self.repair_limit < 0:
            raise ValueError("Invalid execution limits")
        self.recorder = Recorder(self.output, self.execution_id, uuid4().hex, experiment,
                                 {"agents": count, "orchestration": pattern, "context": context,
                                  "model": os.getenv("OPENAI_MODEL"), "experiment_id": experiment},
                                 remote_enabled=decider is None and os.getenv("AGENTIC_ETL_DISABLE_REMOTE_EXPORT") != "1")
        self.steps = 0
        self.version = None
        self.context_version = 0
        self.context_writes = {}
        self.required_context_reads = set()
        self.required_context_findings = {}
        self.findings = {}
        self.completions = {}
        self.contracts = {f"{dep}->{task}": {"findings": "dict", "dataset_version": "str"}
                          for task, (_, dependencies, _) in self.registry.items()
                          for dep in dependencies}
        for edge, contract in self.contracts.items():
            origin = edge.split("->", 1)[0]
            attributes = {
                "extract": {"schemas": "dict", "source_counts": "dict", "source_checksums": "dict",
                            "extraction_status": "str"},
                "profile": {"profiles": "dict", "profiled_sources": "list"},
                "mapping": {"mapping_id": "str", "transformations": "list", "prepared_counts": "dict",
                            "rejected_count": {"type": "int", "minimum": 0}},
                "validate": {"validated": {"type": "bool", "equals": True},
                             "rejected": {"type": "int", "minimum": 0}, "approved_counts": "dict"},
                "load": {"target_counts": "dict"},
            }.get(origin, {})
            contract.update({f"findings.{key}": value for key, value in attributes.items()})
            if origin == "profile":
                for source in SCHEMAS:
                    for key, rule in {"columns": "list", "missing": "dict", "rows": "int",
                                      "exact_duplicates": "int", "pandas_dtypes": "dict"}.items():
                        contract[f"findings/profiles/{source}/{key}"] = rule
        self.checkpoint = None
        self.priority = []
        self.optional = ["duplicates"] if pattern == "conditional" and count >= 10 else []
        self.incident = None
        self.injected_order = False
        self.skipped = set()
        self.retry_count = 0
        self.error_count = 0

    def emit(self, kind, **fields):
        fields.setdefault("schema_version", 2)
        fields.setdefault("parent_event_id", self.root_event)
        fields.setdefault("dataset_id", "landing" if self.version else None)
        fields.setdefault("dataset_version", self.version)
        fields.setdefault("dataset_checksum", self.version)
        return self.recorder.emit(kind, **fields)

    def charge(self):
        self.steps += 1
        if self.steps > self.limit:
            raise RuntimeError("Workflow step limit exceeded")

    async def tool(self, task, name, decision, attempt):
        inputs = ScopedInputs(name, vars(self), lambda artifact, allowed: self.emit(
            "artifact_access", agent_id=task, tool_name=name,
            summary={"artifact": artifact, "authorized": allowed}))
        if name == "discover":
            return {"files": list(await asyncio.to_thread(discover, self.landing))}
        if name == "checkpoint":
            checksums = await asyncio.to_thread(discover, self.landing)
            checkpoint_dir = self.root / "checkpoints" / self.execution_id
            checkpoint_dir.mkdir(parents=True)
            for filename in checksums:
                await asyncio.to_thread(shutil.copyfile, self.landing / filename, checkpoint_dir / filename)
            if await asyncio.to_thread(discover, checkpoint_dir) != checksums:
                raise ValueError("Sources changed during checkpoint creation")
            self.checkpoint = checkpoint_dir / "checksums.json"
            self.checkpoint.write_text(json.dumps(checksums), encoding="utf-8")
            self.emit("checkpoint_created", agent_id=task, summary={"files": list(checksums)})
            return {"checkpoint_files": list(checksums)}
        if name == "extract":
            missing_source = self.fault.matches(task, "missing_source", attempt)
            corrupted_csv = self.fault.matches(task, "corrupted_csv", attempt)
            if attempt and self.checkpoint and self.fallback_enabled:
                self.frames, checksums = await asyncio.to_thread(extract, self.checkpoint.parent)
                self.emit("fallback_completed", agent_id=task, summary={"method": "source_checkpoint"})
            elif missing_source or corrupted_csv:
                with tempfile.TemporaryDirectory(dir=self.output) as directory:
                    altered = Path(directory)
                    for filename in SCHEMAS:
                        if filename != "salary_details.csv" or not missing_source:
                            shutil.copyfile(self.landing / filename, altered / filename)
                    if corrupted_csv and not missing_source:
                        (altered / "salary_details.csv").write_bytes(b'employee_id,basic_salary\n"unfinished\n')
                    self.frames, checksums = await asyncio.to_thread(extract, altered)
            else:
                self.frames, checksums = await asyncio.to_thread(extract, self.landing)
            if self.checkpoint and json.loads(self.checkpoint.read_text()) != checksums:
                raise ValueError("Source snapshot changed since checkpoint")
            self.version = sha256(json.dumps(checksums, sort_keys=True).encode()).hexdigest()
            self.emit("dataset_created", agent_id=task)
            return {"dataset_version": self.version, "schemas": {key: list(value) for key, value in self.frames.items()},
                    "source_counts": {key: len(value) for key, value in self.frames.items()},
                    "source_checksums": checksums, "extraction_status": "complete"}
        if name == "profile":
            self.profiles = await asyncio.to_thread(profiles, inputs["frames"])
            return {"profiles": self.profiles, "profiled_sources": list(self.profiles)}
        if name in {"inspect_schema", "inspect_mapping"}:
            return {"observed": {key: list(frame) for key, frame in inputs["frames"].items()},
                    "canonical": SCHEMAS, "approved_aliases": APPROVED_ALIASES}
        if name == "inspect_duplicates":
            from etl.pipeline import KEYS
            return {"duplicate_keys": {key: int(frame.duplicated([col for col in KEYS[key] if col in frame]).sum())
                                       if all(col in frame for col in KEYS[key]) else None
                                       for key, frame in inputs["frames"].items()}}
        if name == "inspect_references":
            frames = inputs["frames"]
            employees = frames["employees.csv"]
            departments = frames["departments.xlsx"]
            ids = employees.get("employee_id")
            values = {}
            for field, reference in (("manager_id", ids), ("department_id", departments.get("department_id"))):
                values[field] = int((employees[field].ne("") & ~employees[field].isin(reference)).sum()) if (
                    field in employees and reference is not None
                ) else None
            return {"unmatched": values}
        if name == "inspect_missing":
            return {"missing": {key: value["missing"] for key, value in inputs["profiles"].items()}}
        if name == "inspect_types":
            from etl.pipeline import DATE_FIELD
            from etl.transform import dates
            frames = inputs["frames"]
            return {"invalid_dates": {key: int(dates(frames[key][field]).isna().sum())
                                      if field in frames[key] else None
                                      for key, field in DATE_FIELD.items()}}
        if name == "expression_rules":
            return {"expressions": ["trim", "normalize status", "basic_salary + bonus - deductions"]}
        if name == "inspect_keys":
            from etl.pipeline import KEYS
            return {"expected_keys": KEYS, "fanout_policy": "reject ambiguous keys before loading"}
        if name == "delegate":
            available = [key for key in self.registry if key != task and key not in self.completions]
            if not set(decision.delegation) <= set(available) or len(set(decision.delegation)) != len(decision.delegation):
                raise ValueError("Invalid supervisor delegation")
            self.priority = decision.delegation
            if self.fault.matches(task, "unnecessary_delegation", attempt):
                repeated = self.priority[:1] or available[:1]
                self.priority = self.priority + repeated + ([] if self.priority else repeated)
            for worker in self.priority:
                self.emit("delegation", source_agent=task, target_agent=worker, summary={"task": worker})
            return {"delegated": self.priority}
        if name == "approve_mapping":
            frames = inputs["frames"]
            for key, aliases in decision.aliases.items():
                if key not in frames or not set(aliases) <= set(frames[key]):
                    raise ValueError("Mapping references an unknown source field")
                if any(APPROVED_ALIASES.get(key, {}).get(source) != target for source, target in aliases.items()):
                    raise ValueError("Mapping alias is outside the approved source dictionary")
                canonical = set(SCHEMAS[key])
                missing = canonical - set(frames[key])
                if set(aliases).intersection(canonical) or not set(aliases.values()) <= missing or len(set(aliases.values())) != len(aliases):
                    raise ValueError("Mapping aliases must fill distinct missing fields")
            self.mapping = MappingPlan(
                mapping_id=f"MAP-{self.execution_id}",
                source_schemas={key: list(frame) for key, frame in frames.items()},
                target_schema={key: list(table.c.keys()) for key, table in tables.items()},
                aliases=decision.aliases, sequence=["normalize", "deduplicate", "validate_references", "apply_updates"],
                dependencies={"apply_updates": ["validate_references"]},
                validation_rules=["required_fields", "format", "referential_integrity", "unique_business_keys"],
                rejection_rules=["reject invalid data", "deduplicate identical records", "reject ambiguous keys"],
                expected_datasets=list(tables),
            )
            self.prepared = await asyncio.to_thread(prepare, frames, self.mapping.aliases)
            (self.output / f"{self.execution_id}.mapping.json").write_text(self.mapping.model_dump_json(indent=2))
            return {"mapping_id": self.mapping.mapping_id, "aliases": self.mapping.aliases,
                    "transformations": self.mapping.sequence,
                    "rejected_count": len(self.prepared.rejected),
                    "prepared_counts": {name: len(rows) for name, rows in self.prepared.tables.items()}}
        if name == "inspect_rules":
            return {"rejections_by_rule": dict(Counter(row["reason"] for row in inputs["prepared"].rejected))}
        if name == "inspect_updates":
            return {"updates_applied": sum(row["action"] == "updated" for row in inputs["prepared"].lineage)}
        if name == "validate":
            prepared = inputs["prepared"]
            if not prepared.reconcile():
                raise ValueError("Validation gate failed")
            self.validated = True
            self.validation_event = self.emit("validation_completed", agent_id=task, status="passed")
            return {"validated": True, "rejected": len(prepared.rejected),
                    "approved_counts": {name: len(rows) for name, rows in prepared.tables.items()}}
        if name == "aggregate":
            return await asyncio.to_thread(summarize, inputs["prepared"])
        if name == "load":
            if not getattr(self, "validated", False):
                raise ValueError("Loading requires validated records")
            prepared = inputs["prepared"]

            def checkpoint_batch(number, table, rows, replayed):
                self.emit("checkpoint_restored" if replayed else "checkpoint_created", agent_id=task,
                          dependency_ids=[self.validation_event], status="success",
                          summary={"batch_number": number, "table": table, "records": rows,
                                   "scope": "committed_batch"})

            def write():
                self.fault.raise_for(task, {"database_connection_failure"}, attempt)
                engine = engine_for(self.database)
                try:
                    return load(engine, prepared, self.execution_id, self.version,
                                before_batch=lambda batch: self.fault.raise_for(
                                    task, {"database_error", "partial_load_failure"}, attempt, batch),
                                commit_batches=self.commit_batches, after_batch=checkpoint_batch)
                finally:
                    engine.dispose()

            try:
                self.targets = await asyncio.to_thread(write)
            except Exception:
                self.emit("database_rollback", agent_id=task, status="failed")
                raise
            self.emit("database_commit", agent_id=task, status="success",
                      dependency_ids=[self.validation_event], summary={"target_counts": self.targets})
            return {"target_counts": self.targets}
        if name == "reconcile":
            return {"reconciled": inputs["prepared"].reconcile(), "target_counts": inputs["targets"]}
        if name == "report":
            return {"targets": inputs["targets"], "source_records": sum(inputs["prepared"].source_counts.values())}
        raise ValueError("Tool is outside the approved registry")

    async def run_tool(self, task, name, decision, attempt, agent_event):
        self.charge()
        arguments = {"aliases": decision.aliases} if decision.aliases else {}
        started = self.emit("tool_started", agent_id=task, tool_name=name, retry_attempt=attempt,
                            arguments=arguments, parent_event_id=agent_event, status="started")
        begin = perf_counter()
        def emit_operation(kind, summary, **fields):
            if name.startswith("inspect_"):
                summary = {**summary, "purpose": "verification"}
            return self.emit(kind, agent_id=task, tool_name=name, retry_attempt=attempt,
                             parent_event_id=started, summary=summary, **fields)

        token = operation_recorder.set(emit_operation)
        try:
            self.fault.raise_for(task, {"tool_failure", "tool_timeout"}, attempt)
            if name == "load":
                with operation("transaction_control", scope="target_load", input_fingerprint=self.version) as evidence:
                    result = await self.tool(task, name, decision, attempt)
                    evidence["output_records"] = sum(result["target_counts"].values())
            else:
                result = await self.tool(task, name, decision, attempt)
        except Exception as error:
            self.emit("tool_failed", agent_id=task, tool_name=name, retry_attempt=attempt,
                      parent_event_id=started, duration=perf_counter() - begin, error=type(error).__name__,
                      status="failed", summary={"incident": f"{task}-retry",
                                                "recoverable": not isinstance(error, (ValueError, FileNotFoundError))})
            raise
        finally:
            operation_recorder.reset(token)
        self.emit("tool_completed", agent_id=task, tool_name=name, retry_attempt=attempt,
                  parent_event_id=started, arguments=arguments, duration=perf_counter() - begin,
                  summary=result, status="success")
        return result

    async def worker(self, task):
        role, requirements, primary = self.registry[task]
        parents = [self.completions[key] for key in requirements if key in self.completions]
        if task in self.optional and not any(value["exact_duplicates"] for value in self.profiles.values()):
            # Conflicting keys still require review.
            from etl.pipeline import KEYS
            any_keys = any(all(col in frame for col in KEYS[key]) and frame.duplicated(KEYS[key]).any()
                           for key, frame in self.frames.items())
            if not any_keys:
                self.skipped.add(task)
                self.emit("routing_decision", agent_id=task, dependency_ids=parents,
                          summary={"task": task, "skipped": True})
                return
        handoffs = {}
        handoff_receipts = {}
        for origin in requirements:
            if origin not in self.findings:
                continue
            payload = {"findings": self.findings[origin], "dataset_version": self.version or "unversioned"}
            if self.fault.matches(task, "missing_handoff"):
                continue
            if self.fault.matches(task, "incomplete_handoff"):
                payload.pop("findings")
            if self.fault.matches(task, "nested_handoff") and origin == "profile":
                payload["findings"] = {**payload["findings"], "profiles": {}}
            correlation = uuid4().hex
            sent = self.emit("handoff_sent", source_agent=origin, target_agent=task,
                             correlation_id=correlation, dependency_ids=[self.completions[origin]], summary=payload)
            received = self.emit("handoff_received", source_agent=origin, target_agent=task,
                                 correlation_id=correlation, dependency_ids=[sent], summary=payload)
            parents.append(received)
            if "findings" in payload:
                handoffs[origin] = payload["findings"]
                handoff_receipts[origin] = received
        state_version = self.context_version
        context_data = dict(self.findings) if self.context == "shared" else handoffs
        presented_version = self.version
        if self.version:
            self.required_context_reads.add(task)
            self.required_context_findings[task] = sorted(
                self.findings if self.context == "shared" else set(requirements) & self.findings.keys())
            state = {"dataset_version": self.version}
            if self.fault.matches(task, "context_corruption"):
                presented_version = "inconsistent-version"
                state["dataset_version"] = presented_version
            links = list(self.context_writes.values()) if self.context == "shared" else list(handoff_receipts.values())
            if self.fault.matches(task, "nested_context") and context_data:
                origin = next(iter(context_data))
                context_data[origin] = {"corrupted": True}
            if not self.fault.matches(task, "missing_context_read"):
                self.emit("context_read", agent_id=task, context_version=state_version, dependency_ids=links,
                          summary={"state": state, "shared_tasks": sorted(context_data), "findings": context_data,
                                   "context_bytes": len(json.dumps(context_data, separators=(",", ":")).encode())})
        optional_tool = {"mapping": "inspect_mapping", "profile": "inspect_schema",
                         "validate": "inspect_rules", "extract": "discover"}.get(task)
        if self.decision_source == "model":
            if task == "extract" and all((self.landing / name).is_file() for name in SCHEMAS):
                optional_tool = None
            if task == "profile" and all(set(frame.columns) == set(SCHEMAS[name])
                                         for name, frame in self.frames.items()):
                optional_tool = None
            if task == "validate" and not self.prepared.rejected:
                optional_tool = None
        tools = [primary, optional_tool] if optional_tool else [primary]
        consumed_recorded = False
        aliases = {}
        if task == "mapping":
            for source, approved in APPROVED_ALIASES.items():
                columns = self.frames[source].columns
                candidates = {key: target for key, target in approved.items()
                              if key in columns and target not in columns}
                if candidates:
                    aliases[source] = candidates
        start = perf_counter()
        for attempt in range(self.retries + 1):
            self.charge()
            agent = self.emit("agent_started", agent_id=task, retry_attempt=attempt, dependency_ids=parents,
                              summary={"task": task, "role": role})
            incident = f"{task}-retry"
            try:
                self.fault.raise_for(task, {"agent_exception", "agent_timeout", "openai_failure"}, attempt)
                available_tools = tools
                for iteration in range(self.repair_limit + 1):
                    self.charge()
                    prompt = AgentInput(task=task, objective=role, tools=available_tools, required_tool=primary,
                                        available_aliases=aliases,
                                        context={"findings": context_data, "business_rules": [
                                            "mandatory names and valid identifiers", "never invent missing information",
                                            "reject ambiguous conflicting duplicate keys", "validate before loading"],
                                                 "dataset_version": presented_version},
                                        available_workers=[key for key in self.registry
                                                           if key != task and key not in self.completions]
                                        if task == "supervisor" else [])
                    begun = perf_counter()
                    generation_start = None
                    if not consumed_recorded:
                        for origin, receipt in handoff_receipts.items():
                            if origin in context_data:
                                parents.append(self.emit("dependency_consumed", agent_id=task, source_agent=origin,
                                                         target_agent=task, dependency_ids=[receipt],
                                                         parent_event_id=agent, summary={"purpose": "model_prompt"}))
                        consumed_recorded = True
                    try:
                        deterministic = (self.decision_source == "model" and len(available_tools) == 1
                                         and task != "supervisor" and not aliases)
                        if deterministic:
                            response = Decision(tool=primary, summary="Execute the mandatory operation")
                            input_tokens = output_tokens = None
                        else:
                            generation_start = self.emit("llm_generation_started", agent_id=task,
                                                         parent_event_id=agent, model_provider=self.provider,
                                                         decision_source=self.decision_source,
                                                         retry_attempt=attempt)
                            response, input_tokens, output_tokens = await self.decide(prompt)
                    except Exception as error:
                        self.emit("llm_generation", agent_id=task, parent_event_id=agent,
                                  correlation_id=generation_start, status="failed", retry_attempt=attempt,
                                  model_provider=self.provider, decision_source=self.decision_source,
                                  duration=perf_counter() - begun, error=type(error).__name__)
                        raise
                    if not deterministic:
                        self.emit("llm_generation", agent_id=task, parent_event_id=agent, input_tokens=input_tokens,
                                  output_tokens=output_tokens, duration=perf_counter() - begun,
                                  model_provider=self.provider, model_id=response._effective_model,
                                  decision_source=self.decision_source, retry_attempt=attempt,
                                  correlation_id=generation_start,
                                  summary={"selected_tool": response.tool, "available_tools": available_tools,
                                           "mandatory": response.tool == primary,
                                           "prompt_bytes": len(prompt.model_dump_json().encode())})
                    self.fault.raise_for(task, {"malformed_output"}, attempt)
                    if response.tool not in available_tools:
                        raise ValueError("Unapproved tool")
                    self.emit("routing_decision", agent_id=task, parent_event_id=agent,
                              decision_source="deterministic" if deterministic else self.decision_source,
                              summary={"task": task, "decision": response.summary, "selected_tool": response.tool,
                                       "available_tools": available_tools, "mandatory": response.tool == primary})
                    if self.fault.matches(task, "cross_agent_profile", attempt):
                        await self.run_tool(task, "profile", Decision(tool="profile", summary="Controlled repeated work"),
                                            attempt, agent)
                    result = await self.run_tool(task, response.tool, response, attempt, agent)
                    if self.fault.matches(task, "repeated_retrieval", attempt):
                        await self.run_tool(task, response.tool, response, attempt, agent)
                    state_hash = sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
                    looping = self.fault.matches(task, "non_progressing_loop", attempt)
                    self.emit("routing_decision", agent_id=task, parent_event_id=agent,
                              summary={"scope": task, "state_fingerprint": state_hash,
                                       "repair_iteration": iteration + 1 if response.tool != primary or looping else 0})
                    if response.tool == primary and not looping:
                        break
                    context_data = {**context_data, task: result}
                    available_tools = [primary]
                else:
                    raise ValueError("Mapping inspection did not converge within the repair limit")
                self.findings[task] = result
                self.context_version += 1
                self.context_writes[task] = self.emit(
                    "context_updated", agent_id=task, context_version=self.context_version,
                    summary={"state": {"dataset_version": self.version} if self.version else {},
                             "owner": task, "finding": result})
                claims = {"dataset_version": self.version} if self.version else {}
                measures = {
                    "extract": ("source", result.get("source_counts", {})),
                    "profile": ("source", {name: profile["rows"] for name, profile in result.get("profiles", {}).items()}),
                    "mapping": ("accepted", result.get("prepared_counts", {})),
                    "validate": ("accepted", result.get("approved_counts", {})),
                    "load": ("accepted", result.get("target_counts", {})),
                    "reconcile": ("accepted", result.get("target_counts", {})),
                }
                stage, counts = measures.get(task, ("", {}))
                business_claims = [{"entity": name, "stage": stage, "scope": "run", "measure": "row_count",
                                    "value": count} for name, count in counts.items()]
                if self.fault.matches(task, "conflicting_output"):
                    claims["dataset_version"] = "contradictory-version"
                    if business_claims:
                        business_claims[0]["value"] += 1
                    self.findings[task] = {**result, "reported_dataset_version": claims["dataset_version"]}
                self.completions[task] = self.emit(
                    "agent_completed", agent_id=task, retry_attempt=attempt, parent_event_id=agent,
                    dependency_ids=parents, duration=perf_counter() - start,
                    summary={"task": task, "claims": claims, "business_claims": business_claims,
                             "semantic_claim": response.summary}
                )
                if attempt:
                    self.emit("retry_completed", agent_id=task, status="success", summary={"incident": incident})
                return
            except Exception as error:
                self.error_count += 1
                retryable = not isinstance(error, (ValueError, FileNotFoundError))
                self.emit("agent_failed", agent_id=task, parent_event_id=agent, error=type(error).__name__,
                          retry_attempt=attempt, summary={"incident": incident, "recoverable": retryable})
                if not retryable or attempt == self.retries or self.steps >= self.limit:
                    self.incident = incident
                    raise
                self.emit("retry_started", agent_id=task, retry_attempt=attempt + 1, summary={"incident": incident})
                self.retry_count += 1
                if self.checkpoint and self.version:
                    try:
                        self.fault.raise_for(task, {"checkpoint_restore_failure"}, attempt)
                        restored, checksums = await asyncio.to_thread(extract, self.checkpoint.parent)
                        if checksums != json.loads(self.checkpoint.read_text()):
                            raise ValueError("Checkpoint checksum mismatch")
                        self.frames = restored
                    except Exception:
                        self.incident = incident
                        raise
                    self.emit("checkpoint_restored", agent_id=task, summary={"verified": True})
                await asyncio.sleep(min(.05 * 2 ** attempt, 1))

    async def dispatch(self, state):
        finished = state["finished"]
        ready = [key for key, (_, requirements, _) in self.registry.items()
                 if key not in finished and set(requirements).issubset(finished)]
        if not ready:
            raise ValueError("Workflow contains unresolved dependencies")
        target = next((key for key in self.registry if key not in finished and key not in ready
                       and self.fault.matches(key, "incorrect_order")), None)
        if not self.injected_order and target is not None:
            ready = [target]
            self.injected_order = True
        if self.pattern == "hierarchical":
            ready.sort(key=lambda task: self.priority.index(task) if task in self.priority else len(self.priority))
        if self.pattern != "parallel":
            ready = ready[:1]
        correlation = None
        if len(ready) > 1:
            correlation = uuid4().hex
            self.emit("parallel_group_started", correlation_id=correlation, summary={"tasks": ready})
        outcomes = await asyncio.gather(*(self.worker(task) for task in ready), return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome
        if len(ready) > 1:
            self.emit("parallel_merge", correlation_id=correlation,
                      dependency_ids=[self.completions[key] for key in ready if key in self.completions],
                      summary={"tasks": ready})
        return {"finished": finished + ready}

    async def run(self):
        graph = StateGraph(GraphState)
        graph.add_node("dispatch", self.dispatch)
        graph.add_edge(START, "dispatch")
        graph.add_conditional_edges("dispatch", lambda state: END if len(state["finished"]) == len(self.registry)
                                    else "dispatch", ["dispatch", END])
        started = perf_counter()
        started_at = datetime.now(timezone.utc).isoformat()
        self.root_event = self.recorder.emit("workflow_started", summary={"pattern": self.pattern, "context": self.context})
        try:
            await graph.compile().ainvoke({"finished": []}, config={"recursion_limit": self.limit + 1})
            analytics = self.findings.get("aggregation")
            if analytics is None:
                token = operation_recorder.set(lambda kind, **fields: self.emit(
                    kind, decision_source="deterministic", **fields))
                try:
                    analytics = await asyncio.to_thread(summarize, self.prepared)
                finally:
                    operation_recorder.reset(token)
            result = {"status": "completed", "reconciled": self.prepared.reconcile(),
                      "source_records": sum(self.prepared.source_counts.values()), "source_counts": self.prepared.source_counts,
                      "target_counts": self.targets, "rejected": len(self.prepared.rejected),
                      "target_checksums": self.prepared.target_checksums(),
                      "duplicates": sum(row["action"] == "deduplicated" for row in self.prepared.lineage),
                      "repaired": sum(row["repaired"] for row in self.prepared.lineage),
                      "source_profiles": self.profiles,
                      "analytics": analytics,
                      "rejection_reasons": dict(Counter(row["reason"] for row in self.prepared.rejected))}
            engine = engine_for(self.database)
            try:
                verification = await asyncio.to_thread(verify_target, engine, self.execution_id,
                                                       self.prepared.source_counts, result,
                                                       self.root / "data" / "reference")
            finally:
                engine.dispose()
            self.target_verification = self.emit("target_verified",
                                                 status="passed" if verification["verified"] else "failed",
                                                 summary=verification)
            result["business_verification"] = verification
            terminal = "workflow_completed"
        except Exception as error:
            result = {"status": "failed", "reconciled": False, "error_type": type(error).__name__,
                      "incident": self.incident}
            terminal = "workflow_failed"
        duration = perf_counter() - started
        dependencies = list(self.completions.values())
        if hasattr(self, "target_verification"):
            dependencies.append(self.target_verification)
        self.emit(terminal, duration=duration, summary=result, dependency_ids=dependencies)
        specification = {
            "workflow_spec": {"tasks": {task: fields[1] for task, fields in self.registry.items()},
                              "optional_tasks": self.optional, "immutable_fields": ["dataset_version"],
                              "configured_agents": len(self.registry),
                              "task_owners": {task: task for task in self.registry},
                              "delegators": ["supervisor"] if "supervisor" in self.registry else [],
                              "correlated_handoffs": True, "independent_target_required": True,
                              "required_context_reads": sorted(self.required_context_reads),
                              "required_context_findings": self.required_context_findings,
                              "required_context_fields": ["dataset_version"],
                              "event_gates": {"database_commit": {"kind": "validation_completed", "status": "passed"}},
                              "required_terminal_events": ["database_commit"]},
            "contracts": {edge: contract for edge, contract in self.contracts.items()
                          if not self.skipped.intersection(edge.split("->"))},
            "config": {"max_retries": self.retries, "max_repair_iterations": self.repair_limit,
                       **self.evaluation_config},
        }
        (self.output / f"{self.execution_id}.spec.json").write_text(json.dumps(specification, indent=2))
        result.update(execution_id=self.execution_id, experiment_id=self.recorder.experiment_id,
                      trace_id=self.recorder.trace_id,
                      duration_seconds=duration, agents=len(self.registry), orchestration=self.pattern, context=self.context,
                      dataset_version=self.version, started_at=started_at,
                      ended_at=datetime.now(timezone.utc).isoformat(),
                      mapping_id=self.mapping.mapping_id if hasattr(self, "mapping") else None,
                      checkpoint=str(self.checkpoint) if self.checkpoint else None,
                      retries=self.retry_count, errors=self.error_count)
        result.update(decision_source=self.decision_source, model_provider=self.provider,
                      model_id=os.getenv("OPENAI_MODEL") if self.decision_source == "model" else None)
        evaluation = evaluate_saved(self.root, self.execution_id)
        result["evaluation_success"] = evaluation["success"]
        (self.output / f"{self.execution_id}.json").write_text(json.dumps(result, indent=2))
        record_session(self.output, result, specification, evaluation, getattr(self, "mapping", None))
        self.recorder.finish(evaluation)
        return result


def run_workflow(root, database, count=5, pattern="sequential", context="shared",
                 experiment=None, fault=None, decider=None, recovery=None, evaluation_config=None):
    return asyncio.run(Execution(Path(root), database, count, pattern, context, experiment,
                                 fault, decider, recovery, evaluation_config).run())

