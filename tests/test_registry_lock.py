"""The committed lock agrees with the registrations in agents/. This test uses no network."""
import json

import yaml

from fingerprint import PLATFORM
from register import normalised

IDS = {"staging_project_id", "production_project_id", "dataset_id", "review_queue_id"}


def test_each_lock_entry_is_its_normalised_registration():
    lock = json.loads((PLATFORM / "registry.lock.json").read_text())
    registered = {}
    for path in (PLATFORM / "agents").glob("*.yaml"):
        agent = normalised(yaml.safe_load(path.read_text()))
        registered[agent["name"]] = agent
    without_ids = {name: {key: value for key, value in entry.items() if key not in IDS} for name, entry in lock.items()}
    assert without_ids == registered
    assert all(IDS <= entry.keys() for entry in lock.values())
