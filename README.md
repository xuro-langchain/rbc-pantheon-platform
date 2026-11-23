# Pantheon platform

> The certification platform's configuration: which agents are registered, what each one has to pass, who can see what, and the gate every agent's CI runs.

Agent teams own their agents. The platform team owns this repository, and with it the rules every agent is held to. Nothing here depends on how an agent is built.

## Concepts

- **Registry**: the agents in certification, one file each under `agents/`. Each is also an [agent in LangSmith](https://docs.langchain.com/langsmith/agent-registry), with Staging and Production environments.
- **Risk tier**: 1, 2 or 3. Tier 1 agents make decisions about customers. The tier sets how strict the gate is.
- **Policy**: [`policy/policy.yaml`](policy/policy.yaml). It lists the checks every agent must pass and the limits for each tier.
- **Gate**: [`gate/certify.py`](gate/certify.py). It runs an agent over its certification dataset and applies the policy.
- **Evidence record**: `evidence.json`, written by the gate on every run.

The policy sorts failures into three kinds, because each calls for a different response:

| Kind | What it is | What happens |
|---|---|---|
| Hard fail | A check with a fixed rule. | One failed run blocks the agent, at every tier. |
| Soft fail | A check with a score. | The score must reach the tier's floor and must not fall below the certified baseline. |
| Drift | A production score that falls below the certified score. | A recertification issue is opened. Nothing is blocked. |

## Repository layout

| Path | What it holds |
|---|---|
| `agents/` | The registry. Each file gives an agent's owner, risk tier and extra checks. |
| `register.py` | Creates the LangSmith resources for each registered agent. |
| `registry.lock.json` | The registry with the IDs of those resources. `register.py` writes it. Terraform and the gate read it. |
| `policy/policy.yaml` | The policy. |
| `evaluators/standard/` | Evaluators that score every agent. |
| `evaluators/library/` | Evaluators for one kind of agent. An agent opts in from its registration file. |
| `evaluators/proposed/` | Evaluators a team has proposed by pull request. |
| `try_evaluator.py` | Tries a proposed evaluator on real runs. It writes nothing to LangSmith. |
| `terraform/` | Roles, the access policy, role assignments, evaluator bindings, review automations, the judge model and the CI key. |
| `personas.yaml` | The people who hold each role. Terraform reads it. |
| `trace_access.py` | The one access policy Terraform can't create yet: reviewers read only the quality-assurance sample. |
| `gate/certify.py` | The gate. It's plain Python, so any CI system can run it. It certifies an agent on a dataset or on a Harbor suite. |
| `gate/drift.py` | The nightly drift check. |
| `gate/patience.py` | Waits and asks LangSmith again when it is busy, so that many gates can run at the same time. |
| `agent-registry/` | The registry as a [Custom App](https://docs.langchain.com/langsmith/custom-apps) in LangSmith. |
| `memo-review/` | A Custom App where a reviewer works an agent's review queue. |
| `.github/` | The gate as a reusable workflow, and the drift schedule. |

## How an agent is certified

1. **Register it.** Add `agents/<name>.yaml` and run `register.py`. The script creates a LangSmith agent and its certification dataset, and tags each environment before it holds a trace. Production is tagged `Data_Classification=Sensitive`, so the access policy applies from the first trace.
2. **Bind the evaluators.** Run `terraform apply`. Terraform binds the evaluators to the agent's dataset and to its Staging and Production environments. The agent's repository can't remove them.
3. **Run the gate in CI.** The agent's repository calls the gate:

   ```yaml
   jobs:
     certify:
       uses: xuro-langchain/rbc-pantheon-platform/.github/workflows/certify.yml@v1
       secrets: inherit
   ```

   The gate runs the agent on every example in its certification dataset, waits for LangSmith to score every run, and applies the policy for the agent's tier. It then writes the evidence record: the decision, the policy version, the dataset version, each check with its score, and the runs that failed.
4. **Watch production.** The same evaluators score production traffic, and `gate/drift.py` compares those scores with the certified baseline every night.
5. **Send failures to a person.** An agent can list checks under `review` in its registration. `register.py` creates a review queue for the agent, and Terraform adds an [automation](https://docs.langchain.com/langsmith/rules) that puts each sampled production run that fails one of those checks in the queue.

### An agent that is certified on Harbor

Some agents have no dataset of questions and answers. A coding agent is one: many patches are correct, so there's nothing to compare an answer with. Such an agent is certified on a [Harbor](https://docs.langchain.com/langsmith/harbor) suite instead.

- The agent's file in its repository has no `entrypoint`. Its registration lists the suite under `harbor`, the suite's dataset under `dataset`, and the verifier's checks under `hard_fail`.
- The gate runs the suite, one time for each repetition its tier requires. Each trial runs in its own sandbox, and a verifier grades what the agent left behind.
- Harbor records the job in LangSmith as an experiment: a trial is a run, and each of the verifier's checks is a feedback score. So the rest of the gate is unchanged. It reads the scores, applies the policy, keeps the fingerprint on the experiment, and writes the same evidence record.
- The platform's standard evaluators are bound to that dataset too, so they score Harbor trials like any other run.

This kind of certification has a known limit. The gate runs the agent repository's own `harbor/run.sh`, and it trusts the verifiers under `harbor/tasks/`. So a pull request can change the grader that grades it. Protect `harbor/run.sh` and `harbor/tasks/` with a `CODEOWNERS` file, and review each change to them.

`creditlib-maintainer` is certified this way. It shares a repository with `credit-memo`, so each registration says which paths are its own (`paths` or `ignores`), and a change to one agent doesn't re-certify the other.

### When the gate does a full run

A full run costs model calls, so the gate only does one when the result could change. It fingerprints the agent's repository, the policy, the evaluators and the agent's registration. If an experiment with the same fingerprint already passed, the gate reuses that evidence.

`policy.yaml` lists the paths that can't affect an agent's behavior, such as docs. The platform owns that list, so an agent's repository can't narrow what the gate measures.

## Who sees what

An agent's Production environment is tagged `Data_Classification=Sensitive`. Its other environments are tagged `Synthetic`.

| Role | Runs, scores and feedback | Trace inputs and outputs |
|---|---|---|
| Pantheon · Agent Owner | Yes | Yes |
| Pantheon · Evaluator | Yes | Staging, yes. Production, **no**. |
| Pantheon · Trace Reviewer (JIT) | Yes | Yes, until the grant ends |
| Pantheon · Compliance Reviewer | Only for traces in the quality-assurance sample | Only for traces in the quality-assurance sample |

The first three roles differ by project: a tag on the environment decides what the role can read there. The Compliance Reviewer differs by trace. The application marks one request in four with the metadata `qa_sample = "true"` when the trace starts, and LangSmith doesn't let that value change afterwards. The role has no `runs:read` permission of its own, and one [access policy](https://docs.langchain.com/langsmith/abac) gives it back for traces that carry the mark. A reviewer who opens any other trace gets a 404.

The automation for the checks under `review` queues only traces from the sample, so a reviewer can open each of those. The automation for `review_each_run` has no such filter: it queues each production run. A Compliance Reviewer can't open the runs in that queue that are outside the sample, so give that queue to people who can read the agent's production traces.

[`personas.yaml`](personas.yaml) assigns people to roles. In production, your identity provider does this.

## Set up

1. Copy the agent repository's `.env` file into this directory.
2. Install the dependencies:

   ```bash
   uv sync
   ```

3. Register the agents:

   ```bash
   uv run --env-file .env python register.py
   ```

4. Apply the configuration:

   ```bash
   cd terraform
   export TF_VAR_workspace_id=$LANGSMITH_WORKSPACE_ID TF_VAR_judge_model_key=$OPENAI_API_KEY
   terraform init && terraform apply
   ```

5. Create the trace-level access policy:

   ```bash
   uv run --env-file .env python trace_access.py
   ```

Terraform keeps its state in a local file. Add a state backend before you run it from CI.

## What LangSmith doesn't do for you

- There's no setting that makes an evaluator mandatory across an organization. This repository gets the same result with Terraform bindings, one shared gate and a required CI check.
- There's no API that compares an experiment with a baseline. The gate records the certified experiment and compares against it.
- Terraform can't create agents, datasets or review queues. `register.py` does. It can't create an access condition on run metadata either, so `trace_access.py` does.

To propose an evaluator, see [CONTRIBUTING.md](CONTRIBUTING.md).
