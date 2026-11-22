# The platform team's LangSmith configuration: who can see what, and which
# evaluators every registered agent is held to. Reads registry.lock.json, which
# onboard.py writes after creating each agent's tagged projects and dataset.

terraform {
  required_providers {
    langsmith = { source = "langchain-ai/langsmith", version = "~> 0.0.20" }
  }
}

# Credentials come from LANGSMITH_API_KEY / LANGSMITH_WORKSPACE_ID.
provider "langsmith" {}

locals {
  agents = jsondecode(file("${path.module}/../registry.lock.json"))
  policy = yamldecode(file("${path.module}/../policy/policy.yaml"))
  standard = {
    for f in fileset("${path.module}/../evaluators/standard", "*.py") :
    trimsuffix(f, ".py") => file("${path.module}/../evaluators/standard/${f}")
  }
}
