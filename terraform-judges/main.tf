# LLM judges, as code. See judges/README.md.
#
#   judges/standard/<key>.json        Every registered agent gets this judge.
#   judges/library/<key>.json         An agent gets this judge if its registration lists <key> under hard_fail or soft_fail.
#   judges/forks/<agent>/<key>.json   Replaces the judge <key> for that one agent.
#
# This is its own Terraform root with its own state. It reads registry.lock.json and creates nothing else,
# so it can be applied or destroyed without touching the platform's main configuration in terraform/.
terraform {
  required_providers {
    langsmith = { source = "langchain-ai/langsmith", version = "~> 0.0.20" }
    external  = { source = "hashicorp/external", version = "~> 2.3" }
  }
}

# Credentials come from LANGSMITH_API_KEY and LANGSMITH_WORKSPACE_ID.
provider "langsmith" {}

variable "registry_file" {
  description = "The registry of agents: for each agent, the IDs of its dataset and of its Staging and Production projects."
  type        = string
  default     = "../registry.lock.json"
}

variable "judges_dir" {
  description = "The folder with standard/ and forks/."
  type        = string
  default     = "../judges"
}

variable "judge_model_provider" {
  description = "The provider of the judge model: anthropic or openai."
  type        = string
  default     = "anthropic"
}

variable "judge_model_name" {
  description = "The name of the judge model."
  type        = string
  default     = "claude-sonnet-5-5"
}

variable "judge_model_base_url" {
  description = "The endpoint for the judge model. Leave it empty for the provider's own endpoint. Set it for the LLM Gateway or another proxy."
  type        = string
  default     = ""
}

variable "name_prefix" {
  description = "A prefix for each rule's name, so that the rules of this configuration are easy to find."
  type        = string
  default     = "baseline"
}

locals {
  agents   = jsondecode(file(var.registry_file))
  standard = { for f in fileset("${var.judges_dir}/standard", "*.json") : trimsuffix(f, ".json") => jsondecode(file("${var.judges_dir}/standard/${f}")) }
  library  = { for f in fileset("${var.judges_dir}/library", "*.json") : trimsuffix(f, ".json") => jsondecode(file("${var.judges_dir}/library/${f}")) }
  forks    = { for f in fileset("${var.judges_dir}/forks", "*/*.json") : trimsuffix(f, ".json") => jsondecode(file("${var.judges_dir}/forks/${f}")) }

  # The judge model reads its key from a workspace secret with the provider's standard name.
  key_name = "${upper(var.judge_model_provider)}_API_KEY"
  endpoint = var.judge_model_base_url == "" ? {} : { (var.judge_model_provider == "anthropic" ? "anthropic_api_url" : "openai_api_base") = var.judge_model_base_url }
  model = jsondecode(var.judge_model_provider == "anthropic" ? jsonencode({
    lc = 1, type = "constructor", name = "ChatAnthropic", id = ["langchain", "chat_models", "anthropic", "ChatAnthropic"]
    kwargs = merge({ model = var.judge_model_name, anthropic_api_key = { lc = 1, type = "secret", id = [local.key_name] } }, local.endpoint)
    }) : jsonencode({
    lc = 1, type = "constructor", name = "ChatOpenAI", id = ["langchain", "chat_models", "openai", "ChatOpenAI"]
    kwargs = merge({ model_name = var.judge_model_name, openai_api_key = { lc = 1, type = "secret", id = [local.key_name] } }, local.endpoint)
  }))

  # A judge on Staging or Production scores live traffic. A judge on the dataset scores each experiment, so the gate reads it.
  targets = { staging = "staging_project_id", production = "production_project_id", dataset = "dataset_id" }

  # Each distinct judge: the standard ones, and each agent's fork. A fork is its own evaluator with its own prompt.
  judges = merge(
    { for key, judge in local.standard : key => { key = key, judge = judge, file = "${var.judges_dir}/standard/${key}.json", fork_of = null } },
    { for key, judge in local.library : key => { key = key, judge = judge, file = "${var.judges_dir}/library/${key}.json", fork_of = null } },
    { for name, judge in local.forks : name => { key = basename(name), judge = judge, file = "${var.judges_dir}/forks/${name}.json", fork_of = dirname(name) } },
  )

  # The judges that apply to each agent: the standard set, and the library judges that its registration lists.
  wanted = { for agent, entry in local.agents : agent => distinct(concat(
    keys(local.standard),
    [for key in concat(lookup(entry, "hard_fail", []), lookup(entry, "soft_fail", [])) : key if contains(keys(local.library), key)],
  )) }

  # One rule for each agent, judge and target. An agent with a fork of a judge gets the fork, and not the shared one.
  bindings = merge([
    for agent, entry in local.agents : merge([
      for key in local.wanted[agent] : {
        for target in lookup(local.judges[contains(keys(local.forks), "${agent}/${key}") ? "${agent}/${key}" : key].judge, "targets", ["staging", "production"]) :
        "${agent}/${key}/${target}" => {
          agent = agent, key = key, target = target, id = entry[local.targets[target]]
          judge = contains(keys(local.forks), "${agent}/${key}") ? "${agent}/${key}" : key
        }
      }
    ]...)
  ]...)
}

