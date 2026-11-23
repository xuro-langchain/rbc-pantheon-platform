variable "workspace_id" {
  description = "The workspace the registered agents live in."
  type        = string
}

variable "alert_webhook_url_env" {
  description = "The name of the environment variable that holds the webhook URL for alerts, for example a Slack incoming webhook. Each alert also writes a run to the pantheon-alerts project, so an empty name is fine."
  type        = string
  default     = ""
}

variable "langsmith_api_url" {
  description = "The LangSmith API that alerts write their run to. Change it for a region or a self-hosted instance."
  type        = string
  default     = "https://api.smith.langchain.com"
}
