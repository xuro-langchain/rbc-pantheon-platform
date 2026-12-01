# Trajectory evaluators. The provider's code evaluator scores one run, and has no setting for an evaluator that
# scores a whole thread. So a script makes these with the REST API, and Terraform runs it when a file in
# trajectory/ changes or when the registry changes.
variable "trajectory_dir" {
  description = "The folder with standard/ and library/ trajectory evaluators."
  type        = string
  default     = "../trajectory"
}

resource "terraform_data" "trajectory" {
  # The destroy step can read only this resource's own values, so it keeps what the script needs.
  input = { registry = abspath(var.registry_file), dir = abspath(var.trajectory_dir), prefix = var.name_prefix }
  triggers_replace = {
    registry = filesha256(var.registry_file)
    files    = sha256(join("", [for f in sort(fileset(var.trajectory_dir, "*/*.py")) : filesha256("${var.trajectory_dir}/${f}")]))
    names    = join(",", sort(fileset(var.trajectory_dir, "*/*.py")))
    prefix   = var.name_prefix
  }

  provisioner "local-exec" {
    command = "python3 ${path.module}/../scripts/ensure_trajectory_evaluators.py"
    environment = { REGISTRY_FILE = self.input.registry, TRAJECTORY_DIR = self.input.dir, NAME_PREFIX = self.input.prefix }
  }
}
