# Five personas. The deny policy matches only projects tagged Sensitive, so
# nothing outside the registered agents' production projects is affected.

data "langsmith_workspace_role" "editor" { name = "WORKSPACE_USER" }
data "langsmith_workspace_role" "viewer" { name = "WORKSPACE_VIEWER" }

# A built-in role can hold a permission for a feature that the organization does not have, and LangSmith refuses
# a custom role that names one. The script lists the permissions that a custom role can hold here.
data "external" "assignable_permissions" {
  program = ["python3", "${path.module}/../scripts/assignable_permissions.py"]
}

locals {
  assignable = toset(split(",", data.external.assignable_permissions.result.permissions))
  viewer     = [for permission in data.langsmith_workspace_role.viewer.permissions : permission if contains(local.assignable, permission)]
  editor     = [for permission in data.langsmith_workspace_role.editor.permissions : permission if contains(local.assignable, permission)]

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
  certifier = sort(distinct(concat(local.viewer, local.evaluate)))

  # A reviewer works a queue and records verdicts. The role does not give runs:read.
  # The access policy in trace_access.py gives it back for the quality-assurance sample only.
  review   = ["annotation-queues:update", "feedback:create", "feedback:update"]
  no_bulk  = ["runs:read", "bulk-exports:read", "datasets:download"]
  reviewer = sort(setsubtract(concat(local.viewer, local.review), local.no_bulk))

  # An approval for Production is a mark on the certified experiment. An experiment is a project,
  # so projects:update decides who can approve. The approver has it. The owner of an agent does not,
  # so an owner cannot approve the release of their own agent.
  approve  = ["projects:update"]
  owner    = sort(setsubtract(local.editor, local.approve))
  approver = sort(distinct(concat(local.viewer, local.approve)))
}

# An alert writes one row to the alert log, which is a dataset. Its key can do that and nothing else.
resource "langsmith_workspace_role" "alert_writer" {
  display_name = "Pantheon · Alert Writer${var.name_suffix}"
  description  = "For the key that LangSmith alerts use. Adds rows to datasets. Reads no traces."
  permissions  = ["datasets:read", "datasets:update"]
}

resource "langsmith_workspace_role" "agent_owner" {
  display_name = "Pantheon · Agent Owner${var.name_suffix}"
  description  = "Builds and operates an agent. Reads its traces in full. Cannot approve a release."
  permissions  = local.owner
}

resource "langsmith_workspace_role" "evaluator" {
  display_name = "Pantheon · Evaluator${var.name_suffix}"
  description  = "Certifies agents. Sees runs, scores and feedback; not the content of sensitive traces."
  permissions  = local.certifier
}

resource "langsmith_workspace_role" "trace_reviewer" {
  display_name = "Pantheon · Trace Reviewer (JIT)${var.name_suffix}"
  description  = "An evaluator cleared, for a limited time, to read sensitive trace content."
  permissions  = local.certifier
}

resource "langsmith_workspace_role" "compliance_reviewer" {
  display_name = "Pantheon · Compliance Reviewer${var.name_suffix}"
  description  = "Reviews flagged production runs. Reads only the traces in the quality-assurance sample."
  permissions  = local.reviewer
}

resource "langsmith_workspace_role" "release_approver" {
  display_name = "Pantheon · Release Approver${var.name_suffix}"
  description  = "Approves a certified build for Production. Sees runs, scores and feedback; not the content of sensitive traces."
  permissions  = local.approver
}

resource "langsmith_access_policy" "hide_sensitive_payloads" {
  name        = "Hide sensitive trace content${var.name_suffix}"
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

resource "langsmith_access_policy_attachment" "release_approver" {
  role_id          = langsmith_workspace_role.release_approver.id
  access_policy_id = langsmith_access_policy.hide_sensitive_payloads.id
}
