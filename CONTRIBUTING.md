# Proposing an evaluator

> How to get an evaluator into the standard set, so it scores every registered agent.

We, the platform team, own this repository, and anyone can propose a change by pull request. The review is itself a control, because an evaluator only scores production traces after someone has reviewed it.

We ask you to put your name on everything you create in the shared workspace, and to leave any rule whose name starts with `pantheon:` unchanged.

## Propose a code evaluator

1. Create a branch:

   ```bash
   git switch -c <your-name>/<evaluator>
   ```

2. Write the evaluator in `evaluators/proposed/<your-name>/<feedback_key>.py`. It must define `perform_eval(run, example=None)` and return `{"<feedback_key>": <score>}`.
3. Try it on real runs. For this, you only need your LangSmith API key:

   ```bash
   uv run --env-file .env python try_evaluator.py evaluators/proposed/<your-name>/<feedback_key>.py \
       --project credit-memo-staging
   ```

   Here, `credit-memo-staging` is the project behind the agent's Staging environment. The command prints the mean score and the runs that failed. It doesn't write anything to LangSmith.
4. Open a pull request. In it, tell us what the evaluator finds and how many runs fail it.

Once we have reviewed the evaluator, we move the file into `evaluators/library/` or `evaluators/standard/`, add its feedback key to the policy or to an agent's registration, and apply Terraform. From then on, it scores each registered agent's dataset and its Staging and Production environments.

A default code evaluator can use the standard library plus `numpy`, `pandas`, `jsonschema`, `scipy` and `scikit-learn`. If you need another public package, let us know in the pull request, because an [advanced code evaluator](https://docs.langchain.com/langsmith/advanced-code-evaluators) can install any public package. An evaluator can't install from a private package index.

## Propose an LLM judge

1. Create the judge in the LangSmith UI, on the **Staging** environment of the `credit-memo` agent. Name its feedback key `<key>_<your-name>`.
2. Align the judge. To do this, label about 20 runs, compare the judge with your labels, and fix the prompt where they disagree.
3. Open a pull request that adds `evaluators/proposed/<your-name>/<key>.md` with the evaluator's ID, its alignment score and the prompt.

We bind an approved judge by its ID with Terraform. We add a file for this, `terraform/judges.tf`, with the first approved judge.

> **Note:** Feedback comments are visible to anyone who can read feedback, including people who can't read the trace. A judge that runs on Production must not quote the memo in its comment.

