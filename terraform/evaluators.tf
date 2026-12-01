# Evaluators, bound centrally. The standard set scores every registered agent;
# an agent opts into type-specific ones from the library in its registration.
# Binding to the certification dataset means every experiment is scored
# whatever the agent's CI passes; binding to the projects means live traffic is too.

locals {
  sources = merge([
    for dir in ["standard", "library"] : {
      for f in fileset("${path.module}/../evaluators/${dir}", "*.py") :
      trimsuffix(f, ".py") => { dir = dir, code = file("${path.module}/../evaluators/${dir}/${f}") }
    }
  ]...)
  standard = [for name, source in local.sources : name if source.dir == "standard"]

  targets = { dataset = "dataset_id", staging = "staging_project_id", production = "production_project_id" }
  bindings = merge([
    for agent, entry in local.agents : {
      # A check that has no evaluator here gets its score from somewhere else, such as a Harbor verifier.
      for pair in setproduct(concat(local.standard, [for key in concat(entry.hard_fail, entry.soft_fail) : key if contains(keys(local.sources), key)]), keys(local.targets)) :
      "${agent}/${pair[0]}/${pair[1]}" => { agent = agent, evaluator = pair[0], target = pair[1], entry = entry }
    }
  ]...)
}

resource "langsmith_evaluator" "this" {
  for_each = merge(
    { for name, source in local.sources : name => { name = name, code = source.code, workspace_id = null } },
    [for workspace, id in local.other_workspaces : {
      for name, source in local.sources : "${workspace}/${name}" => { name = name, code = source.code, workspace_id = id }
    }]...
  )
  name           = each.value.name
  type           = "code"
  workspace_id   = each.value.workspace_id
  code_evaluator = { language = "python", code = each.value.code }
}

resource "langsmith_run_rule" "binding" {
  for_each      = local.bindings
  display_name  = "pantheon: ${each.value.evaluator} (${each.value.agent}, ${each.value.target})"
  evaluator_id  = langsmith_evaluator.this["${local.copy_prefix[each.value.agent]}${each.value.evaluator}"].id
  workspace_id  = local.workspace_id_of[each.value.agent]
  sampling_rate = 1
  filter        = "eq(is_root, true)"
  dataset_id    = each.value.target == "dataset" ? each.value.entry.dataset_id : null
  session_id    = each.value.target == "dataset" ? null : each.value.entry[local.targets[each.value.target]]
}
