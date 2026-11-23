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

You can run the script again safely. It does not make a resource twice.
"""
from __future__ import annotations

import json
import pathlib

import yaml
from langsmith import Client, NotFoundError

HERE = pathlib.Path(__file__).resolve().parent
client = Client()


def call(method: str, path: str, **kw):
    response = client.request_with_retries(method, path, **kw)
    return response.json() if response.content else None


def tag_value(key: str, value: str) -> str:
    """Return the ID of a tag value. Make the tag key and the tag value if they do not exist."""
    keys = {k["key"]: k["id"] for k in call("GET", "/workspaces/current/tag-keys")}
    key_id = keys.get(key) or call("POST", "/workspaces/current/tag-keys", json={"key": key})["id"]
    values = {v["value"]: v["id"] for v in call("GET", f"/workspaces/current/tag-keys/{key_id}/tag-values")}
    return values.get(value) or call("POST", f"/workspaces/current/tag-keys/{key_id}/tag-values",
                                     json={"value": value})["id"]


def tag(resource_type: str, resource_id: str, *value_ids: str) -> None:
    for value_id in value_ids:
        call("POST", "/workspaces/current/taggings", json={
            "tag_value_id": value_id, "resource_type": resource_type, "resource_id": resource_id})


def langsmith_agent(agent: dict):
    """The LangSmith agent for a registration. Make it if it does not exist, and keep its name the same as the title."""
    try:
        record = client.agents.retrieve(agent["name"])
    except NotFoundError:
        return client.agents.create(id=agent["name"], name=agent["title"], source_type="EXTERNAL",
                                    agent_type=agent.get("type", "custom").upper())
    return record if record.name == agent["title"] else client.agents.update(agent["name"], name=agent["title"])


def dataset(name: str) -> str:
    found = call("GET", "/datasets", params={"name": name})
    return found[0]["id"] if found else call("POST", "/datasets", json={"name": name, "data_type": "kv"})["id"]


def review_queue(agent: dict) -> str | None:
    """The queue where people review this agent's production runs. A reviewer gives a verdict for each check.

    `review` lists checks that an evaluator scores: a run that fails one goes to the queue.
    `review_each_run` lists checks that only a person can make: each production run goes to the queue.
    """
    checks = agent.get("review", []) + agent.get("review_each_run", [])
    if not checks:
        return None
    which = "Each production run" if agent.get("review_each_run") else "Production runs"
    queue = {
        "name": f"{agent['name']}: review",
        "description": f"{which} of {agent['title']}{'' if agent.get('review_each_run') else ' that failed a check'}. "
                       "An automation adds them.",
        "rubric_instructions": "Read what the agent produced. For each check, give your own verdict: pass (1) or fail (0). "
                               "If an evaluator gave a verdict, yours is saved next to it and does not replace it. "
                               "Use the note to say why.",
        "rubric_items": [{"feedback_key": key, "description": f"Your verdict on {key}"} for key in checks],
    }
    found = call("GET", "/annotation-queues", params={"name": queue["name"]})
    if not found:
        return call("POST", "/annotation-queues", json=queue)["id"]
    call("PATCH", f"/annotation-queues/{found[0]['id']}", json=queue)   # The checks under `review` can change.
    return found[0]["id"]


def register(agent: dict) -> dict:
    record = langsmith_agent(agent)
    projects = {e.environment: str(e.tracer_session_id) for e in record.environments}
    tier = tag_value("Risk_Tier", str(agent["tier"]))
    for environment, project_id in projects.items():
        sensitivity = "Sensitive" if environment == "PRODUCTION" else "Synthetic"
        tag("project", project_id, tag_value("Data_Classification", sensitivity), tier)

    dataset_id = dataset(agent.get("dataset", f"{agent['name']}-certification"))
    tag("dataset", dataset_id, tag_value("Data_Classification", "Synthetic"), record.tag_value_id)
    queue_id = review_queue(agent)
    if queue_id:
        tag("queue", queue_id, record.tag_value_id)   # The queue shows on the agent's page.
    for app in agent.get("apps", []):   # A Custom App has an ID after its first `langsmith apps push`.
        published = HERE / app / ".langsmith/app.json"
        if published.exists():
            tag("custom_app", json.loads(published.read_text())["app_id"], record.tag_value_id)
    return {
        **agent,
        "hard_fail": agent.get("hard_fail", []),
        "soft_fail": agent.get("soft_fail", []),
        "staging_project_id": projects["STAGING"],
        "production_project_id": projects["PRODUCTION"],
        "dataset_id": dataset_id,
        "review": agent.get("review", []),
        "review_queue_id": queue_id,
    }


def main() -> None:
    agents = {}
    for path in sorted((HERE / "agents").glob("*.yaml")):
        agent = register(yaml.safe_load(path.read_text()))
        agents[agent["name"]] = agent
        print(f"{agent['name']}: tier {agent['tier']}, registered")
    (HERE / "registry.lock.json").write_text(json.dumps(agents, indent=2) + "\n")


if __name__ == "__main__":
    main()
