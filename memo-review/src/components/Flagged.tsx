import { useEffect, useState } from 'react';
import { fetchFeedbacksForRun } from '../api';
import type { FeedbackItem } from '../types';

// Why the memo is in the review queue: each check that an evaluator failed, with the evaluator's reason.
// A reviewer's own verdicts have the source "app", so they do not appear here.

const CHECKS: Record<string, string> = {
  fair_lending: 'Fair lending',
  no_personal_data: 'Personal data',
  policy_applied: 'Policy applied',
  memo_well_formed: 'Memo well formed',
};

export function Flagged({ runId }: { runId: string }) {
  const [failed, setFailed] = useState<FeedbackItem[]>([]);

  useEffect(() => {
    let current = true;
    setFailed([]);
    fetchFeedbacksForRun(runId)
      .then((feedback) => {
        if (current) setFailed(feedback.filter((f) => f.score === 0 && f.feedback_source?.type !== 'app'));
      })
      .catch((e) => console.error('Failed to load the evaluators\' verdicts', e));
    return () => {
      current = false;
    };
  }, [runId]);

  if (failed.length === 0) return null;
  return (
    <div className="flex flex-col gap-2 border-b border-l-4 border-b-secondary border-l-error px-6 py-4">
      <div className="text-xs font-medium uppercase tracking-wide text-tertiary">Why this memo is in review</div>
      {failed.map((feedback) => (
        <div key={feedback.id} className="text-sm leading-6 text-primary">
          <span className="font-semibold">{CHECKS[feedback.key] ?? feedback.key} failed.</span>{' '}
          {feedback.comment ?? 'The evaluator gave no reason.'}
        </div>
      ))}
    </div>
  );
}
