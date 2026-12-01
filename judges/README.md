# LLM judges, trajectory evaluators and decision model evaluators as code

The platform team keeps these evaluators as files, and `terraform apply` in [`terraform/`](../terraform/) applies them to
registered agents. It is the same arrangement as the code evaluators in [`evaluators/`](../evaluators/): an evaluator is
a file, a change to it is a pull request, and an agent gets its evaluators when it is registered.

Each kind has a `standard/` folder and a `library/` folder:

- A file in `standard/` applies to every registered agent.
- A file in `library/` applies to an agent whose registration lists its feedback key under `hard_fail` or `soft_fail`.

The `standard/` folders are empty, so a new setup creates none of these evaluators. Each `library/` folder has one
example. To try one, move it to `standard/`, or add its key to an agent's file in `agents/` and register the agent.

A judge that a team makes and aligns in the LangSmith UI is a different case. The platform binds that judge by its
evaluator ID, with the Terraform variable `judges`.

## LLM judges

```
judges/
├── standard/<key>.json        every registered agent gets this judge
├── library/<key>.json         an agent gets this judge if its registration lists <key>
└── forks/<agent>/<key>.json   replaces the judge <key> for that one agent
```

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

How Terraform applies a judge ([`terraform/judges_as_code.tf`](../terraform/judges_as_code.tf)):

- **One evaluator, many agents.** Each judge is one workspace-level evaluator. Each agent that uses it has a rule that
  attaches the evaluator to its Staging project, its Production project or its dataset.
- **A pinned prompt.** The Terraform provider has no resource for a prompt. `scripts/push_judge_prompt.py` pushes each
  judge's prompt to the prompt hub and returns the commit, and the evaluator is pinned to that commit. The file is
  the source: if the prompt in the hub differs from the file, the next apply pushes the file again and moves the
  evaluator to that commit.
- **A fork is its own evaluator.** A file in `forks/<agent>/` makes a second evaluator with its own prompt, and that
  agent's rules use it in place of the shared one.
- **The model.** The judges use the model in [`terraform/models.tf`](../terraform/models.tf) and its workspace secret.

## Trajectory evaluators

A trajectory evaluator scores a whole thread: each message, tool call and tool result.

```
trajectory/
├── standard/<key>.py   every registered agent gets it
└── library/<key>.py    an agent gets it if its registration lists <key>
```

Each file has a function `evaluate(ctx)` that returns `{<key>: score}`. The Terraform provider's code evaluator scores
one run and has no setting for a thread, so `scripts/ensure_trajectory_evaluators.py` creates these with the REST API.
Terraform runs it when a file in `trajectory/` or the registry changes. A score appears after the thread has been idle
for the environment's idle time, which is 10 minutes by default.

## Decision model evaluators

A decision model evaluator asks a decision model typed questions about a run, and each answer is its own feedback key.

```
decision-models/
├── standard/<name>.json   every registered agent gets it
└── library/<name>.json    an agent gets it if its registration lists one of its questions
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
  secret `OPENAI_API_KEY` or `TYPESAFE_API_KEY`, which you add in LangSmith. Set `decision_model_base_url` for a
  compatible endpoint, such as a self-hosted model.

The Terraform provider has no resource for these, so `scripts/ensure_decision_model_evaluators.py` creates them with
the REST API. Terraform runs it when a file in `decision-models/`, the registry or a model variable changes. A rule's
name ends with a hash of its settings, and a rule whose settings changed is deleted and created again.

## The examples

- `judges/library/answers_the_request.json`: a judge for any agent.
- `judges/library/plain_language.json`: a judge for credit memos.
- `trajectory/library/tool_calls.py`: counts the tool calls in a thread.
- `decision-models/library/request_check.json`: two questions for any agent, `answer_is_complete` and `request_type`.

## Limits

- Tested with provider version 0.0.20 against LangSmith Cloud. Not tested on a self-hosted instance.
- An evaluator scores the runs that arrive after its rule is created.
- `terraform plan` runs the push script, so a plan after a change to a judge's file makes a commit in the prompt hub.
  The evaluator moves to it only on apply.
- The scripts find their rules through the registry. When an agent leaves the registry, delete its trajectory and
  decision model rules in LangSmith.
- Decision model evaluators have been created, replaced and removed through Terraform. They have not scored a run yet,
  because the test workspace had no `OPENAI_API_KEY` or `TYPESAFE_API_KEY` secret. LangSmith does not offer them on BYOC.
- The registry app shows each score as a percentage, so a count such as `tool_calls` reads as "850.0%".
