import json
import os
import threading
from urllib.parse import urlsplit

from evaluation.schema import Event


class Recorder:
    def __init__(self, directory, execution_id, trace_id, experiment_id=None, metadata=None, *, remote_enabled=True):
        self.execution_id = execution_id
        self.trace_id = trace_id
        self.experiment_id = experiment_id
        self.path = directory / f"{execution_id}.jsonl"
        self.lock = threading.Lock()
        self.client = None
        self.export_status = {"state": "disabled" if not remote_enabled else "not_configured",
                              "observations_attempted": 0, "scores_attempted": 0, "errors": []}
        self.observations = {}
        keys = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST")
        if remote_enabled and all(os.getenv(key) for key in keys):
            try:
                from langfuse import Langfuse

                base_url = os.environ[keys[2]]
                host = urlsplit(base_url).hostname or ""
                cloud = host == "cloud.langfuse.com" or host.endswith(".cloud.langfuse.com")
                self.client = Langfuse(public_key=os.environ[keys[0]], secret_key=os.environ[keys[1]],
                                       base_url=base_url,
                                       additional_headers={"x-langfuse-ingestion-version": "4"} if cloud else None)
                self.export_status["state"] = "initialized"
            except Exception as error:
                self.note_export_error("initialize", error)
                self.client = None
        self.metadata = metadata or {}

    def emit(self, kind, **fields):
        row = Event(execution_id=self.execution_id, trace_id=self.trace_id,
                    experiment_id=self.experiment_id, kind=kind, **fields)
        with self.lock:
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(row.model_dump_json() + "\n")
            if self.client:
                try:
                    self.export_status["observations_attempted"] += 1
                    self.export(row)
                except Exception as error:
                    self.note_export_error("observation", error)
                    self.client = None
        return row.event_id

    def note_export_error(self, stage, error):
        self.export_status["state"] = "failed"
        self.export_status["errors"].append({"stage": stage, "error_type": type(error).__name__})

    def export(self, row):
        if row.kind == "llm_generation" and row.correlation_id:
            observation = self.observations.pop(row.correlation_id, None)
            if observation is not None:
                observation.update(model=row.model_id or os.getenv("OPENAI_MODEL"), output=row.summary,
                                   level="ERROR" if row.error else "DEFAULT",
                                   usage_details={key: value for key, value in
                                                  {"input": row.input_tokens, "output": row.output_tokens}.items()
                                                  if value is not None})
                observation.end()
                return
        if row.kind in {"workflow_completed", "workflow_failed", "agent_completed", "agent_failed",
                        "tool_completed", "tool_failed"}:
            observation = self.observations.pop(row.parent_event_id, None)
            if observation is not None:
                observation.update(output=row.summary, level="ERROR" if row.error else "DEFAULT")
                observation.end()
                return
        parent = self.observations.get(row.parent_event_id)
        args = {"name": "llm_generation" if row.kind == "llm_generation_started" else row.kind,
                "metadata": {**self.metadata, "agent": row.agent_id or "",
                                                "tool": row.tool_name or "",
                                                "source_agent": row.source_agent or "",
                                                "target_agent": row.target_agent or "",
                                                "event_id": row.event_id,
                                                "duration_seconds": row.duration}, "input": row.arguments}
        if parent is None:
            args["trace_context"] = {"trace_id": self.trace_id}
            start = self.client.start_observation
        else:
            start = parent.start_observation
        if row.kind in {"llm_generation", "llm_generation_started"}:
            observation = start(as_type="generation", model=row.model_id or os.getenv("OPENAI_MODEL"),
                                usage_details={key: value for key, value in
                                               {"input": row.input_tokens, "output": row.output_tokens}.items()
                                               if value is not None}, **args)
        else:
            observation = start(as_type={"agent_started": "agent", "tool_started": "tool"}.get(row.kind, "span"), **args)
        if row.kind.endswith("_started") and row.kind != "retry_started":
            self.observations[row.event_id] = observation
        else:
            observation.update(output=row.summary)
            observation.end()

    def finish(self, evaluation=None):
        if self.client:
            try:
                if evaluation:
                    from uuid import NAMESPACE_URL, uuid5
                    for metric in evaluation["metrics"]:
                        metric_id = uuid5(NAMESPACE_URL, f"{self.execution_id}/{metric['metric']}/status").hex
                        self.client.create_score(trace_id=self.trace_id, score_id=metric_id,
                                                 name=f"{metric['metric']}.status", value=metric["status"],
                                                 data_type="CATEGORICAL",
                                                 comment=", ".join(metric["evidence_event_ids"][:8]))
                        self.export_status["scores_attempted"] += 1
                        if metric["score"] is not None:
                            score_id = uuid5(NAMESPACE_URL, f"{self.execution_id}/{metric['metric']}/score").hex
                            self.client.create_score(trace_id=self.trace_id, score_id=score_id,
                                                     name=metric["metric"], value=metric["score"],
                                                     data_type="NUMERIC")
                            self.export_status["scores_attempted"] += 1
                self.client.flush()
                self.export_status["state"] = "flushed_unverified"
            except Exception as error:
                self.note_export_error("finish", error)
        (self.path.parent / f"{self.execution_id}.export.json").write_text(
            json.dumps({"trace_id": self.trace_id, **self.export_status}, indent=2), encoding="utf-8")