# The provider has no resource for a prompt, so a script pushes each judge's prompt to the prompt hub and returns the
# commit. It pushes only when the file differs from the hub, and the evaluator below is pinned to that commit.
data "external" "prompt" {
  for_each = local.judges
  program  = ["python3", "${path.module}/../scripts/push_judge_prompt.py"]
  query = {
    handle = replace(lower("${var.name_prefix}-judge-${each.key}"), "/[^a-z0-9-]/", "-")
    key    = each.value.key
    file   = each.value.file
    model  = jsonencode(local.model)
  }
}

# One evaluator for each judge. It is a workspace-level resource, so one evaluator serves every agent that uses it.
resource "langsmith_evaluator" "judge" {
  for_each = local.judges
  name     = each.value.fork_of == null ? "${var.name_prefix}: ${each.value.key}" : "${var.name_prefix}: ${each.value.key} (fork for ${each.value.fork_of})"
  type     = "llm"
  llm_evaluator = {
    prompt_repo_handle    = data.external.prompt[each.key].query.handle
    commit_hash_or_tag    = data.external.prompt[each.key].result.commit
    variable_mapping_json = jsonencode(each.value.judge.variable_mapping)
  }
  # Provider 0.0.20 returns use_corrections_dataset as null when the evaluator is created and as false afterwards.
  # Without this, the first apply fails if it is set, and every later plan shows a change if it is not.
  lifecycle {
    ignore_changes = [llm_evaluator.use_corrections_dataset]
  }
}

resource "langsmith_run_rule" "judge" {
  for_each      = local.bindings
  display_name  = "${var.name_prefix}: ${each.value.key} (${each.value.agent}, ${each.value.target})"
  evaluator_id  = langsmith_evaluator.judge[each.value.judge].id
  session_id    = each.value.target == "dataset" ? null : each.value.id
  dataset_id    = each.value.target == "dataset" ? each.value.id : null
  sampling_rate = lookup(local.judges[each.value.judge].judge, "sampling_rate", 1)
  filter        = each.value.target == "dataset" ? null : "eq(is_root, true)"
  # Alignment needs a queue and a reference dataset. LangSmith makes both when the rule is created.
  create_alignment_queue = each.value.target == "staging" && lookup(local.judges[each.value.judge].judge, "alignment", false)
}

output "judges" {
  description = "Each evaluator, the prompt commit it is pinned to, and the agents and targets it scores."
  value = { for name, evaluator in langsmith_evaluator.judge : name => {
    evaluator = evaluator.id
    commit    = substr(data.external.prompt[name].result.commit, 0, 8)
    scores    = sort([for binding, b in local.bindings : "${b.agent}/${b.target}" if b.judge == name])
  } }
}
