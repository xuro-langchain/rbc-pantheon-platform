# LLM judges as code

The platform team keeps its LLM judges here, and Terraform applies them to every registered agent. It is the same
arrangement as the code evaluators in `evaluators/`: a judge is a file, a change to a judge is a pull request, and an
agent gets its judges when it is registered.

```
judges/
├── standard/<key>.json        every registered agent gets this judge
├── library/<key>.json         an agent gets this judge if its registration lists <key> under hard_fail or soft_fail
└── forks/<agent>/<key>.json   replaces the judge <key> for that one agent
```

## A judge file

```json
{
  "description": "Whether the agent's answer does what the request asked for.",
  "prompt": [["system", "You review the work of an AI agent at a bank."], ["human", "... {{request}} ... {{answer}} ..."]],
  "schema": {"type": "object", "required": ["comment", "answers_the_request"], "properties": {"...": {}}},
  "variable_mapping": {"request": "input", "answer": "output"},
  "targets": ["staging", "production"],
  "alignment": true
}
```

- `prompt` uses mustache variables. `variable_mapping` says which part of a run each variable reads.
- `schema` must have a field named after the file. That field is the score, and its name is the feedback key.
- `targets` is any of `staging`, `production` and `dataset`. A judge on the dataset scores each experiment, so the gate can read it.
- `alignment` makes an alignment queue for the judge on Staging.

## Apply

```bash
cd terraform-judges
terraform init
terraform apply
```

It reads `LANGSMITH_API_KEY` and `LANGSMITH_WORKSPACE_ID`, and `LANGSMITH_ENDPOINT` for a self-hosted instance. The
judge model's key is the workspace secret with the provider's standard name, such as `ANTHROPIC_API_KEY`. Set
`judge_model_base_url` if the judges call the model through the LLM Gateway or another proxy.

This is its own Terraform root with its own state. It reads `registry.lock.json` and creates only judges and their
rules, so it can be applied or destroyed without changing anything that `terraform/` manages.

## How it works

- **One evaluator, many agents.** Each judge is one workspace-level evaluator. Each agent that uses it has a rule that
  attaches the evaluator to its Staging project, its Production project or its dataset.
- **A pinned prompt.** The Terraform provider has no resource for a prompt. `scripts/push_judge_prompt.py` pushes each
  judge's prompt to the prompt hub and returns the commit, and the evaluator is pinned to that commit. The file is
  the source: if the prompt in the hub differs from the file, the next apply pushes the file again and moves the
  evaluator to that commit.
- **A fork is its own evaluator.** A file in `forks/<agent>/` makes a second evaluator with its own prompt, and that
  agent's rules use it in place of the shared one.

## Trajectory evaluators

A trajectory evaluator scores a whole thread: each message, tool call and tool result. They are in `trajectory/`,
next to this folder, and the same `terraform apply` creates them.

```
trajectory/
├── standard/<key>.py   every registered agent gets it
└── library/<key>.py    an agent gets it if its registration lists <key> under hard_fail or soft_fail
```

Each file has a function `evaluate(ctx)` that returns `{<key>: score}`. The Terraform provider's code evaluator scores
one run and has no setting for a thread, so `scripts/ensure_trajectory_evaluators.py` creates these with the REST API.
Terraform runs it when a file in `trajectory/` or the registry changes. `terraform destroy` does not remove them. To
remove them: `python3 scripts/ensure_trajectory_evaluators.py --remove`, with `NAME_PREFIX` set to the prefix in use.

## Decision model evaluators

A decision model evaluator asks a decision model typed questions about a run, and each answer is its own feedback
key. They are in `decision-models/`, next to this folder, and the same `terraform apply` creates them.

```
decision-models/
├── standard/<name>.json   every registered agent gets it
└── library/<name>.json    an agent gets it if its registration lists one of its questions under hard_fail or soft_fail
```

```json
{
  "prompt": [["human", "Request to the agent:\n{{request}}\nThe agent's answer:\n{{answer}}"]],
  "variable_mapping": {"request": "input", "answer": "output"},
  "questions": {
    "answer_is_complete": {"type": "noul", "instructions": "Does the answer finish the task in the request?"},
    "request_type": {"type": "choice", "instructions": "What kind of request is this?", "options": ["question", "task", "other"]}
  },
  "targets": ["staging", "production"]
}
```

- A question's type is `noul` (yes or no, scored 0 to 1), `choice` (one of the options) or `score` (one of the `levels`).
- `targets` is any of `staging`, `production` and `dataset`.
- The model comes from the variables `decision_model_provider` (`openai_decisions`, `typesafe` or
  `typesafe_compatible`), `decision_model_name` and `decision_model_base_url`. The model's key is the workspace
  secret `OPENAI_API_KEY` or `TYPESAFE_API_KEY`. Set `decision_model_base_url` for a compatible endpoint, such as a
  self-hosted model.

The Terraform provider has no resource for these, so `scripts/ensure_decision_model_evaluators.py` creates them with
the REST API. Terraform runs it when a file in `decision-models/`, the registry or a model variable changes. A rule's
name ends with a hash of its settings, and a rule whose settings changed is deleted and created again.
`terraform destroy` does not remove them. To remove them:
`python3 scripts/ensure_decision_model_evaluators.py --remove`, with `NAME_PREFIX` set to the prefix in use.

## What is here

- `standard/answers_the_request.json`: a judge for any agent. Every registered agent gets it.
- `library/plain_language.json`: a judge for credit memos. An agent gets it when its registration lists `plain_language`.
- `forks/`: empty, with a note on how to fork a judge for one agent.
- `../trajectory/standard/tool_calls.py`: a trajectory evaluator that counts the tool calls in a thread.
- `../decision-models/standard/request_check.json`: a decision model evaluator with two questions, for any agent.

## Limits

- Tested with provider version 0.0.20 against LangSmith Cloud. Not tested on a self-hosted instance.
- A judge scores the runs that arrive after its rule is created.
- `terraform plan` runs the push script, so a plan after a change to a judge's file makes a commit in the prompt hub.
  The evaluator moves to it only on apply.
- Decision model evaluators have been created, replaced and removed through Terraform, and have not scored a run yet.
  The test workspace had no `OPENAI_API_KEY` or `TYPESAFE_API_KEY` secret.
- LangSmith does not offer decision model evaluators on BYOC.
