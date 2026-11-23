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
   If queue_views/<agent>.js exists, the queue shows each run with that view and not as a list of the model's steps.
   It also attaches each Custom App that the agent lists under `apps`.
5. It writes registry.lock.json, which Terraform and the gate read.

You can run the script again safely. It does not make a resource twice.
"""
from __future__ import annotations

import json
import pathlib

import yaml
from langsmith import Client, NotFoundError

HERE = pathlib.Path(__file__).resolve().parent
LIST_KEYS = ("hard_fail", "soft_fail", "review", "review_each_run", "harbor", "apps")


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
        view = HERE / "queue_views" / f"{agent['name']}.js"
        if view.exists():
            queue["custom_view_id"] = self.queue_view(queue["name"], view.read_text())
        found = self.call("GET", "/annotation-queues", params={"name": queue["name"]})
        if not found:
            return self.call("POST", "/annotation-queues", json=queue)["id"]
        self.call("PATCH", f"/annotation-queues/{found[0]['id']}", json=queue)   # The checks and the view can change.
        return found[0]["id"]

    def score_fields(self, checks: list[str]) -> None:
        """Make a feedback configuration for each check that has none. The queue page shows a score field only for a check with one.

        An evaluator makes the configuration with its first score. No evaluator scores a check under `review_each_run`.
        """
        configured = {c["feedback_key"] for c in self.call("GET", "/feedback-configs", params={"key": checks})}
        for key in set(checks) - configured:
            self.call("POST", "/feedback-configs", json={
                "feedback_key": key, "feedback_config": {"type": "continuous", "min": 0, "max": 1}})

    def queue_view(self, name: str, code: str) -> str:
        """Upload a view for a review queue and return its ID. The code needs no build step, so it is also the compiled code."""
        views = "/api/v1/platform/annotation-queues/custom-views"
        view = {"name": name, "source": code, "compiled": code}
        ids = {v["name"]: v["id"] for v in self.call("GET", views)}
        if name not in ids:
            return self.call("POST", views, json=view)["id"]
        self.call("PATCH", f"{views}/{ids[name]}", json=view)
        return ids[name]

    def register(self, agent: dict) -> dict:
        """Make the resources for a normalised registration. Return the agent's entry in the lock."""
        record = self.langsmith_agent(agent)
        projects = {e.environment: str(e.tracer_session_id) for e in record.environments}
        tier = self.tag_value("Risk_Tier", str(agent["tier"]))
        for environment, project_id in projects.items():
            sensitivity = "Sensitive" if environment == "PRODUCTION" else "Synthetic"
            self.tag("project", project_id, self.tag_value("Data_Classification", sensitivity), tier)

        dataset_id = self.dataset(agent.get("dataset", f"{agent['name']}-certification"))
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


def main() -> None:
    registrar = Registrar(Client())
    agents = {}
    for path in sorted((HERE / "agents").glob("*.yaml")):
        agent = registrar.register(normalised(yaml.safe_load(path.read_text())))
        agents[agent["name"]] = agent
        print(f"{agent['name']}: tier {agent['tier']}, registered")
    (HERE / "registry.lock.json").write_text(json.dumps(agents, indent=2) + "\n")


if __name__ == "__main__":
    main()
