import json
import os
from pathlib import Path

import networkx as nx
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="AgenticETL Evaluation", layout="wide")
st.title("AgenticETL Evaluation")
directory = Path(st.sidebar.text_input("Results directory", "results"))
suite_dirs = sorted(path for path in directory.glob("suite-*") if (path / "results").is_dir())
if suite_dirs:
    suite = st.sidebar.selectbox("Execution collection", ["Project runs", *[path.name for path in suite_dirs]])
    if suite != "Project runs":
        directory = directory / suite / "results"
runs = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(directory.glob("RUN-*.json"))
        if path.name.count(".") == 1]
if not runs:
    st.info("Run an experiment or baseline to populate this dashboard.")
    st.stop()
indexed = {run["execution_id"]: run for run in runs}
selected = st.sidebar.selectbox("Execution", indexed)
run = indexed[selected]
file = directory / f"{selected}.evaluation.json"
assessment = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
page = st.sidebar.radio("View", ["Experiment overview", "ETL data quality", "Evaluation", "Trajectory",
                               "Agent scalability", "Context comparison", "Orchestration comparison",
                               "Failure and recovery", "Traditional versus agentic ETL", "Experiment details",
                               "Handoff and context", "Redundancy and iteration", "Semantic evaluation"])


def trajectory_events():
    path = directory / f"{selected}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def saved_metrics(execution_id):
    path = directory / f"{execution_id}.evaluation.json"
    if not path.exists():
        return {}, {}
    report = json.loads(path.read_text(encoding="utf-8"))
    return report, {metric["metric"]: metric for metric in report["metrics"]}


def comparison_table():
    rows = []
    for item in runs:
        report, metrics = saved_metrics(item["execution_id"])
        efficiency = metrics.get("execution_efficiency", {}).get("actual", {})
        redundancy = metrics.get("cross_agent_redundancy", {}).get("actual", {})
        recovery = metrics.get("error_recovery", {}).get("actual", {})
        row = {key: item.get(key) for key in ("execution_id", "experiment_id", "agents", "orchestration",
                                              "context", "status", "duration_seconds", "reconciled")}
        row.update(mode=item.get("mode", "agent"), score=report.get("aggregate_score"),
                   coverage=report.get("coverage"), decision_source=item.get("decision_source"),
                   model_id=item.get("model_id"), dataset_version=item.get("dataset_version"),
                   business_gate=report.get("business_gate"),
                   experiment_verified=item.get("experiment_assertions", {}).get("verified"),
                   success=report.get("success"),
                   tokens=efficiency.get("tokens"), tool_calls=efficiency.get("tool_calls"),
                   input_tokens=efficiency.get("input_tokens"), output_tokens=efficiency.get("output_tokens"),
                   context_bytes=efficiency.get("context_bytes"), operations=efficiency.get("operations"),
                   agent_invocations=efficiency.get("agent_invocations"),
                   handoff_bytes=efficiency.get("handoff_bytes"), redundancy=redundancy.get("redundancy_rate"),
                   recovered=recovery.get("recovered"), recoverable=recovery.get("recoverable"))
        rows.append(row)
    return pd.DataFrame(rows)


if page == "Experiment overview":
    table = comparison_table()
    completed = sum(item.get("status") == "completed" for item in runs)
    cols = st.columns(4)
    cols[0].metric("Executions", len(runs))
    cols[1].metric("Completed", completed)
    cols[2].metric("Failed", len(runs) - completed)
    cols[3].metric("Average duration", f"{table.duration_seconds.mean():.2f} s")
    st.write({"experiments": table.experiment_id.nunique(), "completion_rate": completed / len(runs),
              "measured_tokens": table.tokens.sum(min_count=1),
              "recovery_rate": table.recovered.sum() / table.recoverable.sum()
              if table.recoverable.sum() else None})
    st.dataframe(table)
elif page == "ETL data quality":
    st.json({key: run.get(key) for key in ("source_counts", "target_counts", "reconciled", "rejected",
                                          "duplicates", "repaired", "rejection_reasons", "source_profiles",
                                          "reference_checks", "business_verification")})
elif page == "Evaluation":
    if not assessment:
        st.info("This execution has no saved agent evaluation.")
    else:
        st.write("Business correctness gate", assessment["business_gate"])
        st.write("Overall acceptance", assessment["success"])
        st.write("Evaluation coverage", assessment.get("coverage", "Unavailable in historical report"))
        st.write("Aggregate denominator", assessment.get("aggregate_denominator", "Unavailable in historical report"))
        for metric in assessment["metrics"]:
            with st.expander(f"{metric['metric']} · {metric['status']}"):
                st.json(metric)
