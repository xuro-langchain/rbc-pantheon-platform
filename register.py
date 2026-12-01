"""Register the agents. This script makes LangSmith resources from agents/*.yaml.

    uv run --env-file .env python register.py && (cd terraform && terraform apply)

For each file, the script does these steps:

1. It makes a LangSmith agent with the same identifier, if the agent does not exist.
   A LangSmith agent has four environments: Production, Staging, Development and Local.
2. It tags each environment before the environment has a trace:
   `Data_Classification` is `Sensitive` for Production and `Synthetic` for the others.
   `Risk_Tier` is the agent's tier. The access policy and the registry app read these tags.
3. It makes the certification dataset and attaches it to the agent. An agent that is
   certified on a Harbor suite names that suite's dataset under `dataset`.
4. It makes a review queue, if the agent lists checks under `review` or `review_each_run`, and attaches it to the agent.
   Terraform adds the automations that send failed production runs to the queue.
   It also attaches each Custom App that the agent lists under `apps`.
5. It writes registry.lock.json, which Terraform and the gate read.

An agent lives in the workspace in LANGSMITH_WORKSPACE_ID, unless its registration names another one from
workspaces.yaml under `workspace`. The script makes that agent's resources in that workspace.

If the dataset that a registration names has a file in datasets/, such as datasets/shared-probes.jsonl, the script
makes the dataset's examples the same as the file's lines and puts the registration's `dataset_tag` on that version.
Agents in any workspace can name the same file, and each workspace gets its own copy.
6. It makes the alert log, a dataset that all agents share, and writes its ID to alert_log.lock.json for Terraform.

You can run the script again safely. It does not make a resource twice.
"""
from __future__ import annotations

import json
import pathlib
import uuid

import yaml
from langsmith import Client, NotFoundError

HERE = pathlib.Path(__file__).resolve().parent
LIST_KEYS = ("hard_fail", "soft_fail", "review", "review_each_run", "harbor", "apps")
ALERT_LOG = "pantheon-alerts"   # A dataset. Each alert that LangSmith fires adds one row (terraform/alerts.tf).


def normalised(agent: dict) -> dict:
    """A registration with each list key present, so that a reader of the lock needs no defaults."""
    return {**agent, **{key: agent.get(key, []) for key in LIST_KEYS}}


