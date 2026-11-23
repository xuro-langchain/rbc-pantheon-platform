# Proposing an evaluator

> How to get an evaluator into the standard set, so it scores every registered agent.

The platform team owns this repository, and anyone can propose a change by pull request. That review is a control in its own right: an evaluator only scores production traces after someone has reviewed it.

Put your name on everything you create in the shared workspace, and don't change any rule whose name starts with `pantheon:`.

## Propose a code evaluator

1. Create a branch:

   ```bash
   git switch -c <your-name>/<evaluator>
   ```

2. Write the evaluator in `evaluators/proposed/<your-name>/<feedback_key>.py`. It must define `perform_eval(run, example=None)` and return `{"<feedback_key>": <score>}`.
3. Try it on real runs. You only need your LangSmith API key:

   ```bash
   uv run --env-file .env python try_evaluator.py evaluators/proposed/<your-name>/<feedback_key>.py \
       --project credit-memo-staging
   ```

   `credit-memo-staging` is the project behind the agent's Staging environment. The command prints the mean score and the runs that failed. It doesn't write anything to LangSmith.
4. Open a pull request. Say what the evaluator finds and how many runs fail it.

Once it's reviewed, the platform team moves the file into `evaluators/library/` or `evaluators/standard/`, adds its feedback key to the policy or to an agent's registration, and applies Terraform. From then on it scores each registered agent's dataset and its Staging and Production environments.

A default code evaluator can use the standard library plus `numpy`, `pandas`, `jsonschema`, `scipy` and `scikit-learn`. If you need another public package, say so in the pull request: an [advanced code evaluator](https://docs.langchain.com/langsmith/advanced-code-evaluators) can install any public package. Private package indexes aren't supported.

## Propose an LLM judge

1. Create the judge in the LangSmith UI, on the **Staging** environment of the `credit-memo` agent. Name its feedback key `<key>_<your-name>`.
2. Align it. Label about 20 runs, compare the judge with your labels, and fix the prompt where they disagree.
3. Open a pull request that adds `evaluators/proposed/<your-name>/<key>.md` with the evaluator's ID, its alignment score and the prompt.

The platform team binds an approved judge by its ID with Terraform. It adds a file for this, `terraform/judges.tf`, with the first approved judge.

> **Note:** Feedback comments are visible to anyone who can read feedback, including people who can't read the trace. A judge that runs on Production must not quote the memo in its comment.

