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
- The app writes one thing. **Approve for Production** updates the certified
  experiment's metadata with `PATCH /api/v1/sessions/{id}` and the body
  `{extra: {metadata}}`. The update writes the whole metadata, so `approve` in
  `src/registry.ts` reads the experiment again and sends each mark back. The
  other keys of `extra` stay as they are. LangSmith's permission on the update
  (`projects:update`) decides who can approve. Do not hide the button by role.
- `approved_by` comes from `GET /api/v1/me/ls_user_id`, then the member with that
  `ls_user_ids` value in `/api/v1/workspaces/current/members/active`. The first
  call accepts only the signed-in user's token. It returns 403 for an API key,
  so it was not seen to work from inside the app. If it fails, the record names no person.
- Alerts come from `GET /api/v1/platform/alerts/{project id}`. The call is not in
  the API reference. It returned `{session_alert_rules: null, total: null}` for
  a project with no alerts. No project had an alert when this was written, so
  the shape of an item is not confirmed: the app reads the rule from the item or
  from its `rule` key. Check this after the first `terraform apply` of `alerts.tf`.
- Dead end: the API has no state or history for an alert rule. The app cannot
  show if an alert is firing.
