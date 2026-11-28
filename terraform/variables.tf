variable "workspace_id" {
  description = "The workspace the registered agents live in."
  type        = string
}

variable "alert_webhook_url_env" {
  description = "The name of the environment variable that holds the webhook URL for alerts, for example a Slack incoming webhook. It is optional: each alert goes to the alert log without it."
  type        = string
  default     = ""
}

variable "judges" {
  description = "Feedback key => evaluator ID of an aligned LLM judge. The platform binds the judge for each agent that lists the key under soft_fail."
  type        = map(string)
  default     = {}
}

variable "langsmith_api_url" {
  description = "The LangSmith API that an alert calls to write to the alert log."
  type        = string
  default     = "https://api.smith.langchain.com"
}

variable "name_suffix" {
  description = "Added to the name of each role and of the access policy. Roles belong to the organization, so a second setup in the same organization needs its own names, for example \" (team B)\"."
  type        = string
  default     = ""
}
