# Decision model evaluators. The provider has no resource for them, so a script makes them with the REST API, and
# Terraform runs it when a file in decision-models/ changes or when the registry changes.
variable "decision_models_dir" {
  description = "The folder with standard/ and library/ decision model evaluators."
  type        = string
  default     = "../decision-models"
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

locals {
  decision_model_files = sort(fileset(var.decision_models_dir, "*/*.json"))
}

resource "terraform_data" "decision_models" {
  count = length(local.decision_model_files) > 0 ? 1 : 0
  input = {
    registry = abspath(var.registry_file), dir = abspath(var.decision_models_dir), prefix = var.name_prefix
    provider = var.decision_model_provider, model = var.decision_model_name, base_url = var.decision_model_base_url
  }
  triggers_replace = {
    registry = filesha256(var.registry_file)
    files    = sha256(join("", [for f in local.decision_model_files : filesha256("${var.decision_models_dir}/${f}")]))
    names    = join(",", local.decision_model_files)
    settings = join(",", [var.name_prefix, var.decision_model_provider, var.decision_model_name, var.decision_model_base_url])
  }

  provisioner "local-exec" {
    command = "python3 ${path.module}/../scripts/ensure_decision_model_evaluators.py"
    environment = {
      REGISTRY_FILE = self.input.registry, DECISION_MODELS_DIR = self.input.dir, NAME_PREFIX = self.input.prefix
      DECISION_MODEL_PROVIDER = self.input.provider, DECISION_MODEL_NAME = self.input.model, DECISION_MODEL_BASE_URL = self.input.base_url
    }
  }
}
