# Session 6 · Automations

Week 2, Friday. This page covers one part of [the session](https://github.com/xuro-langchain/rbc-agents/blob/main/SESSION_6_results_automations_engine.md): what runs without a person, and where each part is defined.

| Automation | Trigger | Defined in |
|---|---|---|
| The gate | Each pull request, and each push to `main` | [`gate/certify.py`](gate/certify.py), called from the agent repository's [`certify.yml`](https://github.com/xuro-langchain/rbc-agents/blob/main/.github/workflows/certify.yml) |
| Deploy to Staging | A certified change merges | The agent repository's [`certify.yml`](https://github.com/xuro-langchain/rbc-agents/blob/main/.github/workflows/certify.yml) |
| Release to Production | A person approves the certified version | [`gate/release.py`](gate/release.py), called from the agent repository's [`release.yml`](https://github.com/xuro-langchain/rbc-agents/blob/main/.github/workflows/release.yml) |
| Review queue | A sampled production memo fails a check listed under `review` | [`terraform/review.tf`](terraform/review.tf) |
| Alert | A required check's production score drops | [`terraform/alerts.tf`](terraform/alerts.tf). [Alerts](README.md#alerts) has the thresholds |
| Drift check | Nightly: production scores against the certified scores | [`gate/drift.py`](gate/drift.py) |

The approval before Production is the one step that needs a person. [Approval before Production](README.md#approval-before-production) explains who can give it.
