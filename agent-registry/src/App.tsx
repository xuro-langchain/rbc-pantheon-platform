import { useEffect, useState } from 'react';
import { Badge } from '@langchain/macaw-components/Badge';
import { Card } from '@langchain/macaw-components/Card';
import { EmptyState } from '@langchain/macaw-components/EmptyState';
import { ErrorState } from '@langchain/macaw-components/ErrorState';
import { SkeletonRows } from '@langchain/macaw-components/Skeleton';
import { Text } from '@langchain/macaw-components/Text';
import { drifted, loadRegistry, type Entry } from './registry';

const TIER = {
  1: { label: 'Tier 1 · customer decisions', color: 'error' },
  2: { label: 'Tier 2', color: 'warning' },
  3: { label: 'Tier 3 · internal', color: 'secondary' },
} as const;

export function App({ metadata }: { data: unknown; metadata?: RenderMetadata }) {
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadRegistry().then(setEntries, (e) => setError(String(e?.message ?? e)));
  }, []);

  if (error) return <ErrorState title="The registry could not be loaded" message={error} withoutOverlay />;

  const certified = entries?.filter((e) => e.certification).length ?? 0;
  const drifting = entries?.filter((e) => drifted(e).length).length ?? 0;

  return (
    <main className="mx-auto flex max-w-5xl flex-col gap-space-6 p-space-6">
      <header className="flex flex-col gap-space-2">
        <Text variant="h2">Agent registry</Text>
        <Text variant="sm" color="tertiary">
          Every agent in certification: its risk tier, the evidence behind its last certification, and how
          production compares. You see what your role allows; scores never need trace content.
        </Text>
      </header>

      {entries === null && <SkeletonRows rows={6} />}
      {entries?.length === 0 && (
        <EmptyState title="No agents registered" description="Add agents/<name>.yaml and run register.py." />
      )}
      {entries && entries.length > 0 && (
        <>
          <div className="grid grid-cols-3 gap-space-4">
            <Summary label="Registered" value={entries.length} />
            <Summary label="Certified" value={certified} />
            <Summary label="Drifting in production" value={drifting} />
          </div>
          {entries.map((entry) => (
            <AgentCard key={entry.agent.name} entry={entry} workspaceId={metadata?.workspaceId} />
          ))}
        </>
      )}
    </main>
  );
}

function Summary({ label, value }: { label: string; value: number }) {
  return (
    <Card intent="neutral" className="flex flex-col gap-space-1">
      <Text variant="xs" color="tertiary">
        {label}
      </Text>
      <Text variant="h3">{value}</Text>
    </Card>
  );
}

function AgentCard({ entry, workspaceId }: { entry: Entry; workspaceId?: string }) {
  const { agent, certification, production } = entry;
  const drift = drifted(entry);
  const tier = TIER[agent.tier as keyof typeof TIER];
  const keys = [...new Set([...Object.keys(certification?.scores ?? {}), ...Object.keys(production.scores)])].sort();
  const base = workspaceId ? `/o/${workspaceId}` : null;

  return (
    <Card intent="plain" className="flex flex-col gap-space-4 border border-default">
      <div className="flex flex-wrap items-center gap-space-2">
        <Text variant="h4">{agent.name}</Text>
        <Badge color={tier.color} size="sm">
          {tier.label}
        </Badge>
        {certification ? (
          <Badge color="success" size="sm">
            Certified
          </Badge>
        ) : (
          <Badge color="plain" size="sm">
            Awaiting first certification
          </Badge>
        )}
        {drift.length > 0 && (
          <Badge color="warning" size="sm">
            Recertify: production drift
          </Badge>
        )}
      </div>

      <div className="flex flex-col gap-space-1">
        <Text variant="sm">{agent.description}</Text>
        <Text variant="xs" color="tertiary">
          Owner {agent.owner} · Source {agent.source}
        </Text>
      </div>

      {certification && (
        <Text variant="xs" color="secondary">
          Certified {new Date(certification.at).toLocaleDateString(undefined, { dateStyle: 'medium' })} under policy{' '}
          {certification.policy}, commit <span className="font-mono">{certification.commit}</span>
        </Text>
      )}

      {keys.length > 0 && (
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-default">
              {['Check', 'Certified', 'Production', 'Scored runs'].map((heading) => (
                <th key={heading} className="py-space-2 font-medium text-tertiary">
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {keys.map((key) => {
              const live = production.scores[key];
              return (
                <tr key={key} className="border-b border-default last:border-0">
                  <td className="py-space-2 font-mono text-xs">{key}</td>
                  <td className="py-space-2">{certification?.scores[key]?.toFixed(3) ?? '—'}</td>
                  <td className="py-space-2">
                    <Text as="span" variant="sm" color={drift.includes(key) ? 'error' : 'primary'}>
                      {live ? live.avg.toFixed(3) : '—'}
                    </Text>
                  </td>
                  <td className="py-space-2 text-tertiary">{live?.n ?? 0}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}

      {base && (
        <div className="flex flex-wrap gap-space-4">
          <Open to={`${base}/projects/p/${agent.production_project_id}`}>Production traces</Open>
          <Open to={`${base}/projects/p/${agent.precert_project_id}`}>Staging traces</Open>
          <Open to={`${base}/datasets/${agent.dataset_id}`}>Certification dataset</Open>
          {certification && (
            <Open to={`${base}/datasets/${agent.dataset_id}/compare?selectedSessions=${certification.experimentId}`}>
              Evidence
            </Open>
          )}
        </div>
      )}
    </Card>
  );
}

// The app cannot navigate on its own; the host opens LangSmith pages for it.
function Open({ to, children }: { to: string; children: string }) {
  return (
    <button type="button" className="text-sm text-brand underline" onClick={() => window.langsmith.openUrl(to)}>
      {children}
    </button>
  );
}
