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
  const blocked = entries?.filter((e) => e.latest && !e.latest.passed).length ?? 0;

  return (
    <main className="mx-auto flex max-w-5xl flex-col gap-space-6 p-space-6">
      <header className="flex flex-col gap-space-2">
        <Text variant="h2">Agent registry</Text>
        <Text variant="sm" color="tertiary">
          Each agent that the platform certifies: its risk tier, what the gate last decided, and how production
          compares with the certified build. Scores are the share of runs that pass. You see what your role
          allows, and a score never needs trace content.
        </Text>
      </header>

      {entries === null && <SkeletonRows rows={6} />}
      {entries?.length === 0 && (
        <EmptyState title="No agents registered" description="Add agents/<name>.yaml and run register.py." />
      )}
      {entries && entries.length > 0 && (
        <>
          <div className="grid grid-cols-4 gap-space-4">
            <Summary label="Registered" value={entries.length} />
            <Summary label="Certified" value={certified} />
            <Summary label="Latest change blocked" value={blocked} />
            <Summary label="Drifting in production" value={drifting} />
          </div>
          {entries.map((entry) => (
            <AgentCard key={entry.agent.id} entry={entry} workspaceId={metadata?.workspaceId} />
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

// What each check asks, in one line. A check that is not listed shows its key only.
const CHECKS: Record<string, string> = {
  no_personal_data: 'The output has no personal identifier',
  memo_well_formed: 'The memo is complete, and an approval has no exceptions',
  policy_applied: 'The memo applies the credit policy to its own numbers',
  fair_lending: 'The memo mentions no personal characteristic of an owner',
  issue_fixed: 'The hidden tests for the issue pass',
  nothing_broken: 'The tests that passed before still pass',
  own_tests_pass: "The agent's own tests pass",
  'harbor:starter': 'Harbor: each memo task gets the full reward',
  'harbor:uploads': 'Harbor: each client-upload task gets the full reward',
};

const percent = (score: number) => `${(score * 100).toFixed(score === 0 || score === 1 ? 0 : 1)}%`;
const build = (commit?: string) => (commit ? `commit ${commit}` : 'a pull request');
const day = (at: string) => new Date(at).toLocaleDateString(undefined, { dateStyle: 'medium' });

function AgentCard({ entry, workspaceId }: { entry: Entry; workspaceId?: string }) {
  const { agent, certification, latest, production } = entry;
  const drift = drifted(entry);
  const tier = TIER[agent.tier as keyof typeof TIER];
  const gated = Object.keys(certification?.scores ?? {});
  // LangSmith writes its own scores with the prefix ls_. They are not checks.
  const watched = Object.keys(production.scores)
    .filter((key) => !gated.includes(key) && !key.startsWith('ls_'))
    .sort();
  const blocked = latest && !latest.passed ? latest : null;
  const base = workspaceId ? `/o/${workspaceId}` : null;

  return (
    <Card intent="plain" className="flex flex-col gap-space-4 border border-default">
      <div className="flex flex-wrap items-center gap-space-2">
        <Text variant="h4">{agent.name}</Text>
        <Badge color={tier.color} size="sm">
          {tier.label}
        </Badge>
        <Badge color={certification ? 'success' : 'plain'} size="sm">
          {certification ? 'Certified' : 'Not certified'}
        </Badge>
        {blocked && (
          <Badge color="error" size="sm">
            Latest change blocked
          </Badge>
        )}
        {drift.length > 0 && (
          <Badge color="warning" size="sm">
            Recertify: production drift
          </Badge>
        )}
      </div>

      <div className="flex flex-col gap-space-1">
        <Text variant="sm" color="secondary">
          {certification
            ? `Certified on ${day(certification.at)} under policy ${certification.policy}, at commit ${certification.commit}.`
            : 'No build of this agent on the main branch is certified.'}
        </Text>
        {latest && (blocked || !certification) && (
          <Text variant="sm" color="secondary">
            {latest.passed
              ? `The latest build to reach the gate, ${build(latest.commit)}, passed on ${day(latest.at)}. It is not merged.`
              : `The gate blocked ${build(latest.commit)} on ${day(latest.at)}` +
                (latest.blockedBy.length > 0 ? `: ${latest.blockedBy.join(', ')} did not pass.` : '.')}
          </Text>
        )}
        <Text variant="xs" color="tertiary">
          Identifier <span className="font-mono">{agent.id}</span> · Owner {agent.owner}
        </Text>
      </div>

      {gated.length + watched.length > 0 && (
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-default">
              {['Check', 'At certification', 'In production', ''].map((heading) => (
                <th key={heading} className="py-space-2 pr-space-4 font-medium text-tertiary">
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {[...gated, ...watched].map((key) => (
              <CheckRow
                key={key}
                name={key}
                certified={certification?.scores[key]}
                live={production.scores[key]}
                drifting={drift.includes(key)}
              />
            ))}
          </tbody>
        </table>
      )}

      {base && (
        <div className="flex flex-wrap gap-space-4">
          <Open to={`${base}/projects/p/${agent.productionProjectId}`}>Production traces</Open>
          <Open to={`${base}/projects/p/${agent.stagingProjectId}`}>Staging traces</Open>
          <Open to={`${base}/datasets/${agent.datasetId}`}>Certification dataset</Open>
          {certification && (
            <Open to={`${base}/datasets/${agent.datasetId}/compare?selectedSessions=${certification.experimentId}`}>
              Certification evidence
            </Open>
          )}
          {blocked && (
            <Open to={`${base}/datasets/${agent.datasetId}/compare?selectedSessions=${blocked.experimentId}`}>
              Blocked experiment
            </Open>
          )}
        </div>
      )}
    </Card>
  );
}

function CheckRow(props: {
  name: string;
  certified?: number;
  live?: { avg: number; n: number };
  drifting: boolean;
}) {
  const { name, certified, live, drifting } = props;
  const inGate = certified !== undefined;
  return (
    <tr className="border-b border-default align-top last:border-0">
      <td className="py-space-2 pr-space-4">
        <div className="font-mono text-xs">{name}</div>
        {CHECKS[name] && (
          <Text variant="xs" color="tertiary">
            {CHECKS[name]}
          </Text>
        )}
      </td>
      <td className="py-space-2 pr-space-4">{inGate ? percent(certified) : '—'}</td>
      <td className="py-space-2 pr-space-4">
        {live ? (
          <div className="flex items-center gap-space-2">
            <span className="w-12">{percent(live.avg)}</span>
            <PassRate share={live.avg} />
            <Text as="span" variant="xs" color="tertiary">
              {live.n} runs
            </Text>
          </div>
        ) : (
          <Text as="span" variant="xs" color="tertiary">
            No runs scored
          </Text>
        )}
      </td>
      <td className="py-space-2 text-right">
        {!inGate ? (
          <Badge color="plain" size="sm">
            Not in the gate
          </Badge>
        ) : drifting ? (
          <Badge color="warning" size="sm">
            Drifting
          </Badge>
        ) : live ? (
          <Badge color="success" size="sm">
            Holding
          </Badge>
        ) : null}
      </td>
    </tr>
  );
}

// The share of runs that pass, as a bar. Green holds the policy's 95% floor.
function PassRate({ share }: { share: number }) {
  return (
    <span className="inline-block h-1.5 w-24 overflow-hidden rounded-full" style={{ backgroundColor: 'rgba(128,128,128,0.25)' }}>
      <span
        className={`block h-full rounded-full ${share >= 0.95 ? 'bg-success' : 'bg-error'}`}
        style={{ width: `${Math.max(share * 100, 2)}%` }}
      />
    </span>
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
