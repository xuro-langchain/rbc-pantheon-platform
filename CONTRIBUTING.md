# How to propose an evaluator

The platform team owns this repository. Everyone can propose a change with a pull request.
The review of your pull request is a control: an evaluator scores production traces only after a review.

## Propose a code evaluator

1. Make a branch with your name: `git switch -c <your-name>/<evaluator>`
2. Write the evaluator in `evaluators/proposed/<your-name>/<feedback_key>.py`.
   It must define `perform_eval(run, example=None)` and return `{"<feedback_key>": <score>}`.
3. Try it on real runs. This command needs only your LangSmith API key:

   ```bash
   uv run --env-file .env python try_evaluator.py evaluators/proposed/<your-name>/<feedback_key>.py \
       --project credit-memo-staging
   ```

   `credit-memo-staging` is the project of the agent's Staging environment.
   The command prints the mean score and the runs that failed. It writes nothing to LangSmith.
4. Open a pull request. Say what the evaluator finds and how many runs fail.

After the review, the platform team moves the file to `evaluators/library/` or `evaluators/standard/`,
adds its feedback key to the policy or to an agent's registration, and applies Terraform.
The evaluator then scores each registered agent's dataset, staging project and production project.

## Propose an LLM judge

1. Make the judge in the LangSmith UI on the **Staging** environment of the `credit-memo` agent.
   Name its feedback key `<key>_<your-name>`.
2. Align it: label about 20 runs, compare the judge with your labels, and correct the prompt.
3. Open a pull request that adds `evaluators/proposed/<your-name>/<key>.md`.
   Give the evaluator's ID, its alignment score, and the prompt.

The platform team binds an approved judge by its ID (`terraform/judges.tf`).

## Names

Put your name in each thing you make in the shared workspace. Do not change a rule with a name that starts with `pantheon:`.
