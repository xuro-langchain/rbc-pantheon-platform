# The people who own a rubric make an LLM judge in the LangSmith UI, on the
# staging project, and align it there. The platform then binds the judge, by its
# evaluator ID, to the certification dataset and to production. It does this for
# each agent that lists the judge's feedback key under soft_fail.

# The variable `judges` gives the evaluator ID for each feedback key (variables.tf).

locals {
  judge_bindings = merge([
    for agent, entry in local.agents : {
      for pair in setproduct([for key in entry.soft_fail : key if contains(keys(var.judges), key)], ["dataset", "production"]) :
      "${agent}/${pair[0]}/${pair[1]}" => { agent = agent, judge = pair[0], target = pair[1], entry = entry }
    }
  ]...)
}

resource "langsmith_run_rule" "judge" {
  for_each     = local.judge_bindings
  display_name = "pantheon: ${each.value.judge} (${each.value.agent}, ${each.value.target})"
  evaluator_id = var.judges[each.value.judge]
  # A judge costs model calls. It scores each certification run. In production it scores the
  # quality-assurance sample, which is also what reviewers can read (review.tf).
  sampling_rate = 1
  filter        = each.value.target == "production" ? "and(eq(is_root, true), ${local.qa_sample})" : "eq(is_root, true)"
  dataset_id    = each.value.target == "dataset" ? each.value.entry.dataset_id : null
  session_id    = each.value.target == "dataset" ? null : each.value.entry[local.targets[each.value.target]]
}
