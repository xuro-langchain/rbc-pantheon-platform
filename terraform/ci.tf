# The credential agent CI uses: scoped to this workspace, minted here, never a person's token.
resource "langsmith_service_key" "ci" {
  description = "Certification CI for registered agents (pantheon-platform)"
  workspaces  = [var.workspace_id]
  role_id     = data.langsmith_workspace_role.editor.id
}

output "ci_key" {
  value     = langsmith_service_key.ci.key
  sensitive = true
}
