# LLM judges that the platform team keeps as files. See judges/README.md.
#
#   judges/standard/<key>.json        Every registered agent gets this judge.
#   judges/library/<key>.json         An agent gets this judge if its registration lists <key> under hard_fail or soft_fail.
#   judges/forks/<agent>/<key>.json   Replaces the judge <key> for that one agent.
#
# A judge that a team makes and aligns in the LangSmith UI is bound by its ID instead (the variable `judges`).

locals {
  judges_dir      = "${path.module}/../judges"
  judges_standard = { for f in fileset("${local.judges_dir}/standard", "*.json") : trimsuffix(f, ".json") => jsondecode(file("${local.judges_dir}/standard/${f}")) }
  judges_library  = { for f in fileset("${local.judges_dir}/library", "*.json") : trimsuffix(f, ".json") => jsondecode(file("${local.judges_dir}/library/${f}")) }
  judges_forks    = { for f in fileset("${local.judges_dir}/forks", "*/*.json") : trimsuffix(f, ".json") => jsondecode(file("${local.judges_dir}/forks/${f}")) }
  judge_file_model = jsondecode(var.judge_model_provider == "anthropic" ? jsonencode({
    lc = 1, type = "constructor", name = "ChatAnthropic", id = ["langchain", "chat_models", "anthropic", "ChatAnthropic"]
    kwargs = merge({ model = var.judge_model_name, anthropic_api_key = { lc = 1, type = "secret", id = [local.judge_model_key_name] } },
    var.judge_model_base_url == "" ? {} : { anthropic_api_url = var.judge_model_base_url })
    }) : jsonencode({
    lc = 1, type = "constructor", name = "ChatOpenAI", id = ["langchain", "chat_models", "openai", "ChatOpenAI"]
    kwargs = merge({ model_name = var.judge_model_name, openai_api_key = { lc = 1, type = "secret", id = [local.judge_model_key_name] } },
    var.judge_model_base_url == "" ? {} : { openai_api_base = var.judge_model_base_url })
  }))

  # The judges that apply to each agent: the standard set, and the library judges that its registration lists.
  judges_wanted = { for agent, entry in local.agents : agent => distinct(concat(
    keys(local.judges_standard),
    [for key in concat(entry.hard_fail, entry.soft_fail) : key if contains(keys(local.judges_library), key)],
  )) }
  # A fork applies only to an agent that has the judge it replaces.
  judge_of = merge([for agent, keys in local.judges_wanted : {
    for key in keys : "${agent}/${key}" => contains(keys(local.judges_forks), "${agent}/${key}") ? "${agent}/${key}" : key
  }]...)

  judge_sources = merge(
    { for key, judge in local.judges_standard : key => { key = key, judge = judge, file = "${local.judges_dir}/standard/${key}.json", fork_of = null } },
    { for key, judge in local.judges_library : key => { key = key, judge = judge, file = "${local.judges_dir}/library/${key}.json", fork_of = null } },
    { for name, judge in local.judges_forks : name => { key = basename(name), judge = judge, file = "${local.judges_dir}/forks/${name}.json", fork_of = dirname(name) } },
  )

  # Each judge that at least one agent uses, in each workspace where an agent uses it. A fork is its own evaluator
  # with its own prompt. The copy in the home workspace keeps the judge's plain name.
  judge_files = merge([for agent, keys in local.judges_wanted : {
    for key in keys : "${local.copy_prefix[agent]}${local.judge_of["${agent}/${key}"]}" => merge(
      local.judge_sources[local.judge_of["${agent}/${key}"]], { workspace_id = local.workspace_id_of[agent] }
    )...
  }]...)

  # One rule for each agent, judge and target. A judge on the dataset scores each experiment, so the gate can read it.
  judge_file_bindings = merge([
    for agent, entry in local.agents : merge([
      for key in local.judges_wanted[agent] : {
        for target in lookup(local.judge_sources[local.judge_of["${agent}/${key}"]].judge, "targets", ["staging", "production"]) :
        "${agent}/${key}/${target}" => { agent = agent, key = key, target = target, entry = entry,
        judge = "${local.copy_prefix[agent]}${local.judge_of["${agent}/${key}"]}" }
      }
    ]...)
  ]...)
}

# The provider has no resource for a prompt, so a script pushes each judge's prompt to the prompt hub and returns the
# commit. It pushes only when the file differs from the hub, and the evaluator below is pinned to that commit.
data "external" "judge_prompt" {
  for_each = { for name, copies in local.judge_files : name => copies[0] }
  program  = ["python3", "${path.module}/../scripts/push_judge_prompt.py"]
  query = {
    handle = replace(lower("pantheon-judge-${each.value.fork_of == null ? "" : "${each.value.fork_of}-"}${each.value.key}"), "/[^a-z0-9-]/", "-")
    key    = each.value.key
    file   = each.value.file
    model  = jsonencode(local.judge_file_model)
    # Empty means the home workspace, which the script reads from LANGSMITH_WORKSPACE_ID.
    workspace_id = coalesce(each.value.workspace_id, "-")
  }
}

# One evaluator for each judge. It is a workspace-level resource, so one evaluator serves every agent that uses it.
resource "langsmith_evaluator" "judge_file" {
  for_each     = { for name, copies in local.judge_files : name => copies[0] }
  workspace_id = each.value.workspace_id
  name         = each.value.fork_of == null ? "pantheon judge: ${each.value.key}" : "pantheon judge: ${each.value.key} (fork for ${each.value.fork_of})"
  type         = "llm"
  llm_evaluator = {
    prompt_repo_handle    = data.external.judge_prompt[each.key].query.handle
    commit_hash_or_tag    = data.external.judge_prompt[each.key].result.commit
    variable_mapping_json = jsonencode(each.value.judge.variable_mapping)
  }
  # Provider 0.0.20 returns use_corrections_dataset as null when the evaluator is created and as false afterwards.
  # Without this, the first apply fails if it is set, and every later plan shows a change if it is not.
  lifecycle {
    ignore_changes = [llm_evaluator.use_corrections_dataset]
  }
}

resource "langsmith_run_rule" "judge_file" {
  for_each      = local.judge_file_bindings
  display_name  = "pantheon judge: ${each.value.key} (${each.value.agent}, ${each.value.target})"
  evaluator_id  = langsmith_evaluator.judge_file[each.value.judge].id
  dataset_id    = each.value.target == "dataset" ? each.value.entry.dataset_id : null
  session_id    = each.value.target == "dataset" ? null : each.value.entry[local.targets[each.value.target]]
  workspace_id  = local.workspace_id_of[each.value.agent]
  sampling_rate = lookup(local.judge_files[each.value.judge][0].judge, "sampling_rate", 1)
  # Each trace is scored once, on a project and on a dataset. With no filter, a judge also scores every model call
  # and tool call inside the trace.
  filter = "eq(is_root, true)"
  # Alignment needs a queue and a reference dataset. LangSmith makes both when the rule is created.
  create_alignment_queue = each.value.target == "staging" && lookup(local.judge_files[each.value.judge][0].judge, "alignment", false)
}
