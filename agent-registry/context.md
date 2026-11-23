# Agent registry

Shows each agent that is registered for certification: its risk tier,
last certification and production scores. For platform and risk teams.

- `src/registry.ts` loads the data. Agents come from LangSmith's agent list.
  An agent is in the registry if its Production environment has a `Risk_Tier`
  tag (`../register.py` sets it). The certification comes from the latest
  experiment on the agent's dataset with `certified: "true"` in its metadata
  (`../gate/certify.py` sets it). Production scores come from the Production
  environment's `feedback_stats`. They cover all production runs. The nightly
  drift check (`../gate/drift.py`) uses the last 7 days, so the two can differ.
- `src/App.tsx` renders the page with Macaw components.
- The page reads only aggregates. A viewer who cannot see trace content sees
  the same page.
- The calls run one agent at a time, to stay under the rate limit.
