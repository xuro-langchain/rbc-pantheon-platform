variable "workspace_id" {
  description = "The workspace the registered agents live in."
  type        = string
}

variable "alert_webhook_url_env" {
  description = "The name of the environment variable that holds the webhook URL for alerts, for example a Slack incoming webhook. LangSmith does not accept an alert with no notification, so an empty name makes no alerts."
  type        = string
  default     = ""
}
