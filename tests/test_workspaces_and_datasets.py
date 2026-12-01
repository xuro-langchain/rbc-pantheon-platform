"""Other workspaces, the platform's dataset version, and datasets that the platform keeps as files. No network."""
import json
import pathlib
import sys

import pytest
import yaml

import certify
from fingerprint import PLATFORM
from register import Registrar

sys.path.insert(0, str(PLATFORM / "scripts"))


def subject(tmp_path, monkeypatch, registered_tag, agent_tag):
    platform = tmp_path / "platform"
    (platform / "policy").mkdir(parents=True, exist_ok=True)
    (platform / "policy/policy.yaml").write_text("version: 1\n")
    entry = {"name": "a", **({"dataset_tag": registered_tag} if registered_tag else {})}
    (platform / "registry.lock.json").write_text(json.dumps({"a": entry}))
    agent = {"agent": "a", **({"dataset_tag": agent_tag} if agent_tag else {})}
    (tmp_path / "agent.yaml").write_text(yaml.safe_dump(agent))
    monkeypatch.setattr(certify, "PLATFORM", platform)
    return certify.load_subject(tmp_path, "agent.yaml")


def test_the_registration_sets_the_dataset_version(tmp_path, monkeypatch):
    assert subject(tmp_path, monkeypatch, "v2", None).agent["dataset_tag"] == "v2"
    assert subject(tmp_path, monkeypatch, "v2", "v2").agent["dataset_tag"] == "v2"


def test_a_different_version_in_the_agent_repository_stops_the_gate(tmp_path, monkeypatch):
    with pytest.raises(SystemExit, match="open a pull request"):
        subject(tmp_path, monkeypatch, "v2", "v1")


def test_with_no_version_in_the_registration_the_agent_repository_decides(tmp_path, monkeypatch):
    assert subject(tmp_path, monkeypatch, None, "v1").agent["dataset_tag"] == "v1"


class FakeClient:
    def __init__(self):
        self.examples, self.tags = {}, []

    def list_examples(self, dataset_id):
        return [type("Example", (), {"id": id_})() for id_ in self.examples]

    def create_examples(self, dataset_id, examples):
        self.examples.update({example["id"]: example for example in examples})

    def delete_examples(self, example_ids):
        for id_ in example_ids:
            del self.examples[id_]

    def list_dataset_versions(self, dataset_id):
        return [type("Version", (), {"as_of": "newest"})()]

    def update_dataset_tag(self, dataset_id, as_of, tag):
        assert as_of == "newest"
        self.tags.append(tag)


def test_a_dataset_file_is_synced_line_by_line(tmp_path):
    client, file = FakeClient(), tmp_path / "shared.jsonl"
    file.write_text('{"inputs": {"q": "one"}}\n{"inputs": {"q": "two"}}\n')
    Registrar(client).sync_dataset("d", file, "v1")
    first = set(client.examples)
    assert len(first) == 2 and client.tags == ["v1"]

    file.write_text('{"inputs": {"q": "one"}}\n{"inputs": {"q": "three"}}\n')
    Registrar(client).sync_dataset("d", file, "v2")
    assert len(client.examples) == 2 and len(first & set(client.examples)) == 1   # The unchanged line keeps its example.
    assert sorted(e["inputs"]["q"] for e in client.examples.values()) == ["one", "three"]


def test_a_rule_goes_to_its_agents_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("LANGSMITH_API_KEY", "x")
    monkeypatch.setenv("LANGSMITH_WORKSPACE_ID", "home")
    monkeypatch.setenv("WORKSPACES", json.dumps({"wealth": "w-id"}))
    import ensure_trajectory_evaluators as script
    (tmp_path / "standard").mkdir()
    (tmp_path / "library").mkdir()
    (tmp_path / "standard/tool_calls.py").write_text("def evaluate(ctx): return {}")
    agents = {"a": {"staging_project_id": "s1", "production_project_id": "p1"},
              "b": {"staging_project_id": "s2", "production_project_id": "p2", "workspace": "wealth"}}
    rules = script.wanted(agents, tmp_path)
    assert rules["pantheon trajectory: tool_calls (a, staging)"]["workspace"] is None
    assert rules["pantheon trajectory: tool_calls (b, production)"]["workspace"] == "w-id"
