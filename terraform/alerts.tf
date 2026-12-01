# Alerts on production scores. Each check of the gate that has a score in an agent's Production
# environment has one LangSmith alert. The drift check looks at 7 days each night. An alert looks at minutes.
#
# LangSmith keeps no record of an alert that fired: it only calls the alert's webhook. So each alert
# calls LangSmith's own API and adds a row to the alert log, the dataset `pantheon-alerts`.
# The agent registry app shows the rows. A second webhook, for example a Slack channel, is optional.

locals {
  policy = yamldecode(file("${path.module}/../policy/policy.yaml"))

  alert_log = jsondecode(file("${path.module}/../alert_log.lock.json")) # register.py makes the dataset.

  # A check that has no evaluator and no judge here has no score in Production, so an alert on it cannot fire.
  alerts = merge([
    for agent, entry in local.agents : merge(
      # The gate certifies a hard fail only at 1.0. An alert fires below 1.0 minus the drift tolerance.
      { for key in concat(local.policy.hard_fail, entry.hard_fail) :
        "${agent}/${key}" => { agent = agent, key = key, entry = entry, below = 1 - local.policy.drift.tolerance }
      if contains(keys(local.sources), key) },
      # The gate holds a soft fail to the floor of the agent's tier. An alert fires below that floor.
      { for key in concat(local.policy.soft_fail, entry.soft_fail) :
        "${agent}/${key}" => { agent = agent, key = key, entry = entry, below = local.policy.tiers[entry.tier].floor }
      if contains(keys(local.sources), key) || contains(keys(var.judges), key) },
    )
  ]...)
}

# The key that the alerts send with each row. It is in the Terraform state and in each alert's settings,
# so its role lets it add rows to datasets and nothing else.
resource "langsmith_service_key" "alerts" {
  description = "LangSmith alerts write to the alert log (pantheon-platform)"
  workspaces  = [var.workspace_id]
  role_id     = langsmith_workspace_role.alert_writer.id
}

resource "langsmith_alert_rule" "hard_fail" {
  for_each       = local.alerts
  session_id     = each.value.entry.production_project_id
  workspace_id   = local.workspace_id_of[each.value.agent]
  name           = "pantheon: ${each.value.key} (${each.value.agent}, production)"
  description    = "The mean of ${each.value.key} over ${local.policy.alerts.window_minutes} minutes is below ${each.value.below}, the lowest score that the gate accepts in Production."
  type           = "threshold"
  attribute      = "feedback_score"
  aggregation    = "avg"
  window_minutes = local.policy.alerts.window_minutes
  operator       = "lt"
  threshold      = each.value.below
  filter         = "eq(feedback_key, \"${each.value.key}\")"

  actions = concat(
    [{
      target  = "webhook"
      url_env = null
      config_json = jsonencode({
        url          = "${var.langsmith_api_url}/api/v1/examples"
        project_name = "${each.value.agent}-production"
        headers      = jsonencode({ "Content-Type" = "application/json", "x-api-key" = langsmith_service_key.alerts.key })
        # LangSmith adds the alert's own fields to this body. The examples API keeps only the fields below.
        body = jsonencode({
          dataset_id = local.alert_log.dataset_id
          inputs = {
            agent          = each.value.agent
            check          = each.value.key
            below          = each.value.below
            window_minutes = local.policy.alerts.window_minutes
          }
          outputs = {}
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
        body = jsonencode({ text = "${each.value.entry.title}: ${each.value.key} is below ${each.value.below} in Production." })
      })
    }]
  )
}
