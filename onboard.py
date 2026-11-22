"""Onboard registered agents: create the resources that must be born tagged.

ABAC applies from the moment a project exists only if it is created with its
tags, and Terraform has no project or dataset resource. So this creates the tag
values, projects and datasets, and writes their IDs to registry.lock.json for
Terraform to govern. Idempotent.

    python onboard.py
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

TAGS = {
    "Application": None,                                   # one value per agent
    "Environment": ["precert", "production"],
    "Data_Classification": ["Synthetic", "Sensitive"],
}


def call(method: str, path: str, **kw):
    r = requests.request(method, f"{API}{path}", headers=HEADERS, timeout=30, **kw)
    r.raise_for_status()
    return r.json() if r.content else None


def tag_value(key: str, value: str) -> str:
    keys = {k["key"]: k["id"] for k in call("GET", "/workspaces/current/tag-keys")}
    kid = keys.get(key) or call("POST", "/workspaces/current/tag-keys", json={"key": key})["id"]
    values = {v["value"]: v["id"] for v in call("GET", f"/workspaces/current/tag-keys/{kid}/tag-values")}
    return values.get(value) or call("POST", f"/workspaces/current/tag-keys/{kid}/tag-values",
                                     json={"value": value})["id"]


def project(name: str, tags: list[str]) -> str:
    found = call("GET", "/sessions", params={"name": name})
    if found:
        return found[0]["id"]
    return call("POST", "/sessions", json={"name": name, "tag_value_ids": tags})["id"]


def dataset(name: str, tags: list[str]) -> str:
    found = call("GET", "/datasets", params={"name": name})
    if found:
        return found[0]["id"]
    return call("POST", "/datasets", json={"name": name, "data_type": "kv", "tag_value_ids": tags})["id"]


def main() -> None:
    lock = {}
    for path in sorted((HERE / "agents").glob("*.yaml")):
        a = yaml.safe_load(path.read_text())
        app = tag_value("Application", a["name"])
        precert = [app, tag_value("Environment", "precert"), tag_value("Data_Classification", "Synthetic")]
        prod = [app, tag_value("Environment", "production"), tag_value("Data_Classification", "Sensitive")]
        lock[a["name"]] = {
            "tier": a["tier"],
            "precert_project_id": project(a["projects"]["precert"], precert),
            "production_project_id": project(a["projects"]["production"], prod),
            "dataset_id": dataset(a["dataset"], precert),
        }
        print(a["name"], lock[a["name"]])
    (HERE / "registry.lock.json").write_text(json.dumps(lock, indent=2) + "\n")


if __name__ == "__main__":
    main()
