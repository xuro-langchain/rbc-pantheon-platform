output "roles" {
  value = {
    agent_owner         = langsmith_workspace_role.agent_owner.id
    evaluator           = langsmith_workspace_role.evaluator.id
    trace_reviewer      = langsmith_workspace_role.trace_reviewer.id
    compliance_reviewer = langsmith_workspace_role.compliance_reviewer.id
  }
}
