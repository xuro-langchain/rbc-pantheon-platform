# memo-review

> A LangSmith [Custom App](https://docs.langchain.com/langsmith/custom-apps) where a compliance reviewer works an agent's review queue.

The app lists the items in an annotation queue, shows each credit memo the way credit committee reads it, and records the reviewer's verdict as feedback on the run.

It started from the `annotation-queue` template (`langsmith apps init --template annotation-queue`).

## What we changed from the template

- `src/App.tsx` opens a review queue when the app starts. The platform names these queues `<agent>: review`. If there is more than one, the app opens the one whose name sorts first, and the reviewer can change it in the picker. A queue that fails to load shows an error.
- `src/components/MemoView.tsx` is new. It lays out the memo's ratios, exceptions, recommendation and rationale. If the output is not a complete memo, the app shows the raw output only.
- `src/components/Flagged.tsx` is new. It shows why the item is in review: each check that an evaluator failed, by its key, with the evaluator's reason.
- `src/components/RunViewer.tsx` shows those two components above the request and the full conversation.
- `src/components/FeedbackPanel.tsx` holds the verdict logic. A rubric key with a score from 0 to 1, or with no feedback config yet, shows Pass and Fail buttons. The first verdict on a key with no config creates the config. The panel shows the evaluator's verdict next to the reviewer's, and the reviewer cannot change the evaluator's. The app cannot tell one reviewer's verdict from another's, so it is correct only if one reviewer scores each item.
- `src/components/QueueBar.tsx` and `src/components/SearchableSelect.tsx` show the name of the queue that the app opened, before the list of queues loads.
- `src/types.ts` adds the source of a feedback item, which separates a reviewer's verdict from an evaluator's. An item with no name shows its start time in the list.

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
