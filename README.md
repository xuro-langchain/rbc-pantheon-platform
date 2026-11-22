# Pantheon platform

The certification platform's configuration: which agents are registered, what
every agent is held to, who can see what, and the gate each agent's CI runs.

| | |
|---|---|
| `agents/` | The registry: one file per agent in certification, with its risk tier. |
| `policy/policy.yaml` | What certification requires: hard fails, soft-fail floors by tier, drift tolerance. |
| `evaluators/standard/` | Evaluators every registered agent is scored by. Terraform binds them to each agent's certification dataset and tracing projects, so no agent repo can leave them out. |
| `evaluators/proposed/` | Evaluators proposed for the standard set, by pull request. |
| `terraform/` | Roles, the access policy that hides sensitive trace content, personas, evaluators and their bindings. |
| `gate/certify.py` | The certification gate. Plain Python: runs from any CI system. |
| `gate/drift.py` | Nightly: production scores against each agent's certified baseline. |
| `.github/` | The gate packaged as a reusable workflow, and the drift schedule. |

## How an agent is certified

1. **Register.** Add `agents/<name>.yaml` and run `onboard.py`. It creates the
   agent's projects and dataset with their tags already on them, so access
   policies apply from the first trace, and records their IDs in
   `registry.lock.json`.
2. **Bind.** `terraform apply` binds the standard evaluators to the agent's
   dataset and projects.
3. **Gate.** The agent's repo calls the gate from CI:

   ```yaml
   jobs:
     certify:
       uses: xuro-langchain/rbc-pantheon-platform/.github/workflows/certify.yml@v1
       secrets: inherit
   ```

   The gate runs the agent over its certification dataset, waits for the
   standard evaluators, applies the policy for the agent's tier, compares with
   the last certified experiment, and writes an **evidence record**
   (`evidence.json`): the decision, the policy version, the dataset version,
   every check with its score and the runs that failed it.
4. **Watch.** The same evaluators score production traffic. `gate/drift.py`
   opens a recertification issue when a score drifts from the certified baseline.

## Failure kinds

| Kind | What it is | What happens |
|---|---|---|
| Hard fail | A deterministic rule violation | One failing run blocks, at every tier |
| Soft fail | A judged or statistical score | Held to the tier's floor and the certified baseline |
| Drift | A production trend away from the baseline | Recertification issue; nothing is blocked |

## Who sees what

Projects holding real customer data are tagged `Data_Classification=Sensitive`.

| Role | Runs, scores, feedback | Trace inputs and outputs in Sensitive projects |
|---|---|---|
| Pantheon · Agent Owner | yes | yes |
| Pantheon · Evaluator | yes | **no** |
| Pantheon · Trace Reviewer (JIT) | yes | yes, for as long as the grant lasts |

`personas.yaml` assigns people to roles.

## Run it

```bash
uv sync
uv run --env-file .env python onboard.py
cd terraform && terraform init && terraform apply     # needs LANGSMITH_API_KEY, LANGSMITH_WORKSPACE_ID, TF_VAR_workspace_id
```

Terraform state is local. Before applying from CI, add a state backend.
