"""The platform's evaluators and the policy agree. These tests use no network."""
import importlib.util

import pytest
import yaml

from fingerprint import PLATFORM

POLICY = yaml.safe_load((PLATFORM / "policy/policy.yaml").read_text())
BOUND = sorted(path for folder in ("standard", "library") for path in (PLATFORM / "evaluators" / folder).glob("*.py"))


def test_the_policy_and_the_standard_evaluators_have_the_same_keys():
    """Terraform binds each file in evaluators/standard to every agent, and the gate requires each key in the policy."""
    files = sorted(path.stem for path in (PLATFORM / "evaluators/standard").glob("*.py"))
    assert sorted(POLICY["hard_fail"] + POLICY["soft_fail"]) == files


@pytest.mark.parametrize("path", BOUND, ids=lambda path: path.stem)
def test_a_run_with_no_outputs_fails(path):
    """A run that stopped with an error has no outputs. Its score has the name of the file, and it is a fail."""
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for outputs in (None, {}):
        assert module.perform_eval({"inputs": {}, "outputs": outputs}) == {path.stem: False}
