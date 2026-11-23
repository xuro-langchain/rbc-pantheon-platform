"""Try a code evaluator on real runs. The script writes nothing to LangSmith.

    uv run --env-file .env python try_evaluator.py evaluators/proposed/me/my_check.py --project credit-memo-staging

The script reads the latest root runs in the project and calls perform_eval on each.
It prints the mean of each score and the runs that failed.
"""
from __future__ import annotations

import argparse
import importlib.util
import pathlib
import sys

from langsmith import Client

# The gate's modules are not a package, so their folder goes on the path before the import.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "gate"))
from experiments import query_runs  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("evaluator")
    ap.add_argument("--project", required=True)
    ap.add_argument("--limit", type=int, default=100)
    args = ap.parse_args()

    spec = importlib.util.spec_from_file_location("evaluator", args.evaluator)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    client = Client()
    project = client.read_project(project_name=args.project)
    scores: dict[str, list[tuple[str, float]]] = {}
    for run in query_runs(client, project.id, ["ID", "INPUTS", "OUTPUTS"], limit=args.limit, is_root=True):
        if not run.outputs:
            continue
        for key, score in module.perform_eval({"inputs": run.inputs, "outputs": run.outputs}).items():
            scores.setdefault(key, []).append((str(run.id), float(score)))

    for key, results in scores.items():
        failed = [run_id for run_id, score in results if score < 1]
        mean = sum(score for _, score in results) / len(results)
        print(f"{key}: mean {mean:.3f} for {len(results)} runs, {len(failed)} failed")
        for run_id in failed[:10]:
            print(f"  failed: {run_id}")


if __name__ == "__main__":
    main()