class Registrar:
    """Makes the LangSmith resources for a registration."""

    def __init__(self, client: Client):
        self.client = client

    def call(self, method: str, path: str, **kw):
        response = self.client.request_with_retries(method, path, **kw)
        return response.json() if response.content else None

    def tag_value(self, key: str, value: str) -> str:
        """Return the ID of a tag value. Make the tag key and the tag value if they do not exist."""
        keys = {k["key"]: k["id"] for k in self.call("GET", "/workspaces/current/tag-keys")}
        key_id = keys.get(key) or self.call("POST", "/workspaces/current/tag-keys", json={"key": key})["id"]
        values = {v["value"]: v["id"] for v in self.call("GET", f"/workspaces/current/tag-keys/{key_id}/tag-values")}
        return values.get(value) or self.call("POST", f"/workspaces/current/tag-keys/{key_id}/tag-values",
                                              json={"value": value})["id"]

    def tag(self, resource_type: str, resource_id: str, *value_ids: str) -> None:
        for value_id in value_ids:
            self.call("POST", "/workspaces/current/taggings", json={
                "tag_value_id": value_id, "resource_type": resource_type, "resource_id": resource_id})

    def langsmith_agent(self, agent: dict):
        """The LangSmith agent for a registration. Make it if it does not exist, and keep its name the same as the title."""
        agents = self.client.agents
        try:
            record = agents.retrieve(agent["name"])
        except NotFoundError:
            return agents.create(id=agent["name"], name=agent["title"], source_type="EXTERNAL",
                                 agent_type=agent.get("type", "custom").upper())
        return record if record.name == agent["title"] else agents.update(agent["name"], name=agent["title"])

    def dataset(self, name: str) -> str:
        found = self.call("GET", "/datasets", params={"name": name})
        return found[0]["id"] if found else self.call("POST", "/datasets", json={"name": name, "data_type": "kv"})["id"]

    def sync_dataset(self, dataset_id: str, file: pathlib.Path, tag: str) -> None:
        """Make the dataset's examples the same as the file's lines, and put the tag on that version.

        An example's ID comes from its dataset and its line, so a line that did not change keeps its example.
        """
        wanted = {}
        for line in file.read_text().splitlines():
            if line.strip():
                example = json.loads(line)
                canonical = json.dumps(example, sort_keys=True)
                wanted[uuid.uuid5(uuid.NAMESPACE_URL, f"{dataset_id}:{canonical}")] = example
        present = {example.id for example in self.client.list_examples(dataset_id=dataset_id)}
        missing = [{"id": id_, **example} for id_, example in wanted.items() if id_ not in present]
        if missing:
            self.client.create_examples(dataset_id=dataset_id, examples=missing)
        extra = sorted(present - wanted.keys())
        if extra:
            self.client.delete_examples(example_ids=extra)
        # A tag goes on a version that LangSmith has, so it takes the time of the newest one. This machine's clock can
        # be behind that time, and a tag at an earlier time would name no version.
        newest = next(iter(self.client.list_dataset_versions(dataset_id=dataset_id)), None)
        if newest is not None:
            self.client.update_dataset_tag(dataset_id=dataset_id, as_of=newest.as_of, tag=tag)

    def review_queue(self, agent: dict) -> str | None:
        """The queue where people review this agent's production runs. A reviewer gives a verdict for each check.

        `review` lists checks that an evaluator scores: a run that fails one goes to the queue.
        `review_each_run` lists checks that only a person can make: each production run goes to the queue.
        """
        checks = agent["review"] + agent["review_each_run"]
        if not checks:
            return None
        title, each_run = agent["title"], agent["review_each_run"]
        which = f"Each production run of {title}" if each_run else f"Production runs of {title} that failed a check"
        queue = {
            "name": f"{agent['name']}: review",
            "description": f"{which}. An automation adds them.",
            "rubric_instructions": "Read what the agent produced. For each check, give your own verdict: pass (1) or fail (0). "
                                   "If an evaluator gave a verdict, yours is saved next to it and does not replace it. "
                                   "Use the note to say why.",
            "rubric_items": [{"feedback_key": key, "description": f"Your verdict on {key}"} for key in checks],
        }
        if each_run:
            self.score_fields(each_run)
        found = self.call("GET", "/annotation-queues", params={"name": queue["name"]})
        if not found:
            return self.call("POST", "/annotation-queues", json=queue)["id"]
        self.call("PATCH", f"/annotation-queues/{found[0]['id']}", json=queue)   # The checks under `review` can change.
        return found[0]["id"]

    def score_fields(self, checks: list[str]) -> None:
        """Make a feedback configuration for each check that has none. The queue page shows a score field only for a check with one.

        An evaluator makes the configuration with its first score. No evaluator scores a check under `review_each_run`.
        """
        configured = {c["feedback_key"] for c in self.call("GET", "/feedback-configs", params={"key": checks})}
        for key in set(checks) - configured:
            self.call("POST", "/feedback-configs", json={
                "feedback_key": key, "feedback_config": {"type": "continuous", "min": 0, "max": 1}})

    def register(self, agent: dict) -> dict:
        """Make the resources for a normalised registration. Return the agent's entry in the lock."""
        record = self.langsmith_agent(agent)
        projects = {e.environment: str(e.tracer_session_id) for e in record.environments}
        tier = self.tag_value("Risk_Tier", str(agent["tier"]))
        for environment, project_id in projects.items():
            sensitivity = "Sensitive" if environment == "PRODUCTION" else "Synthetic"
            self.tag("project", project_id, self.tag_value("Data_Classification", sensitivity), tier)

        dataset_name = agent.get("dataset", f"{agent['name']}-certification")
        dataset_id = self.dataset(dataset_name)
        dataset_file = HERE / "datasets" / f"{dataset_name}.jsonl"
        if dataset_file.exists():
            if "dataset_tag" not in agent:
                raise SystemExit(f"{agent['name']}: datasets/{dataset_name}.jsonl is the platform's, so the registration needs dataset_tag.")
            self.sync_dataset(dataset_id, dataset_file, agent["dataset_tag"])
        self.tag("dataset", dataset_id, self.tag_value("Data_Classification", "Synthetic"), record.tag_value_id)
        queue_id = self.review_queue(agent)
        if queue_id:
            self.tag("queue", queue_id, record.tag_value_id)   # The queue shows on the agent's page.
        for app in agent["apps"]:   # A Custom App has an ID after its first `langsmith apps push`.
            published = HERE / app / ".langsmith/app.json"
            if published.exists():
                self.tag("custom_app", json.loads(published.read_text())["app_id"], record.tag_value_id)
        return {
            **agent,
            "staging_project_id": projects["STAGING"],
            "production_project_id": projects["PRODUCTION"],
            "dataset_id": dataset_id,
            "review_queue_id": queue_id,
        }


def workspaces() -> dict:
    """The workspaces other than the home one: name => {id: ...}. The file is optional."""
    file = HERE / "workspaces.yaml"
    return (yaml.safe_load(file.read_text()) or {}) if file.exists() else {}


def main() -> None:
    registrar = Registrar(Client())   # The home workspace, from LANGSMITH_WORKSPACE_ID.
    others = {name: Registrar(Client(workspace_id=workspace["id"])) for name, workspace in workspaces().items()}
    agents = {}
    for path in sorted((HERE / "agents").glob("*.yaml")):
        agent = normalised(yaml.safe_load(path.read_text()))
        if agent.get("workspace") and agent["workspace"] not in others:
            raise SystemExit(f"{path.name}: workspaces.yaml has no workspace named {agent['workspace']}.")
        agent = (others[agent["workspace"]] if agent.get("workspace") else registrar).register(agent)
        agents[agent["name"]] = agent
        where = f", in the workspace {agent['workspace']}" if agent.get("workspace") else ""
        print(f"{agent['name']}: tier {agent['tier']}, registered{where}")
    (HERE / "registry.lock.json").write_text(json.dumps(agents, indent=2) + "\n")
    # The alert log is not part of an agent's registration, so it has its own file. A change to it re-certifies nothing.
    (HERE / "alert_log.lock.json").write_text(json.dumps({"dataset_id": registrar.dataset(ALERT_LOG)}, indent=2) + "\n")


if __name__ == "__main__":
    main()
