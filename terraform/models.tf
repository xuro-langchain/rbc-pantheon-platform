# The model that LLM judges use. LangSmith's Chat and Playground find the same key.
# The key goes into a workspace secret, so no person and no evaluator handles it.
# The default is the LangSmith LLM Gateway, which is an OpenAI endpoint.
# For Anthropic, set judge_model_provider, judge_model_name and judge_model_key.

variable "judge_model_provider" {
  description = "The provider of the judge model: openai or anthropic. Use openai for the LLM Gateway."
  type        = string
  default     = "openai"

  validation {
    condition     = contains(["openai", "anthropic"], var.judge_model_provider)
    error_message = "The provider must be openai or anthropic."
  }
}

variable "judge_model_name" {
  description = "The name of the judge model, for example claude-sonnet-5-5."
  type        = string
  default     = "gpt-5.6-terra"
}

variable "judge_model_key" {
  description = "The provider's API key. For the default, this is an LLM Gateway key."
  type        = string
  sensitive   = true
}

variable "judge_model_base_url" {
  description = "The endpoint for an openai model. Set it to an empty string to use OpenAI's own endpoint."
  type        = string
  default     = "https://gateway.smith.langchain.com/openai/v1"
}

locals {
  # Each provider has a standard name for its key: OPENAI_API_KEY or ANTHROPIC_API_KEY.
  # LangSmith's own features look for the key under that name.
  judge_model_key_name = "${upper(var.judge_model_provider)}_API_KEY"

  # Only an openai model can have a different endpoint. An Anthropic model always uses Anthropic's endpoint.
  judge_model_base_url = var.judge_model_provider == "openai" && var.judge_model_base_url != "" ? var.judge_model_base_url : null
}

resource "langsmith_workspace_secret" "judge_model" {
  key   = local.judge_model_key_name
  value = var.judge_model_key
}

resource "langsmith_model_configuration" "judge" {
  name           = "Pantheon judge (${var.judge_model_name})"
  model_provider = var.judge_model_provider
  model          = var.judge_model_name
  base_url       = local.judge_model_base_url
  env_var_name   = langsmith_workspace_secret.judge_model.key
}
