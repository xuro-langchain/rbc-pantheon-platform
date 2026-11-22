"""Register the agents. This script makes LangSmith resources from agents/*.yaml.

    uv run --env-file .env python register.py && (cd terraform && terraform apply)

For each agent, the script makes a staging project, a production project and a
certification dataset. Each resource gets its tags when it is made, so the
access policy applies to the first trace.

The script then records each agent in two places:
- the `pantheon-registry` dataset, which the registry app reads;
- registry.lock.json, which Terraform and the gate read.

You can run the script again safely. It does not make a resource twice.
"""
from __future__ import annotations

import json
import os
import pathlib

import requests
import yaml

HERE = pathlib.Path(__file__).resolve().parent
API = os.environ.get("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com").rstrip("/") + "/api/v1"
HEADERS = {"x-api-key": os.environ["LANGSMITH_API_KEY"], "x-tenant-id": os.environ["LANGSMITH_WORKSPACE_ID"]}
REGISTRY = "pantheon-registry"


def call(method: str, path: str, **kw):
    r = requests.request(method, f"{API}{path}", headers=HEADERS, timeout=30, **kw)
    r.raise_for_status()
    return r.json() if r.content else None


def tag(key: str, value: str) -> str:
    """Return the ID of a tag value. Make the tag key and the tag value if they do not exist."""
    keys = {k["key"]: k["id"] for k in call("GET", "/workspaces/current/tag-keys")}
    key_id = keys.get(key) or call("POST", "/workspaces/current/tag-keys", json={"key": key})["id"]
    values = {v["value"]: v["id"] for v in call("GET", f"/workspaces/current/tag-keys/{key_id}/tag-values")}
    return values.get(value) or call("POST", f"/workspaces/current/tag-keys/{key_id}/tag-values",
                                     json={"value": value})["id"]


def project(name: str, tags: list[str]) -> str:
    found = call("GET", "/sessions", params={"name": name})
    return found[0]["id"] if found else call("POST", "/sessions", json={"name": name, "tag_value_ids": tags})["id"]


def dataset(name: str, tags: list[str]) -> str:
    found = call("GET", "/datasets", params={"name": name})
    return found[0]["id"] if found else call("POST", "/datasets", json={
        "name": name, "data_type": "kv", "tag_value_ids": tags})["id"]


def register(agent: dict) -> dict:
    name = agent["name"]
    app = tag("Application", name)
    staging = [app, tag("Environment", "precert"), tag("Data_Classification", "Synthetic")]
    production = [app, tag("Environment", "production"), tag("Data_Classification", "Sensitive")]
    return {
        **agent,
        "hard_fail": agent.get("hard_fail", []),
        "soft_fail": agent.get("soft_fail", []),
        "precert_project_id": project(f"{name}-precert", staging),
        "production_project_id": project(f"{name}-prod", production),
        "dataset_id": dataset(f"{name}-certification", staging),
    }


def publish(agents: dict[str, dict]) -> None:
    """Copy the registry into a LangSmith dataset. Each agent is one example."""
    registry = dataset(REGISTRY, [tag("Data_Classification", "Synthetic")])
    existing = {e["inputs"]["name"]: e["id"] for e in call("GET", "/examples", params={"dataset": registry})}
    for name, agent in agents.items():
        body = {"inputs": {"name": name}, "outputs": agent, "dataset_id": registry}
        if name in existing:
            call("PATCH", f"/examples/{existing[name]}", json=body)
        else:
            call("POST", "/examples", json=body)


def main() -> None:
    agents = {}
    for path in sorted((HERE / "agents").glob("*.yaml")):
        agent = register(yaml.safe_load(path.read_text()))
        agents[agent["name"]] = agent
        print(f"{agent['name']}: tier {agent['tier']}, registered")
    publish(agents)
    (HERE / "registry.lock.json").write_text(json.dumps(agents, indent=2) + "\n")


if __name__ == "__main__":
    main()
