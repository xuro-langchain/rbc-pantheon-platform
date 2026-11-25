# Session 2 · Proposing an evaluator

Week 1, Wednesday. This page covers the part of the [evaluator workshop](https://github.com/xuro-langchain/rbc-agents/blob/main/SESSION_2_evaluator_workshop.md) that happens in this repository: you write a code evaluator, try it on real runs, and propose it.

Setup for both repositories is in [Session 0](https://github.com/xuro-langchain/rbc-agents/blob/main/SESSION_0_setup.md).

## 1. Write it

1. In the platform repository, make a branch and a file:

   ```bash
   cd pantheon-platform
   git switch -c <your-name>/evaluator
   mkdir -p evaluators/proposed/<your-name>
   ```

2. Write your evaluator in `evaluators/proposed/<your-name>/<feedback_key>.py`. It needs one function, `perform_eval(run, example=None)`, that returns `{"<feedback_key>": <score>}`. The memo is in `run["outputs"]["structured_response"]`. Here is the shape:

   ```python
   def perform_eval(run, example=None):
       memo = run["outputs"]["structured_response"]
       passed = ...   # Your check goes here.
       return {"policy_applied_<your-name>": passed}
   ```

## 2. Try it

Run it on real Staging runs. The command reads runs and prints your scores, and it writes nothing to LangSmith:

```bash
uv sync
uv run --env-file .env python try_evaluator.py evaluators/proposed/<your-name>/<feedback_key>.py \
    --project credit-memo-staging
```

**You should see** a mean score, and a list of the runs that failed. Open one failing run in LangSmith and check that the memo is wrong.

An experiment is also a project, so the same command scores an experiment when you give its name to `--project`.

## 3. Propose it

```bash
git add evaluators/proposed/<your-name>
git commit -m "Propose <feedback_key>"
git push origin <your-name>/evaluator
```

Open the pull request on GitHub. In the description, say what the evaluator finds and how many Staging runs fail it. [CONTRIBUTING.md](CONTRIBUTING.md) says what the platform team does with it.