elif page == "Trajectory":
    trajectory = directory / f"{selected}.jsonl"
    if not trajectory.exists():
        st.info("This execution has no saved agent trajectory.")
    else:
        events = [json.loads(line) for line in trajectory.read_text(encoding="utf-8").splitlines()]
        spans = pd.DataFrame([event for event in events if event["kind"] == "agent_completed"])
        if not spans.empty:
            spans["end"] = pd.to_datetime(spans["timestamp"], format="ISO8601")
            spans["start"] = spans["end"] - pd.to_timedelta(spans["duration"], unit="s")
            st.plotly_chart(px.timeline(spans, x_start="start", x_end="end", y="agent_id"))
        graph = nx.DiGraph((row["source_agent"], row["target_agent"]) for row in events
                           if row["kind"] == "handoff_sent")
        if graph:
            positions = nx.spring_layout(graph, seed=42)
            figure = go.Figure()
            for source, target in graph.edges:
                x, y = positions[target]
                start_x, start_y = positions[source]
                figure.add_annotation(x=x, y=y, ax=start_x, ay=start_y, xref="x", yref="y",
                                      axref="x", ayref="y", showarrow=True, arrowhead=2,
                                      standoff=8, startstandoff=8)
            figure.add_trace(go.Scatter(x=[positions[node][0] for node in graph],
                                        y=[positions[node][1] for node in graph], text=list(graph),
                                        mode="markers+text", textposition="top center"))
            st.plotly_chart(figure)
        st.dataframe(pd.DataFrame(events))
elif page == "Failure and recovery":
    trajectory = directory / f"{selected}.jsonl"
    if trajectory.exists():
        events = [json.loads(line) for line in trajectory.read_text(encoding="utf-8").splitlines()]
        st.dataframe(pd.DataFrame([row for row in events if "fail" in row["kind"] or "retry" in row["kind"]
                                   or row["kind"].startswith(("checkpoint", "database"))]))
    config = directory / f"{run.get('experiment_id')}.config.json"
    if config.exists():
        st.json(json.loads(config.read_text(encoding="utf-8")).get("failure_injection", {}))
    _, metrics = saved_metrics(selected)
    st.json(metrics.get("error_recovery", {}))
elif page == "Experiment details":
    experiment = st.selectbox("Experiment", sorted({item["experiment_id"] for item in runs
                                                     if item.get("experiment_id")}) + ["All executions"])
    st.dataframe(comparison_table().loc[lambda frame: frame.experiment_id.eq(experiment)]
                 if experiment != "All executions" else comparison_table())
    st.json(run)
    if assessment:
        st.json(assessment)
    host, project = os.getenv("LANGFUSE_HOST"), os.getenv("LANGFUSE_PROJECT_ID")
    if host and project and run.get("trace_id"):
        st.link_button("Open Langfuse trace", f"{host.rstrip('/')}/project/{project}/traces/{run['trace_id']}")
    export = directory / f"{selected}.export.json"
    if export.exists():
        st.json(json.loads(export.read_text(encoding="utf-8")))
elif page == "Handoff and context":
    spec = directory / f"{selected}.spec.json"
    if spec.exists():
        st.json(json.loads(spec.read_text(encoding="utf-8")).get("contracts", {}))
    for row in trajectory_events():
        if row["kind"] in {"handoff_sent", "handoff_received", "dependency_consumed", "context_read", "artifact_access"}:
            who = row.get("agent_id") or f"{row.get('source_agent')} → {row.get('target_agent')}"
            with st.expander(f"{row['kind']} · {who}"):
                st.json(row)
elif page == "Redundancy and iteration":
    _, metrics = saved_metrics(selected)
    for name in ("cross_agent_redundancy", "iteration_efficiency"):
        st.json(metrics.get(name, {}))
    st.dataframe(pd.DataFrame([row for row in trajectory_events()
                               if row["kind"] in {"operation_completed", "routing_decision"}]))
elif page == "Semantic evaluation":
    _, metrics = saved_metrics(selected)
    status = metrics.get("output_consistency", {})
    if status.get("actual", {}).get("semantic"):
        st.json(status["actual"]["semantic"])
    else:
        st.info(status.get("reason") or "This execution has no saved semantic verdict.")
else:
    field = {"Agent scalability": "agents", "Context comparison": "context",
             "Orchestration comparison": "orchestration",
             "Traditional versus agentic ETL": "mode"}[page]
    compared = comparison_table().dropna(subset=[field])
    if compared.empty:
        st.info("Run an experiment to populate this comparison.")
    else:
        st.plotly_chart(px.scatter(compared, x=field, y="duration_seconds", color="status",
                                   hover_data=["execution_id", "experiment_id", "reconciled"]))
        st.dataframe(compared)

