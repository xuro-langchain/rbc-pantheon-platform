# Datasets that the platform keeps as files

A dataset here is the platform team's. Each line of `<name>.jsonl` is one example:

```json
{"inputs": {"request": "..."}, "outputs": {"memo": "..."}, "metadata": {"case": "..."}}
```

An agent certifies on it when its registration names it and gives the version:

```yaml
dataset: shared-probes
dataset_tag: probes-2026-12
```

`register.py` makes the dataset in the agent's workspace, makes its examples the same as the file's lines, and puts the
tag on that version. Agents in different workspaces can name the same file, and each workspace gets its own copy,
because a LangSmith dataset belongs to one workspace. A change to the file is a pull request, and the gate runs each
agent that uses the dataset again.

An agent's request format has to fit the examples, so a shared dataset suits agents that take the same kind of request.
An agent without `dataset` in its registration keeps its own dataset, `<agent>-certification`.
