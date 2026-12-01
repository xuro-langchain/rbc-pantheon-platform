#!/usr/bin/env python3
"""Make the trajectory evaluators in trajectory/ exist on each registered agent. Terraform calls this after an apply.

    python3 scripts/ensure_trajectory_evaluators.py            Create or update the rules.
    python3 scripts/ensure_trajectory_evaluators.py --remove   Delete the rules that this script made.

The LangSmith Terraform provider creates code evaluators that score one run. A trajectory evaluator scores a whole
thread, and the provider has no setting for that, so this script creates each one with the REST API:

    trajectory/standard/<key>.py   every registered agent gets it
    trajectory/library/<key>.py    an agent gets it if its registration lists <key> under hard_fail or soft_fail

Each file has a function `evaluate(ctx)` that returns {<key>: score}. The script owns the rules whose names start
with "pantheon trajectory: ". It updates those in place, and deletes one when its file or its agent is gone.

It reads REGISTRY_FILE and TRAJECTORY_DIR, and the LangSmith settings LANGSMITH_API_KEY,
LANGSMITH_WORKSPACE_ID and LANGSMITH_ENDPOINT.
"""
import json
import os
import pathlib
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com").rstrip("/")
HEADERS = {"x-api-key": os.environ["LANGSMITH_API_KEY"], "X-Tenant-Id": os.environ["LANGSMITH_WORKSPACE_ID"],
           "Content-Type": "application/json"}
PREFIX = "pantheon trajectory: "
TARGETS = {"staging": "staging_project_id", "production": "production_project_id"}

# The ID of each workspace other than the home one. An agent names its workspace in its registration.
WORKSPACES = json.loads(os.environ.get("WORKSPACES") or "{}")

def call(method: str, path: str, body: dict | None = None, workspace: str | None = None):
    """Call the API in a workspace. With no workspace, it is the home one, in LANGSMITH_WORKSPACE_ID."""
    headers = {**HEADERS, "X-Tenant-Id": workspace} if workspace else HEADERS
    request = urllib.request.Request(API + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        sys.exit(f"{method} {path}: {error.code} {error.read().decode()[:300]}")


def wanted(agents: dict, folder: pathlib.Path) -> dict:
    """Rule name -> its project and its code, for each agent, evaluator and target."""
    standard = {file.stem: file.read_text() for file in sorted((folder / "standard").glob("*.py"))}
    library = {file.stem: file.read_text() for file in sorted((folder / "library").glob("*.py"))}
    rules = {}
    for agent, entry in agents.items():
        listed = entry.get("hard_fail", []) + entry.get("soft_fail", [])
        for key, code in {**standard, **{key: code for key, code in library.items() if key in listed}}.items():
            for target, field in TARGETS.items():
                rules[f"{PREFIX}{key} ({agent}, {target})"] = {"project": entry[field], "code": code,
                                                               "workspace": WORKSPACES.get(entry.get("workspace"))}
    return rules


def main() -> None:
    registry = pathlib.Path(os.environ.get("REGISTRY_FILE", "registry.lock.json"))
    if not registry.exists():   # Nothing is registered, so no rule of ours is left to find.
        return
    agents = json.loads(registry.read_text())
    rules = {} if "--remove" in sys.argv else wanted(agents, pathlib.Path(os.environ.get("TRAJECTORY_DIR", "trajectory")))
    projects = {entry[field]: WORKSPACES.get(entry.get("workspace")) for entry in agents.values() for field in TARGETS.values()}
    existing = {}   # Rule name -> its ID and its workspace.
    for project, workspace in sorted(projects.items()):
        for rule in call("GET", "/api/v1/runs/rules?" + urllib.parse.urlencode({"session_id": project}), workspace=workspace):
            if rule["display_name"].startswith(PREFIX):
                existing[rule["display_name"]] = (rule["id"], workspace)

    for name, rule in rules.items():
        body = {"display_name": name, "session_id": rule["project"], "sampling_rate": 1, "is_enabled": True,
                "group_by": "trajectory_id",
                "code_evaluators": [{"code": rule["code"], "language": "python", "code_evaluator_input": "trajectory",
                                     "advanced_features_enabled": True}]}
        if name in existing:
            call("PATCH", f"/api/v1/runs/rules/{existing[name][0]}", body, rule["workspace"])
            print(f"updated  {name}")
        else:
            call("POST", "/api/v1/runs/rules", body, rule["workspace"])
            print(f"created  {name}")
    for name, (rule_id, workspace) in existing.items():
        if name not in rules:
            call("DELETE", f"/api/v1/runs/rules/{rule_id}", workspace=workspace)
            print(f"deleted  {name}")


if __name__ == "__main__":
    main()
