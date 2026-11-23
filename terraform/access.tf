# Four personas. The deny policy matches only projects tagged Sensitive, so
# nothing outside the registered agents' production projects is affected.

data "langsmith_workspace_role" "editor" { name = "WORKSPACE_USER" }
data "langsmith_workspace_role" "viewer" { name = "WORKSPACE_VIEWER" }

locals {
  # What certifying an agent takes beyond reading: datasets, experiments,
  # evaluators and review queues. Not sharing runs, not editing projects.
  evaluate = [
    "annotation-queues:create", "annotation-queues:update",
    "datasets:create", "datasets:update", "datasets:tag-on-create",
    "experiments:run", "runs:create",
    "feedback:create", "feedback:update", "feedback-configs:create", "feedback-configs:update",
    "prompts:create", "prompts:update", "prompts:tag",
    "rules:create", "rules:update",
  ]
  certifier = sort(distinct(concat(data.langsmith_workspace_role.viewer.permissions, local.evaluate)))

  # A reviewer works a queue and records verdicts. The role does not give runs:read.
  # The access policy in trace_access.py gives it back for the quality-assurance sample only.
  review   = ["annotation-queues:update", "feedback:create", "feedback:update"]
  no_bulk  = ["runs:read", "bulk-exports:read", "datasets:download"]
  reviewer = sort(setsubtract(concat(data.langsmith_workspace_role.viewer.permissions, local.review), local.no_bulk))
}

resource "langsmith_workspace_role" "agent_owner" {
  display_name = "Pantheon · Agent Owner"
  description  = "Builds and operates an agent. Reads its traces in full."
  permissions  = data.langsmith_workspace_role.editor.permissions
}

resource "langsmith_workspace_role" "evaluator" {
  display_name = "Pantheon · Evaluator"
  description  = "Certifies agents. Sees runs, scores and feedback; not the content of sensitive traces."
  permissions  = local.certifier
}

resource "langsmith_workspace_role" "trace_reviewer" {
  display_name = "Pantheon · Trace Reviewer (JIT)"
  description  = "An evaluator cleared, for a limited time, to read sensitive trace content."
  permissions  = local.certifier
}

resource "langsmith_workspace_role" "compliance_reviewer" {
  display_name = "Pantheon · Compliance Reviewer"
  description  = "Reviews flagged production runs. Reads only the traces in the quality-assurance sample."
  permissions  = local.reviewer
}

resource "langsmith_access_policy" "hide_sensitive_payloads" {
  name        = "Hide sensitive trace content"
  description = "Inputs and outputs of runs in Sensitive projects are hidden. Runs, metadata and feedback stay visible."
  effect      = "deny"
  condition_groups = [for permission in ["runs:read-inputs", "runs:read-outputs"] : {
    permission    = permission
    resource_type = "project"
    conditions = [{
      attribute_name  = "resource_tag_key"
      attribute_key   = "Data_Classification"
      operator        = "equals"
      attribute_value = "Sensitive"
    }]
  }]
}

resource "langsmith_access_policy_attachment" "evaluator" {
  role_id          = langsmith_workspace_role.evaluator.id
  access_policy_id = langsmith_access_policy.hide_sensitive_payloads.id
}
