import { useEffect, useState } from 'react';
import { fetchFeedbacksForRun } from '../api';
import type { FeedbackItem } from '../types';
import { ErrorBanner } from './ErrorBanner';

// Why the memo is in the review queue: each check that an evaluator failed, with the evaluator's reason.
// A reviewer's own verdicts have the source "app", so they do not appear here.
// A check shows as its key. The app does not name the checks itself.

export function Flagged({ runId }: { runId: string }) {
  const [failed, setFailed] = useState<FeedbackItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    setFailed([]);
    setError(null);
    fetchFeedbacksForRun(runId)
      .then((feedback) => {
        if (current) setFailed(feedback.filter((f) => f.score === 0 && f.feedback_source?.type !== 'app'));
      })
      .catch((e) => {
        if (current) setError(`The evaluators' verdicts could not be loaded. ${e instanceof Error ? e.message : String(e)}`);
      });
    return () => {
      current = false;
    };
  }, [runId]);

  if (error) {
    return (
      <div className="px-6 pt-4">
        <ErrorBanner error={error} />
      </div>
    );
  }
  if (failed.length === 0) return null;
  return (
    <div className="flex flex-col gap-2 border-b border-l-4 border-b-secondary border-l-error px-6 py-4">
      <div className="text-xs font-medium uppercase tracking-wide text-tertiary">Why this memo is in review</div>
      {failed.map((feedback) => (
        <div key={feedback.id} className="text-sm leading-6 text-primary">
          <span className="font-semibold">
            <span className="font-mono">{feedback.key}</span> failed.
          </span>{' '}
          {feedback.comment ?? 'The evaluator gave no reason.'}
        </div>
      ))}
    </div>
  );
}
