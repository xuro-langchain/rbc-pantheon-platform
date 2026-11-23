"""Which changes in an agent's repository move the fingerprint. These tests use a small git repository and no network."""
import pathlib
import subprocess

import pytest
import yaml

from fingerprint import PLATFORM, agent_inputs, fingerprint, fingerprint_at

POLICY = yaml.safe_load((PLATFORM / "policy/policy.yaml").read_text())
FILES = ["README.md", "docs/guide.md", "data/credit_policy.md", "src/x/AGENTS.md", "src/x/agent.py", "src/y/agent.py"]


def track(repo: pathlib.Path) -> None:
    """Add each file to the index. The fingerprint reads tracked files, and a file in the index is tracked."""
    subprocess.run(["git", "add", "."], cwd=repo, check=True)


@pytest.fixture
def repo(tmp_path):
    for path in FILES:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("first\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    track(tmp_path)
    return tmp_path


def moves(repo: pathlib.Path, path: str, **registration) -> bool:
    """Does a change to one file move the fingerprint of an agent with this registration?"""
    registered = {"harbor": [], **registration}
    before = fingerprint(repo, POLICY, registered)
    (repo / path).write_text("second\n")
    return fingerprint(repo, POLICY, registered) != before


@pytest.mark.parametrize("path", ["README.md", "docs/guide.md"])
def test_a_change_to_documentation_keeps_the_fingerprint(repo, path):
    assert not moves(repo, path)


@pytest.mark.parametrize("path", ["data/credit_policy.md", "src/x/AGENTS.md", "src/x/agent.py"])
def test_a_change_to_what_the_agent_reads_moves_the_fingerprint(repo, path):
    assert moves(repo, path)


def test_paths_names_the_only_files_that_count(repo):
    assert moves(repo, "src/x/agent.py", paths=["src/x/*"])
    assert not moves(repo, "src/y/agent.py", paths=["src/x/*"])
    assert not moves(repo, "data/credit_policy.md", paths=["src/x/*"])


def test_ignores_names_files_that_do_not_count(repo):
    assert not moves(repo, "src/x/agent.py", ignores=["src/x/*"])
    assert moves(repo, "src/y/agent.py", ignores=["src/x/*"])


def test_a_path_with_a_space_counts(repo):
    (repo / "data/credit policy.csv").write_text("first\n")
    track(repo)
    assert "data/credit policy.csv" in agent_inputs(repo, POLICY, {"harbor": []})


def test_a_folder_that_is_not_a_git_repository_stops_the_gate(tmp_path):
    with pytest.raises(subprocess.CalledProcessError):
        fingerprint(tmp_path, POLICY, {"harbor": []})


def test_the_fingerprint_at_an_earlier_commit(repo):
    """The gate skips an agent when a change cannot affect it. It compares with the fingerprint at the base commit."""
    commit = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-q", "-m"]
    subprocess.run([*commit, "first"], cwd=repo, check=True)
    registered = {"harbor": [], "paths": ["src/x/*"]}
    at_first = fingerprint(repo, POLICY, registered)

    (repo / "src/y/agent.py").write_text("second\n")   # The other agent's file.
    assert fingerprint_at(repo, "HEAD", POLICY, registered) == fingerprint(repo, POLICY, registered) == at_first

    (repo / "src/x/agent.py").write_text("second\n")
    assert fingerprint_at(repo, "HEAD", POLICY, registered) == at_first != fingerprint(repo, POLICY, registered)
    assert fingerprint_at(repo, "no-such-commit", POLICY, registered) is None
