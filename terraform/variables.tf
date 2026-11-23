variable "workspace_id" {
  description = "The workspace the registered agents live in."
  type        = string
}

variable "alert_webhook_url_env" {
  description = "The name of the environment variable that holds the webhook URL for alerts, for example a Slack incoming webhook. It is optional: alerts can go by email only."
  type        = string
  default     = ""
}

variable "alert_email_to" {
  description = "Who gets an email when an alert fires: one address, or several with commas between them. Use the people who act on a production score, for example the compliance reviewers."
  type        = string
  default     = ""
}

variable "alert_email_from" {
  description = "The sender of alert emails. The email provider must have verified this address."
  type        = string
  default     = ""
}

variable "alert_email_api_key" {
  description = "The API key of the email provider. With no key, alerts send no email."
  type        = string
  sensitive   = true
  default     = ""
}

variable "alert_email_api_url" {
  description = "The email provider's HTTP API. The body that alerts send is in SendGrid's format."
  type        = string
  default     = "https://api.sendgrid.com/v3/mail/send"
}
