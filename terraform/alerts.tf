# Alerts on production scores. Each hard fail that an evaluator scores in an agent's Production
# environment has one alert. The drift check looks at 7 days each night. An alert looks at minutes.
#
# LangSmith does not accept an alert with no notification. So each alert writes one run to a project
# in this workspace, `pantheon-alerts`: the alerts are in one list, in LangSmith, and need no other tool.
# If a webhook is set, for example a Slack incoming webhook, each alert goes there too.

# The key that an alert uses to write its run. It is not a person's key and not the CI key.
resource "langsmith_service_key" "alerts" {
  description = "Alerts write a run to the pantheon-alerts project (pantheon-platform)"
  workspaces  = [var.workspace_id]
  role_id     = data.langsmith_workspace_role.editor.id
}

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
  for_each       = local.alerts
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
    [{
      target  = "webhook"
      url_env = null
      config_json = jsonencode({
        url          = "${var.langsmith_api_url}/runs"
        project_name = "${each.value.agent}-production"
        headers      = jsonencode({ "Content-Type" = "application/json", "x-api-key" = langsmith_service_key.alerts.key })
        body = jsonencode({
          name         = "${each.value.key} is below ${local.alert_below} (${each.value.agent}, production)"
          run_type     = "chain"
          session_name = "pantheon-alerts"
          inputs       = { agent = each.value.agent, check = each.value.key, environment = "production" }
          outputs      = { threshold = local.alert_below, window_minutes = local.policy.alerts.window_minutes }
        })
      })
    }],
    var.alert_webhook_url_env == "" ? [] : [{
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
