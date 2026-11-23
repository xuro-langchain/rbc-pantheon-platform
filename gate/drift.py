"""The drift check. It compares each agent's production scores with its certified baseline.

    python gate/drift.py              Open an issue for each agent that drifted.
    python gate/drift.py --dry-run    Print the comparison only.

The bound evaluators score production traffic. If a production score is below
the certified score by more than the policy's tolerance, the script opens a
recertification issue. It does not block traffic.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import subprocess

import yaml
from langsmith import Client

from experiments import certified_baseline
from patience import patiently

PLATFORM = pathlib.Path(__file__).resolve().parents[1]


def production_scores(client: Client, project_id: str, days: int) -> dict[str, float]:
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    scores: dict[str, list[float]] = {}
    for run in patiently(lambda: list(client.list_runs(project_id=project_id, is_root=True, start_time=since))):
        for key, stats in (run.feedback_stats or {}).items():
            if stats.get("avg") is not None:
                scores.setdefault(key, []).append(float(stats["avg"]))
    return {k: round(sum(v) / len(v), 3) for k, v in scores.items()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    drift = yaml.safe_load((PLATFORM / "policy/policy.yaml").read_text())["drift"]
    client = Client()
    for name, reg in json.loads((PLATFORM / "registry.lock.json").read_text()).items():
        base = (certified_baseline(client, reg["dataset_id"]) or {}).get("scores")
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
