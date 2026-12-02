#!/usr/bin/env python3
"""Make the workspace's model configuration usable by every LangSmith feature. Terraform calls this after an apply.

    python3 scripts/ensure_model_features.py "<name of the model configuration>"

Terraform creates the configuration, and the provider has no setting for the three things that this script does:

1. Chat reads the endpoint under a different name. Terraform stores it as `base_url`, which the evaluators read.
   LangSmith Chat reads `anthropic_api_url`. Without it, Chat sends the workspace's key straight to Anthropic, and a
   key for the LLM Gateway gets a 401 there. So the script stores the endpoint under both names.
2. A new configuration is offered to the Playground, evaluators and Chat only. The script offers it to Fleet and
   Insights too.
3. No feature has a default model. The script makes this configuration the default of each feature that has none.
   A default that someone chose is kept.

It reads LANGSMITH_API_KEY, LANGSMITH_WORKSPACE_ID and LANGSMITH_ENDPOINT. You can run it again safely.
"""
import json
import os
import sys
import urllib.error
import urllib.request

API = os.environ.get("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com").rstrip("/") + "/api/v1"
HEADERS = {"x-api-key": os.environ["LANGSMITH_API_KEY"], "X-Tenant-Id": os.environ["LANGSMITH_WORKSPACE_ID"],
           "Content-Type": "application/json"}
FLAGS = ["available_in_playground", "available_in_evaluators", "available_in_agent_builder", "available_in_polly",
         "available_in_insights_heavy", "available_in_insights_light"]
FEATURES = ["playground", "evaluators", "agent-builder", "polly", "insights-heavy", "insights-light"]


def call(method: str, path: str, body: dict | None = None):
    request = urllib.request.Request(API + path, method=method, headers=HEADERS,
                                     data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        sys.exit(f"{method} {path}: {error.code} {error.read().decode()[:300]}")


def main() -> None:
    name = sys.argv[1]
    found = [c for c in call("GET", "/playground-settings") if c.get("name") == name]
    if not found:
        sys.exit(f"The workspace has no model configuration named {name!r}.")
    config = found[0]

    change = {flag: True for flag in FLAGS if config.get(flag) is not True}
    kwargs = (config.get("settings") or {}).get("kwargs") or {}
    is_anthropic = "ChatAnthropic" in ((config.get("settings") or {}).get("id") or [])
    if is_anthropic and kwargs.get("base_url") and kwargs.get("anthropic_api_url") != kwargs["base_url"]:
        change["settings"] = {**config["settings"], "kwargs": {**kwargs, "anthropic_api_url": kwargs["base_url"]}}
    if change:
        call("PATCH", f"/playground-settings/{config['id']}", change)
        print(f"{name}: updated {sorted(change)}")
    else:
        print(f"{name}: each feature can use it already")

    features = call("GET", "/platform/features")
    features = features if isinstance(features, list) else (features or {}).get("items", [])
    defaults = {f.get("feature"): f.get("default_model") for f in features if isinstance(f, dict)}
    known = {c["id"] for c in call("GET", "/playground-settings")}
    for feature in FEATURES:
        if defaults.get(feature) in known:   # Someone chose a default, and it still exists.
            continue
        call("PUT", f"/platform/features/{feature}/default-model", {"model": config["id"]})
        print(f"{feature}: its default model is {name}")


if __name__ == "__main__":
    main()
