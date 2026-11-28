"""Make the access policy that lets reviewers read the quality-assurance sample, and nothing else.

    uv run --env-file .env python trace_access.py

Run it after Terraform. Terraform makes the role, Pantheon · Compliance Reviewer,
without `runs:read`. This policy gives `runs:read` back for one kind of trace:
a trace whose root run has the metadata `qa_sample = "true"`. The application
sets that value when the trace starts, and LangSmith does not let it change.

The Terraform provider cannot make a condition on run metadata yet. When it can,
this policy moves to terraform/access.tf.

You can run the script again safely. Run it again after Terraform replaces the role:
the new role has a new ID, and the script attaches the policy to it.
"""
import os

from langsmith import Client

# A second setup in the same organization names its roles with a suffix (ROLE_SUFFIX in .env).
ROLE = "Pantheon · Compliance Reviewer" + os.environ.get("ROLE_SUFFIX", "")
POLICY = {
    "name": "Read the quality-assurance sample",
    "description": "Reviewers read a trace only if its root run has the metadata qa_sample = \"true\".",
    "effect": "allow",
    "condition_groups": [{
        "permission": "runs:read",
        "resource_type": "project",
        "conditions": [{"attribute_name": "root_run_metadata", "attribute_key": "qa_sample",
                        "operator": "equals", "attribute_value": "true"}],
    }],
}
POLICIES = "/api/v1/platform/orgs/current/access-policies"


def main() -> None:
    client = Client()
    roles = client.request_with_retries("GET", "/api/v1/orgs/current/roles").json()
    role = next((r["id"] for r in roles if r.get("display_name") == ROLE), None)
    if role is None:
        raise SystemExit(f"The role {ROLE} does not exist. Apply Terraform first.")

    policies = client.request_with_retries("GET", POLICIES).json()["access_policies"]
    policy = next((policy for policy in policies if policy["name"] == POLICY["name"]), None)
    if policy is None:
        client.request_with_retries("POST", POLICIES, json={**POLICY, "role_ids": [role]})
        print(f"{POLICY['name']}: made, and attached to {ROLE}")
    elif role in policy["role_ids"]:
        print(f"{POLICY['name']}: exists, and is attached to {ROLE}")
    else:
        # Terraform made the role again, so the role has a new ID and the policy is not attached to it.
        client.request_with_retries("POST", f"/api/v1/platform/orgs/current/roles/{role}/access-policies",
                                    json={"access_policy_ids": [policy["id"]]})
        print(f"{POLICY['name']}: attached again to {ROLE}")


if __name__ == "__main__":
    main()
