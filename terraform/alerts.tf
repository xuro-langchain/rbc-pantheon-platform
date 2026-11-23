# Alerts on production scores. Each hard fail that an evaluator scores in an agent's Production
# environment has one alert. The drift check looks at 7 days each night. An alert looks at minutes.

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

resource "langsmith_alert_rule" "hard_fail" {
  for_each       = { for name, alert in local.alerts : name => alert if var.alert_webhook_url_env != "" }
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

  actions = [{
    target = "webhook"
    # The provider reads the URL from this variable and keeps it out of the Terraform state.
    url_env = var.alert_webhook_url_env
    config_json = jsonencode({
      headers = jsonencode({ "Content-Type" = "application/json" })
      # LangSmith adds the rule, the score and a link to the runs. A Slack webhook shows `text`.
      body = jsonencode({ text = "${each.value.entry.title}: ${each.value.key} is below ${local.alert_below} in Production." })
    })
  }]
}
