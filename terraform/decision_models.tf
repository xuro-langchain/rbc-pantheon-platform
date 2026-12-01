# Decision model evaluators. The provider has no resource for them, so a script makes them with the REST API.
# Terraform runs it when a file in decision-models/ or a model setting changes or when the registry changes, and it runs the script
# with --remove when the last file is deleted and on `terraform destroy`.

locals {
  decision_model_dir   = "${path.module}/../decision-models"
  decision_model_files = sort(fileset(local.decision_model_dir, "*/*.json"))
}

variable "decision_model_provider" {
  description = "openai_decisions, typesafe or typesafe_compatible. The workspace needs the secret OPENAI_API_KEY or TYPESAFE_API_KEY."
  type        = string
  default     = "openai_decisions"
}

variable "decision_model_name" {
  description = "The decision model. Empty uses the provider's default."
  type        = string
  default     = ""
}

variable "decision_model_base_url" {
  description = "A compatible endpoint to call in place of the provider, such as a self-hosted model. Empty calls the provider."
  type        = string
  default     = ""
}

resource "terraform_data" "decision_model" {
  count = length(local.decision_model_files) > 0 ? 1 : 0
  # The destroy step can read only this resource's own values, so it keeps what the script needs.
  input = {
    script     = abspath("${path.module}/../scripts/ensure_decision_model_evaluators.py")
    registry   = abspath("${path.module}/../registry.lock.json")
    workspaces = jsonencode(local.other_workspaces)
    dir        = abspath(local.decision_model_dir)
    provider   = var.decision_model_provider
    model      = var.decision_model_name
    base_url   = var.decision_model_base_url
  }
  triggers_replace = {
    registry = filesha256("${path.module}/../registry.lock.json")
    files    = sha256(join("", [for f in local.decision_model_files : filesha256("${local.decision_model_dir}/${f}")]))
    names    = join(",", local.decision_model_files)
    settings = join(",", [var.decision_model_provider, var.decision_model_name, var.decision_model_base_url])
  }

  provisioner "local-exec" {
    command     = "python3 ${self.input.script}"
    environment = { REGISTRY_FILE = self.input.registry, DECISION_MODELS_DIR = self.input.dir, WORKSPACES = self.input.workspaces, DECISION_MODEL_PROVIDER = self.input.provider, DECISION_MODEL_NAME = self.input.model, DECISION_MODEL_BASE_URL = self.input.base_url }
  }
  provisioner "local-exec" {
    when       = destroy
    on_failure = continue
    # A resource from before workspaces.yaml has no list of workspaces in its values.
    command     = "python3 ${self.input.script} --remove"
    environment = { REGISTRY_FILE = self.input.registry, DECISION_MODELS_DIR = self.input.dir, WORKSPACES = lookup(self.input, "workspaces", "{}") }
  }
}
