import { useEffect, useRef, useState } from 'react';
import { FeedbackPanel } from './components/FeedbackPanel';
import { LinearProgress } from '@langchain/macaw-components/LinearProgress';
import { EmptyState } from '@langchain/macaw-components/EmptyState';
import { ErrorBanner } from './components/ErrorBanner';
import { QueueBar } from './components/QueueBar';
import { RunList } from './components/RunList';
import { RunViewer } from './components/RunViewer';
import { ThreadViewer } from './components/ThreadViewer';
import { fetchQueue, fetchQueues, markItemComplete } from './api';
import { useHydratedItem } from './hooks/useHydratedItem';
import { useItemSection } from './hooks/useItemSection';
import type { AnnotationQueue } from './types';

interface Props {
  /** Optional starting queue. Apps are uniform now and normally receive {},
   * so this is usually empty and the user picks a queue via the QueueBar. */
  queueId?: string;
  /** Host render metadata; `metadata.mode` is "dark"|"light". The sandbox sets
   * html.dark from it, so this UI needs no branching. */
  metadata?: RenderMetadata;
}

// The platform names an agent's review queue "<agent>: review" (register.py).
// The app searches for this text to find the queue to open first.
const REVIEW_QUEUE_SEARCH = ': review';

const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e));

export function App({ queueId: initialQueueId }: Props) {
  const [queueId, setQueueId] = useState(initialQueueId ?? '');
  const [queue, setQueue] = useState<AnnotationQueue | null>(null);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [selectedItemId, setSelectedItemId] = useState<string | undefined>(undefined);
  const [completing, setCompleting] = useState(false);
  const [completeError, setCompleteError] = useState<string | null>(null);

  const isMultiReviewer = !!queue?.num_reviewers_per_item && queue.num_reviewers_per_item > 1;
  const needsReview = useItemSection(queueId || undefined, 'needs_my_review');
  const needsOthersReview = useItemSection(
    queueId || undefined,
    'needs_others_review',
    isMultiReviewer
  );
  const completed = useItemSection(queueId || undefined, 'completed');

  const completeRef = useRef<() => void>(() => {});
  const goToAdjacentItemRef = useRef<(direction: 'prev' | 'next') => void>(() => {});

  // Open on a review queue. If there is more than one, open the one whose name sorts first.
  // The reviewer can change the queue in the picker.
  useEffect(() => {
    if (initialQueueId) return;
    fetchQueues(REVIEW_QUEUE_SEARCH)
      .then((queues) => {
        const [first] = queues.sort((a, b) => (a.name < b.name ? -1 : 1));
        if (first) setQueueId((current) => current || first.id);
      })
      .catch((e) => setQueueError(`No review queue could be found. ${errorMessage(e)}`));
  }, [initialQueueId]);

  useEffect(() => {
    setQueue(null);
    setSelectedItemId(undefined);
    if (!queueId) return;
    setQueueError(null);
    fetchQueue(queueId)
      .then(setQueue)
      .catch((e) => setQueueError(`The queue could not be loaded. ${errorMessage(e)}`));
  }, [queueId]);

  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (e.defaultPrevented) return;
      const tag = (document.activeElement as HTMLElement | null)?.tagName;
      const inInput =
        tag === 'INPUT' ||
        tag === 'TEXTAREA' ||
        (document.activeElement as HTMLElement | null)?.isContentEditable;

      if (e.key === 'Escape') {
        (document.activeElement as HTMLElement | null)?.blur();
        return;
      }

      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
        e.preventDefault();
        completeRef.current?.();
        return;
      }

      if (!inInput) {
        if (e.key === 'h') {
          goToAdjacentItemRef.current('prev');
        }
        if (e.key === 'l') {
          goToAdjacentItemRef.current('next');
        }
      }
    }
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  const allItems = [...needsReview.items, ...needsOthersReview.items, ...completed.items];
  const selectedListItem =
    allItems.find((i) => i.id === selectedItemId) ?? needsReview.items[0] ?? null;

  const { item: selectedItem, loading: hydrating } = useHydratedItem(selectedListItem);

  function handleSelectItem(itemId: string) {
    setSelectedItemId(itemId);
    setCompleteError(null);
  }

  function goToAdjacentItem(direction: 'prev' | 'next') {
    const list = needsReview.items;
    if (list.length === 0) return;
    const idx = list.findIndex((i) => i.id === selectedItemId);
    if (idx === -1) {
      handleSelectItem(list[0].id);
      return;
    }
    const nextIdx = direction === 'prev' ? idx - 1 : idx + 1;
    if (nextIdx < 0 || nextIdx >= list.length) return;
    handleSelectItem(list[nextIdx].id);
  }

  useEffect(() => {
    goToAdjacentItemRef.current = goToAdjacentItem;
  });

  function handleComplete() {
    if (!selectedItem || completing) return;
    const itemId = selectedItem.id;
    setCompleting(true);
    setCompleteError(null);
    markItemComplete(itemId)
      .then(() => {
        const remainingNeedsReview = needsReview.items.filter((i) => i.id !== itemId);
        needsReview.removeItem(itemId);
        completed.prependItem({
          ...selectedItem,
          last_reviewed_time: new Date().toISOString(),
        });
        setSelectedItemId(remainingNeedsReview[0]?.id);
      })
      .catch((e) => {
        console.error('Failed to mark complete', e);
        setCompleteError(errorMessage(e));
      })
      .finally(() => setCompleting(false));
  }

  useEffect(() => {
    completeRef.current = handleComplete;
  });

  if (!queue) {
    return (
      <div className="flex h-screen flex-col bg-surface-level-1">
        <QueueBar selectedQueueId={queueId} onSelect={setQueueId} />
        {queueError ? (
          <div className="px-4">
            <ErrorBanner error={queueError} />
          </div>
        ) : (
          queueId && <LinearProgress />
        )}
        {!queueId && (
          <div className="flex flex-1 items-center justify-center">
            <EmptyState title="Select an annotation queue to start reviewing" />
          </div>
        )}
      </div>
    );
  }

  const contentLoading =
    ((needsReview.loading || completed.loading) && !selectedListItem) || hydrating;

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-surface-level-1">
      <QueueBar selectedQueueId={queueId} selectedQueueName={queue.name} onSelect={setQueueId} />
      <div className="m-4 mt-3 flex min-h-0 flex-1 overflow-auto rounded-lg border border-secondary">
        <div className="flex h-full w-[280px] min-w-[280px] max-w-[280px] flex-col overflow-hidden">
          <RunList
            needsReview={needsReview}
            needsOthersReview={needsOthersReview}
            completed={completed}
            selectedItemId={selectedItemId ?? selectedItem?.id}
            numReviewersPerItem={queue.num_reviewers_per_item}
            onSelectItem={handleSelectItem}
          />
        </div>

        <div className="relative flex min-w-[320px] flex-1 lg:min-w-0 flex-col overflow-auto">
          {selectedItem || contentLoading ? (
            selectedItem?.item_type === 'THREAD' ? (
              <ThreadViewer
                messages={selectedItem?.messages}
                threadId={selectedItem?.thread_id}
                loading={contentLoading}
              />
            ) : (
              <RunViewer
                runId={selectedItem?.run_id}
                inputs={selectedItem?.inputs ?? null}
                outputs={selectedItem?.outputs ?? null}
                error={selectedItem?.error}
                loading={contentLoading}
              />
            )
          ) : (
            <div className="flex flex-1 items-center justify-center">
              <EmptyState size="sm" title="Select an item to review" />
            </div>
          )}
        </div>

        <div className="flex h-full w-[450px] min-w-[450px] max-w-[450px] flex-col border-l border-secondary">
          <FeedbackPanel
            queue={queue}
            itemType={selectedItem?.item_type}
            runId={selectedItem?.item_type === 'RUN' ? selectedItem.run_id : undefined}
            feedbackThreadId={
              selectedItem?.item_type === 'THREAD' ? selectedItem.thread_id : undefined
            }
            traceId={selectedItem?.trace_id}
            sessionId={selectedItem?.project_id}
            startTime={selectedItem?.start_time}
            itemId={selectedItem?.id}
            onComplete={handleComplete}
            completing={completing}
            completeError={completeError}
            totalNeedsReview={needsReview.items.length}
          />
        </div>
      </div>
    </div>
  );
}
