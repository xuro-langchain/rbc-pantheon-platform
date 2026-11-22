# Agent registry

Shows every agent registered for certification: tier, owner, last certification
and production scores. For platform and risk teams.

- `src/registry.ts` loads everything. Agents come from the `pantheon-registry`
  dataset (written by `../register.py`), certification from the newest
  experiment on the agent's dataset whose metadata has `certified: "true"`
  (written by `../gate/certify.py`), production scores from the production
  project's `feedback_stats`.
- `src/App.tsx` renders it with Macaw components.
- It reads only aggregates, so a viewer who cannot see trace content sees the
  same page.
- Calls run one agent at a time on purpose, to stay under the rate limit.
