"""When a certified build can go to Production. These tests use no network."""
from types import SimpleNamespace

import experiments
from release import APPROVED, AWAITING, DEPLOYED, certified_marks, decision


def build(name: str, **marks) -> SimpleNamespace:
    """A certified experiment with these release marks."""
    return SimpleNamespace(id=f"id-{name}", name=name, metadata={"certified": "true", **marks})


def test_a_tier_that_needs_approval_starts_as_awaiting_approval():
    assert certified_marks(needs_approval=True, commit="abc") == {"release": AWAITING, "release_commit": "abc"}


def test_a_tier_that_needs_no_approval_is_approved_by_policy():
    marks = certified_marks(needs_approval=False, commit="abc")
    assert (marks["release"], marks["approved_by"], marks["release_commit"]) == (APPROVED, "policy", "abc")
    assert marks["approved_at"]


def test_a_build_that_awaits_approval_is_not_deployed():
    assert not decision([build("new", release=AWAITING, release_commit="abc")])["deploy"]


def test_an_approved_build_is_deployed_at_its_commit():
    decided = decision([build("new", release=APPROVED, release_commit="abc", approved_by="a@example.com")])
    assert (decided["deploy"], decided["commit"], decided["experiment"]) == (True, "abc", "id-new")


def test_a_deployed_build_is_not_deployed_again():
    assert not decision([build("new", release=DEPLOYED, release_commit="abc")])["deploy"]


def test_a_newer_certified_build_replaces_an_older_approved_build():
    older = build("old", release=APPROVED, release_commit="abc")
    assert not decision([build("new", release=AWAITING, release_commit="def"), older])["deploy"]


def test_an_experiment_that_is_not_certified_does_not_hide_the_approved_build():
    blocked = SimpleNamespace(id="id-blocked", name="blocked", metadata={"gate": "blocked"})
    assert decision([blocked, build("old", release=APPROVED, release_commit="abc")])["commit"] == "abc"


def test_a_build_with_no_release_mark_is_not_deployed():
    assert not decision([build("before-releases")])["deploy"]
    assert decision([]) == {"deploy": False, "commit": None, "experiment": None, "why": "No build is certified."}


def test_a_mark_keeps_an_approval_that_arrived_while_the_gate_ran():
    """The gate read the experiment before a person approved it. The approval must stay."""
    approved = {"certified": "true", "release": APPROVED, "approved_by": "a@example.com"}
    written = {}
    client = SimpleNamespace(read_project=lambda project_id: SimpleNamespace(metadata=approved),
                             update_project=lambda project_id, metadata: written.update(metadata))
    stale = SimpleNamespace(id="id", metadata={"certified": "true", "release": AWAITING})
    experiments.mark(client, stale, {"gate": "passed"})
    assert written == {**approved, "gate": "passed"}
