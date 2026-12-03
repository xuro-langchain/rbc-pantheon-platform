#!/usr/bin/env python3
"""Print the permissions that a custom role can hold in this organization.

Terraform calls this through an `external` data source, and prints {"permissions": "<names, comma separated>"}.
The built-in Editor and Viewer roles can hold a permission for a feature that the organization does not have,
and LangSmith refuses a custom role that names one. The custom roles are built from the built-in ones, so
terraform/access.tf keeps only the permissions in this list.

It needs LANGSMITH_API_KEY and LANGSMITH_WORKSPACE_ID, and reads LANGSMITH_ENDPOINT for a self-hosted instance.
"""
import json
import os
import urllib.request

API = os.environ.get("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com").rstrip("/")
request = urllib.request.Request(API + "/api/v1/orgs/permissions", headers={
    "x-api-key": os.environ["LANGSMITH_API_KEY"], "X-Tenant-Id": os.environ["LANGSMITH_WORKSPACE_ID"]})
with urllib.request.urlopen(request, timeout=60) as response:
    names = sorted({permission["name"] for permission in json.loads(response.read())})
print(json.dumps({"permissions": ",".join(names)}))
