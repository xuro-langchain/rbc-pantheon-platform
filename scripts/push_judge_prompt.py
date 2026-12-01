#!/usr/bin/env python3
"""Push a judge's prompt to the LangSmith prompt hub, and print the commit that holds it.

Terraform calls this through an `external` data source. It reads one JSON object from stdin:

    {"handle": "pantheon-judge-fair-lending", "file": "../judges/standard/fair_lending.json", "model": "<model as JSON>",
     "workspace_id": "<ID, or - for the home workspace>"}

and prints {"commit": "<hash>"}. The LangSmith Terraform provider has no resource for a prompt, so this script is
the part that Terraform cannot do itself. It pushes only when the prompt in the hub differs from the file, so a
plan with no change to the judge makes no commit.

It needs LANGSMITH_API_KEY and LANGSMITH_WORKSPACE_ID, and reads LANGSMITH_ENDPOINT for a self-hosted instance.
"""
import json
import os
import sys
import urllib.error
import urllib.request

API = os.environ.get("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com").rstrip("/")
HEADERS = {"x-api-key": os.environ["LANGSMITH_API_KEY"], "X-Tenant-Id": os.environ["LANGSMITH_WORKSPACE_ID"],
           "Content-Type": "application/json"}
ROLES = {"system": "SystemMessagePromptTemplate", "human": "HumanMessagePromptTemplate", "ai": "AIMessagePromptTemplate"}


def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    request = urllib.request.Request(API + path, method=method, headers=HEADERS,
                                     data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, {"detail": error.read().decode()[:300]}


def manifest(judge: dict, key: str, model: dict) -> dict:
    """The judge as LangSmith stores one: a structured prompt, then the model."""
    variables = sorted(judge["variable_mapping"])
    messages = [{"lc": 1, "type": "constructor", "id": ["langchain", "prompts", "chat", ROLES[role]],
                 "kwargs": {"prompt": {"lc": 1, "type": "constructor", "name": "PromptTemplate",
                                       "id": ["langchain", "prompts", "prompt", "PromptTemplate"],
                                       "kwargs": {"input_variables": [v for v in variables if "{{" + v + "}}" in text],
                                                  "template": text, "template_format": "mustache"}}}}
                for role, text in judge["prompt"]]
    prompt = {"lc": 1, "type": "constructor", "name": "StructuredPrompt",
              "id": ["langchain_core", "prompts", "structured", "StructuredPrompt"],
              # The verdict comes back as JSON that follows the schema. The default is a forced tool call, and Anthropic
              # refuses a forced tool call on the turns where the model decides to think first, so some runs got no score.
              "kwargs": {"input_variables": variables, "messages": messages, "schema_": {**judge["schema"], "title": key},
                         "structured_output_kwargs": {"method": "json_schema"}}}
    return {"lc": 1, "type": "constructor", "id": ["langchain", "schema", "runnable", "RunnableSequence"],
            "kwargs": {"first": prompt, "last": model}}


def main() -> None:
    query = json.load(sys.stdin)
    if query.get("workspace_id", "-") != "-":   # A judge for an agent in another workspace. "-" is the home workspace.
        HEADERS["X-Tenant-Id"] = query["workspace_id"]
    handle, key = query["handle"], query["key"]
    wanted = manifest(json.load(open(query["file"])), key, json.loads(query["model"]))

    status, latest = call("GET", f"/commits/-/{handle}/latest?include_model=true")
    if status == 404:
        status, made = call("POST", "/repos/", {"repo_handle": handle, "is_public": False,
                                                "description": f"Pantheon judge {key}. Managed by Terraform."})
        if status >= 300:
            sys.exit(f"Could not create the prompt {handle}: {status} {made}")
        latest = {}
    elif status >= 300:
        sys.exit(f"Could not read the prompt {handle}: {status} {latest}")

    same = json.dumps(latest.get("manifest"), sort_keys=True) == json.dumps(wanted, sort_keys=True)
    if not same:
        body = {"manifest": wanted}
        if latest.get("commit_hash"):
            body["parent_commit"] = latest["commit_hash"]
        status, pushed = call("POST", f"/commits/-/{handle}", body)
        if status >= 300:
            sys.exit(f"Could not push the prompt {handle}: {status} {pushed}")
        status, latest = call("GET", f"/commits/-/{handle}/latest")
    print(json.dumps({"commit": latest["commit_hash"]}))


if __name__ == "__main__":
    main()
