# Session 3 · CI/CD and enterprise readiness

Week 1, Friday, second half. The first half is [the results](https://github.com/xuro-langchain/rbc-agents/blob/main/SESSION_3_results_readiness_cicd.md): the reference evaluators, their scores, and the candidate improvements. LangChain presents this half.

## 1. CI/CD

How the evaluations decide what merges.

- The platform team adds the reference evaluators to the policy. We read the change in [`policy/policy.yaml`](policy/policy.yaml) and [`agents/credit-memo.yaml`](agents/credit-memo.yaml).
- The gate runs on every pull request, from one line in [`.github/workflows/certify.yml`](https://github.com/xuro-langchain/rbc-agents/blob/main/.github/workflows/certify.yml) in the agent repository. We read its comment on each of the three pull requests.
- A change that can't affect the agent, such as a docs edit, reuses the last result.
- After the merge, `main` deploys to Staging.

## 2. Enterprise readiness

Who can see and do what, now that scores are in.

- An Evaluator reads every trace in Staging. In Production, the same role sees runs and scores, with inputs and outputs hidden. Try it: switch the environment to **Production** and open a trace.
- Roles and access policies are code, in the [`terraform/`](terraform/) folder. [Who sees what](README.md#who-sees-what) has the table.
- A tier 1 agent needs a person's approval before Production. A Release Approver approves the certified version in the agent registry app, and CI deploys it.
- A Compliance Reviewer can open the production memos that were sampled for review, and no other production trace.
- Each required check has an alert on its production score.
