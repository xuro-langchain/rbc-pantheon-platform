# Pantheon platform

A demo registry for the evals series. It holds the rules that each agent has to pass before it goes to production, and the code that checks those rules on each change. The series uses it with the two demo agents in [rbc-agents](https://github.com/xuro-langchain/rbc-agents).

This repository is one of three for the series. The [course repository](https://github.com/xuro-langchain/rbc-eval-course) has the outline and a page for each session, and this repository is cloned into it. The course starts with [Session 0](https://github.com/xuro-langchain/rbc-eval-course/blob/main/SESSION_0_setup.md). RBC reads this repository and proposes evaluators to it. The steps under [Set up](#set-up-for-the-platform-team-only) change the shared workspace, so only LangChain runs them.

1. [What the platform does](#1-what-the-platform-does)
2. [Concepts](#2-concepts)
3. [In the series](#3-in-the-series)
4. [Reference](#4-reference)

---

## 1. What the platform does

Each agent team owns its own agent. One central team, the platform team, decides what every agent has to prove before it can talk to a customer. This repository is that central team's work.

| Function | How | Location |
|---|---|---|
| It keeps a list of the agents | Each agent has one short file that says who owns it, how risky it is, and which checks it must pass | [`agents/`](agents/) |
| It sets the rules | One file lists the checks that every agent must pass, and how strict they are for each level of risk | [`policy/policy.yaml`](policy/policy.yaml) |
| It checks every change | A script, the gate, runs the agent, collects its scores, and applies the rules. Each agent's repository calls it on every pull request | [`gate/certify.py`](gate/certify.py) |
| It controls who sees what | Roles and access policies decide who can read an agent's traces, and who can approve a release | [`terraform/`](terraform/) and [`personas.yaml`](personas.yaml) |

An agent team can't change any of this from its own repository, which is why the platform has a repository of its own.

---

## 2. Concepts

- **Registry**: the agents in certification, with one file each under `agents/`. Each one is also an [agent in LangSmith](https://docs.langchain.com/langsmith/agent-registry), with Staging and Production environments.
- **Risk tier**: 1, 2 or 3. Tier 1 agents make decisions about customers. The tier sets how strict the gate is.
- **Policy**: [`policy/policy.yaml`](policy/policy.yaml), which lists the checks every agent must pass and the limits for each tier.
- **Gate**: [`gate/certify.py`](gate/certify.py), which runs an agent over its certification dataset and applies the policy.
- **Evidence record**: `evidence.json`, which the gate writes on every run.

The policy sorts failures into three kinds, because each one calls for a different response:

| Kind | Definition | Result |
|---|---|---|
| Hard fail | A check with a fixed rule. | One failed run blocks the agent, at every tier. |
| Soft fail | A check with a score. | The score must reach the tier's floor and must not fall below the certified baseline. |
| Drift | A production score that falls below the certified score. | The drift check opens a recertification issue and blocks nothing. |


---

## 3. In the series

| Session | Page | Content |
|---|---|---|
| Exercise | [Week 1 exercise](https://github.com/xuro-langchain/rbc-eval-course/blob/main/EXERCISE_WEEK_1_evaluators.md) | RBC writes a code evaluator, tries it on real runs, and proposes it by pull request |
| 3 | [Session 3](https://github.com/xuro-langchain/rbc-eval-course/blob/main/SESSION_3_results_readiness_cicd.md) | LangChain covers the policy, the gate in CI, access and approval |
| 6 | [Session 6](https://github.com/xuro-langchain/rbc-eval-course/blob/main/SESSION_6_results_automations_engine.md) | LangChain covers what runs without a person |

Setup for both repositories is in [Session 0](https://github.com/xuro-langchain/rbc-eval-course/blob/main/SESSION_0_setup.md).

---

## 4. Reference

How each part of the platform works. The series does not depend on this part.

## How an agent is certified

1. First, we register the agent. Add `agents/<name>.yaml` and run `register.py`. The script creates a LangSmith agent and its certification dataset, and tags each environment before it holds a trace. It tags Production `Data_Classification=Sensitive`, so the access policy applies from the first trace.
2. Next, we bind the evaluators. Run `terraform apply`, and Terraform binds the evaluators to the agent's dataset and to its Staging and Production environments. The agent's repository can't remove them.
3. Now the agent's repository can call the gate from its CI:

   ```yaml
   jobs:
     certify:
       uses: xuro-langchain/rbc-pantheon-platform/.github/workflows/certify.yml@v1
       secrets: inherit
   ```

   The gate runs the agent on every example in its certification dataset, waits for LangSmith to score every run, and applies the policy for the agent's tier. It then writes the evidence record, which holds the decision, the policy version, the dataset version, each check with its score, and the runs that failed.
4. We also watch production. The same evaluators score production traffic, and `gate/drift.py` compares those scores with the certified baseline every night.
5. Finally, we can send failures to a person. An agent can list checks under `review` in its registration. `register.py` creates a review queue for the agent, and Terraform adds an [automation](https://docs.langchain.com/langsmith/rules) that puts each sampled production run that fails one of those checks in the queue.

### An agent that is certified on Harbor

Some agents have no dataset of questions and answers. A coding agent is one of them, because many patches are correct, so there's nothing to compare an answer with. We certify an agent like this on a [Harbor](https://docs.langchain.com/langsmith/harbor) suite instead.

- The agent's file in its repository has no `entrypoint`. Its registration lists the suite under `harbor`, the suite's dataset under `dataset`, and the verifier's checks under `hard_fail`.
- The gate runs the suite one time for each repetition that the agent's tier requires. Each trial runs in its own sandbox, and a verifier grades what the agent left behind.
- Harbor records the job in LangSmith as an experiment, where a trial is a run and each of the verifier's checks is a feedback score. This means that the rest of the gate is unchanged. As before, it reads the scores, applies the policy, keeps the fingerprint on the experiment, and writes the same evidence record.
- We bind the platform's standard evaluators to that dataset too, so they score Harbor trials like any other run.

This kind of certification has a known limit. The gate runs the agent repository's own `harbor/run.sh`, and it trusts the verifiers under `harbor/tasks/`, so a pull request can change the grader that grades it. You should protect `harbor/run.sh` and `harbor/tasks/` with a `CODEOWNERS` file, and review each change to them.

We certify `creditlib-maintainer` this way. It shares a repository with `credit-memo`, so each registration says which paths are its own (`paths` or `ignores`), and a change to one agent doesn't re-certify the other.

### When the gate does a full run

A full run costs model calls, so the gate only does one when the result could change. It fingerprints the agent's repository, the policy, the evaluators and the agent's registration. If an experiment with the same fingerprint already passed, the gate reuses that evidence.

`policy.yaml` lists the paths that can't affect an agent's behavior, such as docs. The platform owns that list, so an agent's repository can't narrow what the gate measures.

## Approval before Production

A certified build deploys to Staging at once. For a tier with `approval: true` in the policy, the build goes to Production only after a person approves it. Tier 1 is such a tier.

1. The gate records the state. When the gate certifies a build on `main` for the first time, it writes `release` in the metadata of the build's experiment. The value is `awaiting approval` if the tier needs approval. If the tier doesn't need approval, the value is `approved`, with `approved_by: policy`.
2. A person then approves the build. The agent registry app shows the build as awaiting approval, with a link to its evidence and an **Approve for Production** button. The button updates the experiment with `release: approved`, `approved_by` and `approved_at`.
3. CI deploys the build. A Custom App can't call GitHub, so the agent's CI polls. Every 10 minutes it runs [`gate/release.py`](gate/release.py) through the `release` action. When the latest certified build is approved, CI deploys the commit that the gate certified, and then records `release: deployed` and `deployed_at`. So a deploy starts up to 10 minutes after the approval, or later if GitHub starts the scheduled run late.

   ```yaml
   steps:
     - uses: actions/checkout@v4
     - id: release
       uses: xuro-langchain/rbc-pantheon-platform/.github/actions/release@v1
     # If steps.release.outputs.deploy is "true", deploy steps.release.outputs.commit. Then record the deploy:
     - uses: xuro-langchain/rbc-pantheon-platform/.github/actions/release@v1
       with: {deployed: "${{ steps.release.outputs.experiment }}"}
   ```

CI can deploy only the latest certified build. If the gate certifies a newer build before CI deploys an older one, the older one stays where it is.

LangSmith decides who can approve. The approval is an update to an experiment, and that update needs the `projects:update` permission. The Pantheon · Release Approver role has the permission. The Pantheon · Agent Owner role doesn't, so an owner can't approve their own agent's release. The app shows the button to each viewer, and shows LangSmith's refusal to a viewer who doesn't have the permission. The built-in Editor and Admin roles and the CI key also have the permission, so we recommend that you keep people on the Pantheon roles.

We keep the approval record on the experiment, next to the scores that the approver approved. The app writes the approver's email in `approved_by`. That value comes from the browser, so you should treat it as a label. LangSmith's [audit log](https://docs.langchain.com/langsmith/audit-logs) is the authority on who made the update, and when.

## Alerts

Each check of the gate that has a score in an agent's Production environment has a LangSmith [alert](https://docs.langchain.com/langsmith/alerts). [`terraform/alerts.tf`](terraform/alerts.tf) makes the alerts from the policy and the registrations, so you don't need any extra setup.

- For a hard fail, an alert fires when the mean score over the window falls below 1.0 minus the policy's drift tolerance. The gate certifies a hard fail only at 1.0.
- For a soft fail, an alert fires when the mean falls below the floor of the agent's tier, which is the lowest score that the gate accepts.
- The window is `alerts.window_minutes` in the policy. LangSmith allows 1 to 60 minutes.
- A check that only a Harbor verifier scores has no score in Production, so it has no alert.

LangSmith keeps no record of an alert that fired, and only calls the alert's webhook. So we make each alert call LangSmith's own API and add a row to the alert log, which is the dataset `pantheon-alerts`. The row names the agent and the check, and its creation time is when the alert fired. The agent registry app shows the latest rows under **Alerts that LangSmith fired**.

The webhook sends a LangSmith key. Terraform makes a key for this purpose only, with the role Pantheon · Alert Writer, which can add rows to datasets and can read no trace. The key is in the Terraform state and in each alert's settings.

If you want to see an alert fire, open the agent's Production project in LangSmith, select **Alerts**, open an alert, and send a test notification. Then load the agent registry app again.

You can also send each alert to a second place, for example a Slack channel. To do this, put the webhook URL in an environment variable and give Terraform the name of that variable:

```bash
export LANGSMITH_ALERTS_WEBHOOK_URL=<the webhook URL>
export TF_VAR_alert_webhook_url_env=LANGSMITH_ALERTS_WEBHOOK_URL
```

The agent registry app also works out its own alert, which is a check whose score over the last 7 days of Production is below its certified score by more than the tolerance. That one needs no alert rule.

The nightly drift check and the alerts look at the same scores. The drift check compares 7 days with the certified baseline and opens an issue, while an alert looks at minutes and notifies people. The agent registry app shows the alert next to each check that has one. LangSmith's API doesn't say if an alert is firing, so the app doesn't show that.

## Who sees what

An agent's Production environment has the tag `Data_Classification=Sensitive`, and its other environments have the tag `Synthetic`.

| Role | Runs, scores and feedback | Trace inputs and outputs |
|---|---|---|
| Pantheon · Agent Owner | Yes | Yes |
| Pantheon · Release Approver | Yes | Staging, yes. Production, **no**. |
| Pantheon · Evaluator | Yes | Staging, yes. Production, **no**. |
| Pantheon · Trace Reviewer (JIT) | Yes | Yes, until the grant ends |
| Pantheon · Compliance Reviewer | Only for traces in the quality-assurance sample | Only for traces in the quality-assurance sample |

The first four roles differ by project, because a tag on the environment decides what the role can read there. The Compliance Reviewer differs by trace. The application marks one request in four with the metadata `qa_sample = "true"` when the trace starts, and LangSmith doesn't let that value change afterwards. The role has no `runs:read` permission of its own, and one [access policy](https://docs.langchain.com/langsmith/abac) gives it back for traces that carry the mark. A reviewer who opens any other trace gets a 404.

The automation for the checks under `review` queues only traces from the sample, so a reviewer can open each of those. The automation for `review_each_run` has no such filter, and it queues each production run. A Compliance Reviewer can't open the runs in that queue that are outside the sample, so you should give that queue to people who can read the agent's production traces.

[`personas.yaml`](personas.yaml) assigns people to roles, and Terraform applies it. This suits a demo or a small team.

With [SCIM](https://docs.langchain.com/langsmith/user-management#set-up-scim-for-your-organization), your identity provider assigns people, and Terraform still defines the roles and the access policies:

- Keep `personas.yaml` empty. SCIM group membership overrides a role that was assigned another way, so the two would conflict.
- Make one group in the identity provider for each role and workspace. The group's name selects the role, in the form `<prefix>Organization User:<workspace>:<role name>`. For example, `LS:Organization User:Credit:Pantheon · Evaluator` gives its members the Evaluator role in the workspace `Credit`.
- LangSmith rejects a group whose role name matches no role, so apply the Terraform before the identity provider syncs.

We have not tested this setup with SCIM.

## More than one workspace

One platform repository can cover agents in several workspaces. LangSmith keeps evaluators, datasets, prompts and
secrets inside one workspace, so nothing is shared at run time. The files here are the shared part, and each workspace
gets its own copy of what its agents use.

- [`workspaces.yaml`](workspaces.yaml) lists the workspaces other than the home one, which is the workspace in `LANGSMITH_WORKSPACE_ID`.
- An agent's registration names its workspace: `workspace: wealth`. An agent without the line is in the home workspace.
- `register.py` makes that agent's projects, dataset and review queue in its workspace.
- `terraform apply` makes a copy of each evaluator in each workspace that has an agent, and puts every rule and alert in the agent's workspace. This covers code evaluators, LLM judges, trajectory evaluators and decision model evaluators. It also copies the judge model's key to each workspace.
- A dataset that the platform keeps as a file is copied to each workspace that has an agent on it. [`datasets/README.md`](datasets/README.md) explains these.

The LangSmith key has to reach every workspace in the file, so use an organization-scoped key. One Terraform state
covers all the workspaces. Keep it in a remote backend with a lock when more than one person or a CI job applies.

Still for the home workspace only: role assignments from `personas.yaml`, the registry app, the alert log, and a judge
that a team made in the UI (the variable `judges`). The roles and the access policy belong to the organization, so
they apply in every workspace.

We tested this with one agent in a second workspace on LangSmith Cloud: its registration, a dataset from a file with its version tag, a code evaluator and an LLM judge that scored runs there, and trajectory rules. The home workspace got none of them. Decision model evaluators, alerts and review rules in a second workspace are not tested.

An application in another workspace sends its traces with that workspace's ID in `LANGSMITH_WORKSPACE_ID`.

## The dataset version

An agent's repository sets `dataset_tag` in its `agent.yaml`, and the gate runs that version of the dataset. To put the
version under the platform team's control, set `dataset_tag` in the agent's registration in `agents/`. The gate then
runs that version, and it stops if the agent's repository names a different one. The agent's team proposes a new
version, or new examples, as a pull request to this repository.

## Set up, for the platform team only

These steps make the workspace's roles, access policies, evaluator bindings and alerts. We run them one time for a workspace. If you work in a workspace that someone set up for you, please do not run them, because they change what each person in the workspace can see.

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
   export TF_VAR_workspace_id=$LANGSMITH_WORKSPACE_ID TF_VAR_judge_model_key=$ANTHROPIC_API_KEY
   terraform init && terraform apply
   ```


   The LLM judges use Claude Sonnet 5.5 at Anthropic's endpoint. If you want the LLM Gateway or a different model, refer to [The judge model](#the-judge-model).

5. Create the trace-level access policy:

   ```bash
   uv run --env-file .env python trace_access.py
   ```

Terraform keeps its state in a local file, so you need to add a state backend before you run it from CI.

### The judge model

Terraform puts one model key in a workspace secret and makes one model configuration, and the LLM judges use both. You can select the model with these variables in [`terraform/models.tf`](terraform/models.tf): After that, [`scripts/ensure_model_features.py`](scripts/ensure_model_features.py) makes the configuration the default model of each LangSmith feature that has none, such as Chat and Fleet, and stores the endpoint under the name that Chat reads. Without this, Chat sends an LLM Gateway key straight to the provider and gets a 401. Insights keeps its built-in models, except behind an LLM Gateway, where it gets this configuration too.

| Variable | What it is | Default |
|---|---|---|
| `judge_model_provider` | `anthropic` or `openai`. | `anthropic` |
| `judge_model_name` | The model. | `claude-sonnet-5-5` |
| `judge_model_key` | The provider's API key, or an LLM Gateway key. The secret gets the provider's standard name: `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`. | None. You must set it. |
| `judge_model_base_url` | The endpoint. For the LLM Gateway, it is the gateway's endpoint for the provider: `https://gateway.smith.langchain.com/anthropic/`. | Empty: the provider's own endpoint. |

Here is how to use the LLM Gateway:

```bash
export TF_VAR_judge_model_key=<your LLM Gateway key>
export TF_VAR_judge_model_base_url=https://gateway.smith.langchain.com/anthropic/
terraform apply
```

A judge keeps the model that you made it with. So after you change the model, you need to make each judge again.

## Product gaps

- There's no setting that makes an evaluator mandatory across an organization. We get the same result in this repository with Terraform bindings, one shared gate and a required CI check.
- There's no API that compares an experiment with a baseline. So the gate records the certified experiment and compares against it.
- Terraform can't create agents, datasets or review queues, so `register.py` creates them. Terraform can't create an access condition on run metadata either, so `trace_access.py` does that.

If you want to propose an evaluator, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Repository layout

| Path | Contents |
|---|---|
| `agents/` | The registry. Each file gives an agent's owner, risk tier and extra checks. |
| `register.py` | Creates the LangSmith resources for each registered agent. |
| `registry.lock.json` | The registry with the IDs of those resources. `register.py` writes it. Terraform and the gate read it. |
| `policy/policy.yaml` | The policy. |
| `evaluators/standard/` | Evaluators that score every agent. |
| `evaluators/library/` | Evaluators for one kind of agent. An agent opts in from its registration file. |
| `judges/`, `trajectory/`, `decision-models/` | LLM judges, trajectory evaluators and decision model evaluators as files, with the same `standard/` and `library/` folders. [`judges/README.md`](judges/README.md) explains them. |
| `scripts/` | The scripts that Terraform runs for what the provider has no resource for: a judge's prompt, trajectory evaluators and decision model evaluators. |
| `workspaces.yaml` | The workspaces other than the home one. |
| `datasets/` | Datasets that the platform keeps as files, for agents that certify on a shared dataset. |
| `evaluators/proposed/` | Evaluators a team has proposed by pull request. |
| `try_evaluator.py` | Tries a proposed evaluator on real runs. It writes nothing to LangSmith. |
| `terraform/` | Roles, the access policy, role assignments, evaluator bindings, review automations, alerts, the judge model and the CI key. |
| `personas.yaml` | The people who hold each role. Terraform reads it. |
| `trace_access.py` | The one access policy Terraform can't create yet: reviewers read only the quality-assurance sample. |
| `gate/certify.py` | The gate. It's plain Python, so any CI system can run it. It certifies an agent on a dataset or on a Harbor suite. |
| `gate/release.py` | The release check. An agent's CI asks it if the latest certified build can go to Production. |
| `gate/drift.py` | The nightly drift check. |
| `gate/patience.py` | Waits and asks LangSmith again when it is busy, so that many gates can run at the same time. |
| `agent-registry/` | The registry as a [Custom App](https://docs.langchain.com/langsmith/custom-apps) in LangSmith. |
| `memo-review/` | A Custom App where a reviewer works an agent's review queue. |
| `.github/` | The gate as a reusable workflow, the release check as an action, and the drift schedule. |
