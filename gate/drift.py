"""Drift: production scores against each agent's certified baseline.

The standard evaluators score live traffic through the run rules Terraform
binds. When a score falls further below the certified baseline than the policy
tolerates, this opens a recertification issue. It never blocks traffic.

    python gate/drift.py [--dry-run]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import subprocess

import yaml
from langsmith import Client

PLATFORM = pathlib.Path(__file__).resolve().parents[1]


def production_scores(client: Client, project_id: str, days: int) -> dict[str, float]:
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    runs = [r.id for r in client.list_runs(project_id=project_id, is_root=True, start_time=since)]
    scores: dict[str, list[float]] = {}
    for i in range(0, len(runs), 100):
        for fb in client.list_feedback(run_ids=runs[i:i + 100]):
            if fb.score is not None:
                scores.setdefault(fb.key, []).append(float(fb.score))
    return {k: round(sum(v) / len(v), 3) for k, v in scores.items()}


def certified(client: Client, dataset_id: str) -> dict[str, float] | None:
    for exp in client.list_projects(reference_dataset_id=dataset_id, sort_by_desc=True):
        if (exp.metadata or {}).get("certified") == "true":
            return json.loads(exp.metadata["scores"])
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    drift = yaml.safe_load((PLATFORM / "policy/policy.yaml").read_text())["drift"]
    client = Client()
    for name, reg in json.loads((PLATFORM / "registry.lock.json").read_text()).items():
        base = certified(client, reg["dataset_id"])
        live = production_scores(client, reg["production_project_id"], drift["window_days"])
        if not base:
            print(f"{name}: never certified; {live}")
            continue
        drifted = {k: (base[k], v) for k, v in live.items()
                   if base.get(k) is not None and base[k] - v > drift["tolerance"]}
        print(f"{name}: live {live} vs certified {base} -> drifted {drifted or 'none'}")
        if drifted and not args.dry_run:
            title = f"Recertify {name}: production drift"
            body = "\n".join(f"- `{k}`: certified {b}, last {drift['window_days']} days {v}"
                             for k, (b, v) in drifted.items())
            open_ = subprocess.run(["gh", "issue", "list", "--search", title, "--state", "open",
                                    "--json", "number"], capture_output=True, text=True).stdout
            if json.loads(open_ or "[]") == []:
                subprocess.run(["gh", "issue", "create", "--title", title, "--body", body], check=True)


if __name__ == "__main__":
    main()
