# The model that LLM judges use. The key goes into a workspace secret, so no
# person and no evaluator handles it. The default is the LangSmith LLM Gateway.
# To use a different provider, set these variables.

variable "judge_model_key" {
  description = "API key for the judge model. For the default, this is an LLM Gateway key."
  type        = string
  sensitive   = true
}

variable "judge_model" {
  description = "The provider, the model name, and the endpoint for the judge model."
  type        = object({ provider = string, name = string, base_url = optional(string) })
  default = {
    provider = "openai"
    name     = "gpt-5.6-terra"
    base_url = "https://gateway.smith.langchain.com/openai/v1"
  }
}

resource "langsmith_workspace_secret" "judge_model" {
  key   = "OPENAI_API_KEY"
  value = var.judge_model_key
}

resource "langsmith_model_configuration" "judge" {
  name           = "Pantheon judge (${var.judge_model.name})"
  model_provider = var.judge_model.provider
  model          = var.judge_model.name
  base_url       = var.judge_model.base_url
  env_var_name   = langsmith_workspace_secret.judge_model.key
}
