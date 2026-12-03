#!/usr/bin/env python3
"""Make the decision model evaluators in decision-models/ exist on each registered agent. Terraform calls this after an apply.

    python3 scripts/ensure_decision_model_evaluators.py            Create or replace the rules.
    python3 scripts/ensure_decision_model_evaluators.py --remove   Delete the rules that this script made.

The LangSmith Terraform provider has no resource for a decision model evaluator, so this script creates each one with
the REST API (POST /api/v1/runs/rules/decision-models):

    decision-models/standard/<name>.json   every registered agent gets it
    decision-models/library/<name>.json    an agent gets it if its registration lists one of the file's questions
                                           under hard_fail or soft_fail

A file has a prompt, a variable mapping and questions. Each question's key is a feedback key. The script owns the
rules whose names start with "pantheon decision model: ". It replaces a rule when its file changed, and deletes one
when its file or its agent is gone. The rule's name ends with a hash of its settings, which is how a change is seen.

It reads REGISTRY_FILE and DECISION_MODELS_DIR, the model settings DECISION_MODEL_PROVIDER,
DECISION_MODEL_NAME and DECISION_MODEL_BASE_URL, and the LangSmith settings LANGSMITH_API_KEY,
LANGSMITH_WORKSPACE_ID and LANGSMITH_ENDPOINT. The model's key is a workspace secret: OPENAI_API_KEY for
openai_decisions, TYPESAFE_API_KEY for typesafe.
"""
import hashlib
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
PREFIX = "pantheon decision model: "
TARGETS = {"staging": "staging_project_id", "production": "production_project_id", "dataset": "dataset_id"}
MODEL = {name: os.environ[variable] for name, variable in
         {"provider": "DECISION_MODEL_PROVIDER", "model": "DECISION_MODEL_NAME", "base_url": "DECISION_MODEL_BASE_URL"}.items()
         if os.environ.get(variable)}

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


def load(folder: pathlib.Path) -> dict:
    files = {}
    for file in sorted(folder.glob("*.json")):
        files[file.stem] = json.loads(file.read_text())
        for field in ("prompt", "variable_mapping", "questions"):
            if not files[file.stem].get(field):
                sys.exit(f"{file}: needs {field}")
    return files


def wanted(agents: dict, folder: pathlib.Path) -> dict:
    """Rule name -> the request that creates it and its workspace, for each agent, evaluator and target."""
    standard, library = load(folder / "standard"), load(folder / "library")
    rules = {}
    for agent, entry in agents.items():
        listed = set(entry.get("hard_fail", []) + entry.get("soft_fail", []))
        chosen = {name: spec for name, spec in library.items() if listed & set(spec["questions"])}
        for name, spec in {**standard, **chosen}.items():
            for target in spec.get("targets", ["staging", "production"]):
                on_dataset = target == "dataset"
                body = {"dataset_id" if on_dataset else "session_id": entry[TARGETS[target]],
                        "prompt": spec["prompt"], "variable_mapping": spec["variable_mapping"],
                        "questions": spec["questions"], "sampling_rate": spec.get("sampling_rate", 1), **MODEL,
                        # Each trace is scored once. With no filter, every run inside the trace is scored too.
                        "filter": "eq(is_root, true)"}
                version = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:8]
                display_name = f"{PREFIX}{name} ({agent}, {target}) {version}"
                rules[display_name] = ({**body, "display_name": display_name}, WORKSPACES.get(entry.get("workspace")))
    return rules


def main() -> None:
    registry = pathlib.Path(os.environ.get("REGISTRY_FILE", "registry.lock.json"))
    if not registry.exists():   # Nothing is registered, so no rule of ours is left to find.
        return
    agents = json.loads(registry.read_text())
    folder = pathlib.Path(os.environ.get("DECISION_MODELS_DIR", "decision-models"))
    rules = {} if "--remove" in sys.argv else wanted(agents, folder)
    existing = {}
    for target, field in TARGETS.items():
        parameter = "dataset_id" if target == "dataset" else "session_id"
        scopes = {entry[field]: WORKSPACES.get(entry.get("workspace")) for entry in agents.values() if entry.get(field)}
        for scope, workspace in sorted(scopes.items()):
            for rule in call("GET", "/api/v1/runs/rules?" + urllib.parse.urlencode({parameter: scope}), workspace=workspace):
                if rule["display_name"].startswith(PREFIX):
                    existing[rule["display_name"]] = (rule["id"], workspace)

    for name, (rule_id, workspace) in existing.items():
        if name not in rules:
            call("DELETE", f"/api/v1/runs/rules/{rule_id}", workspace=workspace)
            print(f"deleted  {name}")
    for name, (body, workspace) in rules.items():
        if name in existing:
            print(f"current  {name}")
        else:
            call("POST", "/api/v1/runs/rules/decision-models", body, workspace)
            print(f"created  {name}")


if __name__ == "__main__":
    main()
