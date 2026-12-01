# Trajectory evaluators. The provider's code evaluator scores one run, and it has no setting for an evaluator that
# scores a whole thread. So a script makes these with the REST API.
# Terraform runs it when a file in trajectory/ changes or when the registry changes, and it runs the script
# with --remove when the last file is deleted and on `terraform destroy`.

locals {
  trajectory_dir   = "${path.module}/../trajectory"
  trajectory_files = sort(fileset(local.trajectory_dir, "*/*.py"))
}

resource "terraform_data" "trajectory" {
  count = length(local.trajectory_files) > 0 ? 1 : 0
  # The destroy step can read only this resource's own values, so it keeps what the script needs.
  input = {
    script     = abspath("${path.module}/../scripts/ensure_trajectory_evaluators.py")
    registry   = abspath("${path.module}/../registry.lock.json")
    workspaces = jsonencode(local.other_workspaces)
    dir        = abspath(local.trajectory_dir)
  }
  triggers_replace = {
    registry = filesha256("${path.module}/../registry.lock.json")
    files    = sha256(join("", [for f in local.trajectory_files : filesha256("${local.trajectory_dir}/${f}")]))
    names    = join(",", local.trajectory_files)
  }

  provisioner "local-exec" {
    command     = "python3 ${self.input.script}"
    environment = { REGISTRY_FILE = self.input.registry, TRAJECTORY_DIR = self.input.dir, WORKSPACES = self.input.workspaces }
  }
  provisioner "local-exec" {
    when       = destroy
    on_failure = continue
    # A resource from before workspaces.yaml has no list of workspaces in its values.
    command     = "python3 ${self.input.script} --remove"
    environment = { REGISTRY_FILE = self.input.registry, TRAJECTORY_DIR = self.input.dir, WORKSPACES = lookup(self.input, "workspaces", "{}") }
  }
}
