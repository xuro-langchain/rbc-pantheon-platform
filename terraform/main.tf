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
}
