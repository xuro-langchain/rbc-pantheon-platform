# The platform team's LangSmith configuration: who can see what, and which
# evaluators every registered agent is held to. Reads registry.lock.json, which
# register.py writes after creating each agent's tagged projects and dataset.

terraform {
  required_providers {
    langsmith = { source = "langchain-ai/langsmith", version = "~> 0.0.20" }
    external  = { source = "hashicorp/external", version = "~> 2.3" } # Runs the script that pushes a judge's prompt.
  }
}

# Credentials come from LANGSMITH_API_KEY / LANGSMITH_WORKSPACE_ID.
provider "langsmith" {}

locals {
  agents = jsondecode(file("${path.module}/../registry.lock.json"))

  # An agent lives in the home workspace, which is the one in LANGSMITH_WORKSPACE_ID, unless its registration names
  # another one from workspaces.yaml. A resource with no workspace ID goes to the home workspace.
  # The file is optional, and it can hold only comments. Both give no other workspace.
  workspaces      = try({ for name, workspace in yamldecode(file("${path.module}/../workspaces.yaml")) : name => workspace }, {})
  workspace_of    = { for agent, entry in local.agents : agent => lookup(entry, "workspace", "") }
  workspace_id_of = { for agent, name in local.workspace_of : agent => name == "" ? null : local.workspaces[name].id }
  # The other workspaces that have an agent: name => ID.
  other_workspaces = { for name in distinct(values(local.workspace_of)) : name => local.workspaces[name].id if name != "" }
  # An evaluator belongs to one workspace, so each workspace gets its own copy. The home copy keeps its plain name.
  copy_prefix = { for agent, name in local.workspace_of : agent => name == "" ? "" : "${name}/" }
}
