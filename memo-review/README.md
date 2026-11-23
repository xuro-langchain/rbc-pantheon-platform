# memo-review

> A LangSmith [Custom App](https://docs.langchain.com/langsmith/custom-apps) where a compliance reviewer works an agent's review queue.

The app lists the items in an annotation queue, shows each credit memo the way credit committee reads it, and records the reviewer's verdict as feedback on the run.

It started from the `annotation-queue` template (`langsmith apps init --template annotation-queue`). One component is ours: [`src/components/MemoView.tsx`](src/components/MemoView.tsx), which lays out the memo's ratios, exceptions, recommendation and rationale.

## Why an app, and not the built-in queue

A Custom App calls the LangSmith API as the person who opens it. A Compliance Reviewer can read only the traces in the quality-assurance sample, so the app shows a reviewer exactly those and nothing else. There's no second permission system to keep in step.

## Develop

Use Node.js 22.12 or newer.

```bash
npm install
langsmith apps dev      # runs the app in the same sandbox LangSmith uses
npm run typecheck && npm run build
langsmith apps push     # uploads the app to the workspace
```

`AGENTS.md` documents the API the app can call and the design system it uses.
