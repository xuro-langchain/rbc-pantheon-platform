locals {
  personas = yamldecode(file("${path.module}/../personas.yaml"))
  roles = {
    agent_owner         = langsmith_workspace_role.agent_owner.id
    evaluator           = langsmith_workspace_role.evaluator.id
    trace_reviewer      = langsmith_workspace_role.trace_reviewer.id
    compliance_reviewer = langsmith_workspace_role.compliance_reviewer.id
    release_approver    = langsmith_workspace_role.release_approver.id
  }
  members = merge([for role, emails in local.personas : { for e in coalesce(emails, []) : e => role }]...)
}

resource "langsmith_workspace_membership" "persona" {
  for_each     = local.members
  workspace_id = var.workspace_id
  email        = each.key
  role_id      = local.roles[each.value]
}
