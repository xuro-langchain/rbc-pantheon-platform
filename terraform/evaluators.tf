# Standard evaluators, bound to every registered agent. Binding to the dataset
# means every certification experiment is scored by them whatever the agent
# repo's CI passes; binding to the projects means live traffic is too.

resource "langsmith_evaluator" "standard" {
  for_each       = local.standard
  name           = each.key
  type           = "code"
  code_evaluator = { language = "python", code = each.value }
}

locals {
  bindings = merge([
    for agent, ids in local.agents : {
      for pair in setproduct(keys(local.standard), ["dataset", "precert", "production"]) :
      "${agent}/${pair[0]}/${pair[1]}" => { agent = agent, evaluator = pair[0], target = pair[1], ids = ids }
    }
  ]...)
}

resource "langsmith_run_rule" "standard" {
  for_each      = local.bindings
  display_name  = "pantheon: ${each.value.evaluator} (${each.value.agent}, ${each.value.target})"
  evaluator_id  = langsmith_evaluator.standard[each.value.evaluator].id
  sampling_rate = 1
  filter        = "eq(is_root, true)"
  dataset_id    = each.value.target == "dataset" ? each.value.ids.dataset_id : null
  session_id = (each.value.target == "precert" ? each.value.ids.precert_project_id :
  each.value.target == "production" ? each.value.ids.production_project_id : null)
}
