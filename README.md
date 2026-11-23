# Pantheon platform

This repository is the certification platform's configuration. It contains:

- the registry of agents;
- the policy that each agent must pass;
- the evaluators and the access rules, as code;
- the gate that each agent's CI runs.

## Terms

| Term | Meaning |
|---|---|
| Registry | The list of agents in certification. One file in `agents/` for each agent. Each one is also an agent in LangSmith. |
| Risk tier | 1, 2 or 3. Tier 1 agents make decisions about customers. The tier sets how strict the gate is. |
| Policy | `policy/policy.yaml`. It lists the checks and the limits for each tier. |
| Gate | `gate/certify.py`. It runs an agent on its certification dataset and applies the policy. |
| Evidence record | `evidence.json`. The gate writes one for each run. |
| Hard fail | A check with a fixed rule. One failed run blocks the agent, at every tier. |
| Soft fail | A check with a score. The score must be at or above the tier's floor, and must not fall below the certified baseline. |
| Drift | A production score that falls below the certified score. Drift opens an issue. It blocks nothing. |

## Where to look

| Path | Contents |
|---|---|
| `agents/` | The registry. Each file gives an agent's owner, risk tier and extra checks. |
| `register.py` | Makes the LangSmith resources for each registered agent. |
| `policy/policy.yaml` | The policy. |
| `evaluators/standard/` | Evaluators that score every agent. |
| `evaluators/library/` | Evaluators for one type of agent. An agent's registration file selects them. |
| `evaluators/proposed/` | Evaluators that a team proposes, by pull request. |
| `terraform/` | Roles, the access policy, role assignments, evaluators, and the CI key. |
| `gate/certify.py` | The gate. It is plain Python, so any CI system can run it. |
| `gate/drift.py` | The nightly drift check. |
| `agent-registry/` | The registry as a Custom App in LangSmith. |
| `.github/` | The gate as a reusable workflow, and the drift schedule. |

## How certification works

1. **Register the agent.** Add `agents/<name>.yaml`. Run `register.py`.
   The script makes a LangSmith agent with four environments, and a certification dataset.
   It tags each environment before the environment has a trace, so the access policy applies to the first trace.
2. **Bind the evaluators.** Run `terraform apply`.
   Terraform binds the evaluators to the agent's dataset and to its Staging and Production environments.
   The agent's repository cannot remove them.
3. **Run the gate in CI.** The agent's repository calls the gate with these lines:

   ```yaml
   jobs:
     certify:
       uses: xuro-langchain/rbc-pantheon-platform/.github/workflows/certify.yml@v1
       secrets: inherit
   ```

   The gate runs the agent on each example in its certification dataset.
   It waits for all evaluators to score all runs. Then it applies the policy for the agent's tier.
   It writes the evidence record: the decision, the policy version, the dataset version,
   each check with its score, and the runs that failed.
4. **Monitor production.** The same evaluators score production traffic. `gate/drift.py` runs each night.

### When the gate does a full run

A full run uses model calls, so the gate does one only when the result can change.
The gate computes a fingerprint from the agent's repository, the policy, the evaluators and the agent's registration.
If an experiment with the same fingerprint has passed, the gate uses that evidence again.

`policy.yaml` lists the paths that cannot affect an agent's behaviour, such as documentation.
The platform owns this list. An agent's repository cannot change what the gate measures.

## Who sees what

An agent's Production environment has the tag `Data_Classification=Sensitive`. Its other environments have `Synthetic`.

| Role | Runs, scores and feedback | Trace inputs and outputs |
|---|---|---|
| Pantheon · Agent Owner | Yes | Yes |
| Pantheon · Evaluator | Yes | **No**, in Production. Yes, in Staging |
| Pantheon · Trace Reviewer (JIT) | Yes | Yes, until the grant ends |

`personas.yaml` assigns people to roles. In production, the identity provider does this.

## Set up

1. Copy the agent repository's `.env` file to this directory.
2. Install the dependencies: `uv sync`
3. Register the agents: `uv run --env-file .env python register.py`
4. Apply the configuration:

   ```bash
   cd terraform
   export TF_VAR_workspace_id=$LANGSMITH_WORKSPACE_ID
   terraform init && terraform apply
   ```

Terraform keeps its state in a local file. Add a state backend before you run Terraform from CI.

## Limits of the product

- LangSmith has no setting that makes an evaluator mandatory across an organization.
  This repository gets the same result with Terraform bindings, one shared gate, and a required CI check.
- LangSmith has no API that compares an experiment with a baseline. The gate records the certified experiment and compares against it.
- Terraform cannot create projects or datasets. `register.py` creates them.
