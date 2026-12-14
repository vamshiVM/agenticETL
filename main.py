import argparse
import json
import os
from pathlib import Path


def main():
    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser(description="AgenticETL execution and evaluation")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate-data")
    generate.add_argument("--records", type=int, choices=(1000, 10000, 100000), default=1000)
    generate.add_argument("--seed", type=int, default=42)
    generate.add_argument("--defect-rate", type=float, default=.01)
    commands.add_parser("baseline")
    run = commands.add_parser("run")
    run.add_argument("--agents", type=int, choices=(5, 10, 20), default=5)
    run.add_argument("--orchestration", choices=("sequential", "parallel", "conditional", "hierarchical"),
                     default="sequential")
    run.add_argument("--context", choices=("shared", "isolated"), default="shared")
    evaluate = commands.add_parser("evaluate")
    evaluate.add_argument("--execution-id", required=True)
    evaluate.add_argument("--config", type=Path)
    experiment = commands.add_parser("experiment")
    experiment.add_argument("--config", type=Path, required=True)
    experiment.add_argument("--mocked", action="store_true")
    suite = commands.add_parser("verify-suite")
    suite.add_argument("--live", action="store_true")
    suite.add_argument("--scenario", action="append", default=[])
    suite.add_argument("--records", type=int, choices=(20, 100, 1000, 10000, 100000))
    compare = commands.add_parser("compare")
    compare.add_argument("--experiment-id", required=True)
    commands.add_parser("smoke-test")
    commands.add_parser("verify-semantic")
    remote = commands.add_parser("verify-langfuse")
    remote.add_argument("--execution-id", required=True)
    commands.add_parser("setup-langfuse-dashboard", help="Create or reuse the AgenticETL evaluation dashboard")
    business = commands.add_parser("verify-business")
    business.add_argument("--execution-id", required=True)
    business.add_argument("--database-url")
    business.add_argument("--expected", type=Path)
    args = parser.parse_args()
    database = os.getenv("DATABASE_URL") or f"sqlite:///{(args.root / 'data' / 'target.db').as_posix()}"
    if args.command == "generate-data":
        from etl.generator import generate
        result = generate(args.root / "data", args.records, args.seed, args.defect_rate)
    elif args.command == "baseline":
        from etl.baseline import execute
        result = execute(args.root, database)
    elif args.command == "run":
        from workflow.runner import run_workflow
        result = run_workflow(args.root, database, args.agents, args.orchestration, args.context)
    elif args.command == "evaluate":
        from evaluation.engine import evaluate_saved
        import yaml
        config = yaml.safe_load(args.config.read_text(encoding="utf-8")) if args.config else None
        result = evaluate_saved(args.root, args.execution_id, config)
    elif args.command == "verify-suite":
        from experiments.runner import verify_suite
        catalog = Path(__file__).resolve().parent / "experiments" / "scenarios"
        scenarios = sorted(catalog.glob("*.yaml"))
        if args.scenario:
            by_name = {path.stem: path for path in scenarios}
            if not set(args.scenario) <= set(by_name):
                parser.error("Unknown scenario name")
            scenarios = [by_name[name] for name in dict.fromkeys(args.scenario)]
        result = verify_suite(args.root, scenarios, mocked=not args.live, employee_count=args.records)
    elif args.command == "verify-semantic":
        from experiments.semantic_demo import verify_semantic
        result = verify_semantic(args.root)
    elif args.command == "verify-langfuse":
        from workflow.remote_verification import verify_delivery
        result = verify_delivery(args.root, args.execution_id)
    elif args.command == "setup-langfuse-dashboard":
        from workflow.langfuse_dashboard import setup_dashboard
        result = setup_dashboard()
        if result["status"] == "failed":
            print(json.dumps(result, indent=2))
            raise SystemExit(1)
    elif args.command == "verify-business":
        import re
        from etl.target import engine_for
        from etl.verification import verify_target
        if not re.fullmatch(r"RUN-[a-fA-F0-9]{32}", args.execution_id):
            parser.error("Invalid execution identifier")
        run = json.loads((args.root / "results" / f"{args.execution_id}.json").read_text(encoding="utf-8"))
        expected = json.loads(args.expected.read_text(encoding="utf-8")) if args.expected else None
        engine = engine_for(args.database_url or database)
        try:
            result = verify_target(engine, args.execution_id, run["source_counts"], run,
                                   args.root / "data" / "reference", expected)
        finally:
            engine.dispose()
    elif args.command in {"experiment", "compare", "smoke-test"}:
        from experiments.runner import compare_runs, run_experiment, smoke
        if args.command == "experiment":
            result = run_experiment(args.root, args.config, mocked=args.mocked)
        elif args.command == "compare":
            result = compare_runs(args.root, args.experiment_id)
        else:
            result = smoke()
    print(json.dumps(result, indent=2, default=str))
    if args.command == "run" and not result["evaluation_success"]:
        raise SystemExit(1)
    if args.command == "experiment" and any(not row["experiment_assertions"]["verified"] for row in result):
        raise SystemExit(1)
    if args.command == "verify-suite" and any(row["status"] != "verified" for row in result["outcomes"]):
        raise SystemExit(1)
    if args.command == "verify-semantic" and any(row["status"] != "verified" for row in result["cases"]):
        raise SystemExit(1)
    if args.command in {"verify-langfuse", "verify-business"} and not result["verified"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

