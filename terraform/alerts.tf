# Alerts on production scores. Each hard fail that an evaluator scores in an agent's Production
# environment has one alert. The drift check looks at 7 days each night. An alert looks at minutes.
#
# An alert must notify someone. Each alert sends an email to the people who act on it, through the
# HTTP API of an email provider (the default is SendGrid). A webhook, for example a Slack incoming
# webhook, is a second place. With neither one set, Terraform makes no alerts.

locals {
  policy = yamldecode(file("${path.module}/../policy/policy.yaml"))

  # The gate certifies a hard fail only at 1.0. So the certified score minus the drift tolerance is this value.
  alert_below = 1 - local.policy.drift.tolerance

  alerts = merge([
    for agent, entry in local.agents : {
      # A check that has no evaluator here has no score in Production, so an alert on it cannot fire.
      for key in concat(local.policy.hard_fail, entry.hard_fail) :
      "${agent}/${key}" => { agent = agent, key = key, entry = entry } if contains(keys(local.sources), key)
    }
  ]...)
}

locals {
  # Whether there is a key is not a secret. The key itself is.
  alert_email   = var.alert_email_to != "" && nonsensitive(var.alert_email_api_key != "")
  alert_webhook = var.alert_webhook_url_env != ""
}

resource "langsmith_alert_rule" "hard_fail" {
  for_each       = { for name, alert in local.alerts : name => alert if local.alert_email || local.alert_webhook }
  session_id     = each.value.entry.production_project_id
  name           = "pantheon: ${each.value.key} (${each.value.agent}, production)"
  description    = "The mean of ${each.value.key} over ${local.policy.alerts.window_minutes} minutes is below ${local.alert_below}. The certified score is 1."
  type           = "threshold"
  attribute      = "feedback_score"
  aggregation    = "avg"
  window_minutes = local.policy.alerts.window_minutes
  operator       = "lt"
  threshold      = local.alert_below
  filter         = "eq(feedback_key, \"${each.value.key}\")"

  actions = concat(
    !local.alert_email ? [] : [{
      target  = "webhook"
      url_env = null
      config_json = jsonencode({
        url          = var.alert_email_api_url
        project_name = "${each.value.agent}-production"
        # The key of the email provider is in the Terraform state. Keep the state where the CI key is kept.
        headers = jsonencode({ "Content-Type" = "application/json", "Authorization" = "Bearer ${var.alert_email_api_key}" })
        body = jsonencode({
          personalizations = [{ to = [for address in split(",", var.alert_email_to) : { email = trimspace(address) }] }]
          from             = { email = var.alert_email_from }
          subject          = "${each.value.entry.title}: ${each.value.key} is below ${local.alert_below} in Production"
          content = [{
            type  = "text/plain"
            value = "The mean of ${each.value.key} over the last ${local.policy.alerts.window_minutes} minutes is below ${local.alert_below} in the Production environment of ${each.value.entry.title}. The certified score is 1. Open the agent registry in LangSmith to see the scores, and the agent's review queue to see the runs."
          }]
        })
      })
    }],
    !local.alert_webhook ? [] : [{
      target = "webhook"
      # The provider reads the URL from this variable and keeps it out of the Terraform state.
      url_env = var.alert_webhook_url_env
      config_json = jsonencode({
        headers = jsonencode({ "Content-Type" = "application/json" })
        # A Slack webhook shows `text`.
        body = jsonencode({ text = "${each.value.entry.title}: ${each.value.key} is below ${local.alert_below} in Production." })
      })
    }]
  )
}
