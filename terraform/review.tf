# Human review. A production run that fails a check goes to the agent's review queue.
# register.py makes the queue. Each agent lists the checks under `review` or `review_each_run` in its registration.

locals {
  # Quality assurance samples production traffic: the application sets qa_sample = "true" on a
  # trace when it starts. Reviewers can read only those traces (trace_access.py), so only those are queued.
  qa_sample = "and(eq(metadata_key, \"qa_sample\"), eq(metadata_value, \"true\"))"

  reviews = merge([
    for agent, entry in local.agents : {
      for key in entry.review : "${agent}/${key}" => { agent = agent, key = key, entry = entry }
    }
  ]...)
}

# An agent whose work no evaluator can grade in production lists checks under `review_each_run`.
# Each of its production runs goes to the queue, and a person makes those checks.
resource "langsmith_run_rule" "review_each_run" {
  for_each      = { for agent, entry in local.agents : agent => entry if length(entry.review_each_run) > 0 }
  display_name  = "pantheon: review each run (${each.key})"
  session_id    = each.value.production_project_id
  workspace_id  = local.workspace_id_of[each.key]
  sampling_rate = 1
  filter        = "eq(is_root, true)"

  add_to_annotation_queue_id = each.value.review_queue_id
}

resource "langsmith_run_rule" "review" {
  for_each      = local.reviews
  display_name  = "pantheon: review ${each.value.key} (${each.value.agent})"
  session_id    = each.value.entry.production_project_id
  workspace_id  = local.workspace_id_of[each.value.agent]
  sampling_rate = 1
  # A rule with a feedback condition matches a run after the evaluator has scored it.
  filter = "and(eq(is_root, true), and(eq(feedback_key, \"${each.value.key}\"), eq(feedback_score, 0)), ${local.qa_sample})"

  add_to_annotation_queue_id = each.value.entry.review_queue_id
}
