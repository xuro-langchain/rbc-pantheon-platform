# agent-registry

A LangSmith custom app. It shows each agent that the platform certifies: its
risk tier, what the certification gate last decided, where the certified build
is on its way to Production, and how the production scores compare with the
certified scores. A person approves a build for Production here.

## Where the data comes from

The app reads LangSmith with the viewer's own permissions. It reads only
aggregates, not trace content. It writes one thing: an approval.

- **Agents and tiers.** An agent is in the registry if its Production
  environment has a `Risk_Tier` tag. `../register.py` sets the tag.
- **Gate decisions.** The gate writes its decision in the metadata of each
  experiment on the agent's certification dataset: `gate`, `blocked_by`,
  `certified`, `scores`, `git_sha` and `policy_version`. `../gate/certify.py`
  writes them.
- **Releases.** The gate also writes `release` on a build that it certifies:
  `awaiting approval`, or `approved` for a tier that needs no approval. The
  agent's CI writes `deployed` after the deploy. `../gate/release.py` describes
  the states.
- **Production scores.** These are the feedback statistics of the Production
  project. They cover all production runs.
- **Alerts.** These are the alert rules of the Production project that watch a
  feedback score. `../terraform/alerts.tf` makes them. The app shows the
  threshold and the window of each alert. LangSmith's API doesn't say if an
  alert is firing, so the app doesn't show that.

## Approve a build for Production

A build that awaits approval shows an **Approve for Production** button. The
button updates the build's experiment: `release: approved`, `approved_by` and
`approved_at`. The agent's CI finds the approval within about 10 minutes and
deploys the build.

- **LangSmith decides who can approve.** The update needs the
  `projects:update` permission. Each viewer sees the button. If LangSmith
  refuses the update, the app shows the refusal.
- **The audit log is the authority on who approved.** The app asks LangSmith
  for the signed-in user and writes that user's email in `approved_by`. The
  value comes from the browser, so treat it as a label. Under
  `langsmith apps dev`, the app uses an API key, which has no user, and the
  record names no person.

`src/registry.ts` loads the data and `src/App.tsx` renders it. Read `AGENTS.md`
before you edit: it describes the sandbox and the LangSmith API that the app
can call.

## Run and publish

Use Node.js 22.12 or newer.

```bash
npm install
langsmith apps dev     # run the app locally in the sandbox
langsmith apps push    # publish it to the workspace
```

Run `npm run typecheck` and `npm run build` before you publish.
