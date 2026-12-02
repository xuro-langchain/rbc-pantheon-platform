# The model that LLM judges use. The key goes into a workspace secret, so no person and no evaluator handles it.
# The default is Claude. The endpoint is the provider's own, or the LangSmith LLM Gateway if you set judge_model_base_url.
# Set these variables to the agent repository's model settings, so that the judges and the agents use one provider.

variable "judge_model_provider" {
  description = "The provider of the judge model: anthropic or openai."
  type        = string
  default     = "anthropic"

  validation {
    condition     = contains(["openai", "anthropic"], var.judge_model_provider)
    error_message = "The provider must be openai or anthropic."
  }
}

variable "judge_model_name" {
  description = "The name of the judge model, for example claude-sonnet-5-5."
  type        = string
  default     = "claude-sonnet-5-5"
}

variable "judge_model_key" {
  description = "The provider's API key, or an LLM Gateway key if judge_model_base_url is a gateway endpoint."
  type        = string
  sensitive   = true
}

variable "judge_model_base_url" {
  description = "The endpoint for the judge model. Leave it empty for the provider's own endpoint. For the LLM Gateway, give the gateway's endpoint for the provider, for example https://gateway.smith.langchain.com/anthropic/."
  type        = string
  default     = ""
}

locals {
  # Each provider has a standard name for its key: OPENAI_API_KEY or ANTHROPIC_API_KEY.
  # LangSmith's own features look for the key under that name.
  judge_model_key_name = "${upper(var.judge_model_provider)}_API_KEY"
  judge_model_base_url = var.judge_model_base_url != "" ? var.judge_model_base_url : null
}

resource "langsmith_workspace_secret" "judge_model" {
  key   = local.judge_model_key_name
  value = var.judge_model_key
}

# A secret belongs to one workspace, so each other workspace that has an agent gets its own copy of the key.
resource "langsmith_workspace_secret" "judge_model_other" {
  for_each     = local.other_workspaces
  workspace_id = each.value
  key          = local.judge_model_key_name
  value        = var.judge_model_key
}

resource "langsmith_model_configuration" "judge" {
  name           = "Pantheon judge (${var.judge_model_name})"
  model_provider = var.judge_model_provider
  model          = var.judge_model_name
  base_url       = local.judge_model_base_url
  env_var_name   = langsmith_workspace_secret.judge_model.key
}

# The provider cannot offer the configuration to every feature, set a feature's default model, or store the endpoint
# under the name that LangSmith Chat reads. A script does these after the configuration is made or changed.
resource "terraform_data" "model_features" {
  triggers_replace = {
    configuration = langsmith_model_configuration.judge.id
    name          = langsmith_model_configuration.judge.name
    base_url      = coalesce(local.judge_model_base_url, "-")
  }

  provisioner "local-exec" {
    command = "python3 ${path.module}/../scripts/ensure_model_features.py '${langsmith_model_configuration.judge.name}'"
  }
}
