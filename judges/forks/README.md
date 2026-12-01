# Forks

A file here replaces a judge for one agent: `forks/<agent>/<key>.json`, where `<agent>` is the agent's name in the
registry and `<key>` is the name of a judge in `standard/` or `library/`. Copy the judge's file, change its prompt,
and apply. The agent's rules move to the fork, which is its own evaluator with its own prompt. The other agents keep
the shared judge.
