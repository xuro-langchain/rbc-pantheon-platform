# agent-registry

A LangSmith custom app. It shows each agent that the platform certifies: its
risk tier, what the certification gate last decided, and how the production
scores compare with the certified scores.

## Where the data comes from

The app reads LangSmith with the viewer's own permissions. It reads only
aggregates, not trace content.

- **Agents and tiers.** An agent is in the registry if its Production
  environment has a `Risk_Tier` tag. `../register.py` sets the tag.
- **Gate decisions.** The gate writes its decision in the metadata of each
  experiment on the agent's certification dataset: `gate`, `blocked_by`,
  `certified`, `scores`, `git_sha` and `policy_version`. `../gate/certify.py`
  writes them.
- **Production scores.** These are the feedback statistics of the Production
  project. They cover all production runs.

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
