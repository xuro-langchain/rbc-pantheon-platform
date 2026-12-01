import { useEffect, useState } from 'react';
import { Badge } from '@langchain/macaw-components/Badge';
import { Banner } from '@langchain/macaw-components/Banner';
import { Button } from '@langchain/macaw-components/Button';
import { Card } from '@langchain/macaw-components/Card';
import { EmptyState } from '@langchain/macaw-components/EmptyState';
import { ErrorState } from '@langchain/macaw-components/ErrorState';
import { SkeletonRows } from '@langchain/macaw-components/Skeleton';
import { Text } from '@langchain/macaw-components/Text';
import {
  approve,
  drifted,
  DRIFT_TOLERANCE,
  DRIFT_WINDOW_DAYS,
  firedAlerts,
  loadRegistry,
  type Alert,
  type Certification,
  type Entry,
  type Fired,
} from './registry';

const TIER = {
  1: { label: 'Tier 1 · customer decisions', color: 'error' },
  2: { label: 'Tier 2', color: 'warning' },
  3: { label: 'Tier 3 · internal', color: 'secondary' },
} as const;

export function App({ metadata }: { data: unknown; metadata?: RenderMetadata }) {
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [fired, setFired] = useState<Fired[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    loadRegistry().then(setEntries, (e) => setError(reason(e)));
    firedAlerts().then(setFired);
  };
  useEffect(() => {
    load();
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
          Each agent that the platform team certifies. An agent is certified when it passes its certification checks.
          After that, we watch the same checks in Production. A Production score covers the last {DRIFT_WINDOW_DAYS} days,
          and it fails when it is more than {DRIFT_TOLERANCE * 100} points below the certified score. If an agent's tier
          needs an approval, a person approves the certified build here before it goes to Production.
        </Text>
      </header>

      {entries === null && <SkeletonRows rows={6} />}
      {entries?.length === 0 && (
        <EmptyState title="No agents registered" description="Add agents/<name>.yaml and run register.py." />
      )}
      {entries && entries.length > 0 && (
        <>
          <div className="grid grid-cols-4 gap-space-4">
            <Summary label="Registered agents" value={entries.length} />
            <Summary label="Certified agents" value={certified} />
            <Summary label="Blocked registrations" value={blocked} />
            <Summary label="Agents with pending alerts" value={drifting} />
          </div>
          <Notifications entries={entries} fired={fired} />
          {entries.map((entry) => (
            <AgentCard key={entry.agent.id} entry={entry} workspaceId={metadata?.workspaceId} onApproved={load} />
          ))}
        </>
      )}
    </main>
  );
}

// One pane for both kinds of notification, newest first:
// - an alert that LangSmith fired on an agent's Production environment (the project's Alerts page lists the rules);
// - a check whose score over the drift window is below its certified score. The app works this out when it loads.
// The pane shows the latest few. A person can open it to scroll through all of them.
const SHOWN_WHEN_CLOSED = 3;

function Notifications({ entries, fired }: { entries: Entry[]; fired: Fired[] }) {
  const [open, setOpen] = useState(false);
  const drifting = entries.flatMap((entry) =>
    drifted(entry).map((check) => {
      const live = entry.production.scores[check];
      return {
        key: `${entry.agent.id}/${check}`,
        when: 'Now',
        kind: 'Below the certified score',
        text: `${entry.agent.name}: ${check} passed on ${percent(live.avg)} of ${live.n} production runs in the last ${DRIFT_WINDOW_DAYS} days. The certified build passed on ${percent(entry.certification!.scores[check])}. Recertify the agent.`,
      };
    })
  );
  const alerts = fired.map((alert) => ({
    key: alert.id,
    when: new Date(alert.at).toLocaleString(),
    kind: 'LangSmith alert',
    text: `${alert.agent}: the mean of ${alert.check} over ${alert.windowMinutes} minutes in Production was below ${percent(alert.below)}.`,
  }));
  const all = [...drifting, ...alerts];
  if (all.length === 0) return null;
  return (
    <Card intent="neutral" className="flex flex-col gap-space-3 border-l-4 border-l-error">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-space-2">
          <Text variant="sm" className="font-medium">
            Notifications
          </Text>
          <Badge color="error" size="sm">
            {String(all.length)}
          </Badge>
        </div>
        {all.length > SHOWN_WHEN_CLOSED && (
          <button type="button" className="text-sm text-brand underline" onClick={() => setOpen(!open)}>
            {open ? 'Show the latest only' : `Show all ${all.length}`}
          </button>
        )}
      </div>
      <div className={`flex flex-col gap-space-3 ${open ? 'max-h-80 overflow-y-auto pr-space-2' : ''}`}>
        {(open ? all : all.slice(0, SHOWN_WHEN_CLOSED)).map((notification) => (
          <div key={notification.key} className="flex flex-col gap-space-1">
            <div className="flex items-center gap-space-2">
              <Badge color={notification.kind === 'LangSmith alert' ? 'error' : 'warning'} size="sm">
                {notification.kind}
              </Badge>
              <Text as="span" variant="xs" color="tertiary">
                {notification.when}
              </Text>
            </div>
            <Text variant="sm">{notification.text}</Text>
          </div>
        ))}
      </div>
    </Card>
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
  issue_fixed: 'The hidden tests for the issue pass',
  nothing_broken: 'The tests that passed before still pass',
  own_tests_pass: "The agent's own tests pass",
  'harbor:starter': 'Harbor: each memo task gets the full reward',
};

const percent = (score: number) => `${(score * 100).toFixed(score === 0 || score === 1 ? 0 : 1)}%`;
const build = (commit?: string) => (commit ? `commit ${commit}` : 'a pull request');
const day = (at?: string) => (at ? new Date(at).toLocaleDateString(undefined, { dateStyle: 'medium' }) : 'an unknown date');
const reason = (e: { message?: string } | null) => String(e?.message ?? e);

// Where the latest certified build is on its way to Production, in one sentence.
function status(certification: Certification | null): string {
  if (!certification) return 'No build of this agent on the main branch is certified.';
  const { release, commit, policy, at } = certification;
  const certified = `commit ${commit}, certified on ${day(at)} under policy ${policy}`;
  switch (release?.state) {
    case 'awaiting approval':
      return `Ready to approve for Production: ${certified}.`;
    case 'approved':
      return `Approved for Production by ${release.approvedBy} on ${day(release.approvedAt)}, waiting for the agent's CI to deploy it: ${certified}.`;
    case 'deployed':
      return `In Production since ${day(release.deployedAt)}: ${certified}, approved by ${release.approvedBy}.`;
    default:
      return `Certified on ${day(at)} under policy ${policy}, at commit ${commit}.`;
  }
}

function AgentCard(props: { entry: Entry; workspaceId?: string; onApproved: () => void }) {
  const { entry, workspaceId, onApproved } = props;
  const { agent, certification, deployed, latest, production } = entry;
  const drift = drifted(entry);
  const tier = TIER[agent.tier as keyof typeof TIER];
  // The checks that the gate scored. With no certified build, they are the checks of the latest build to reach
  // the gate: the ones that blocked it, and the ones that this app can describe.
  const attempted = certification || !latest
    ? []
    : Object.keys(latest.scores).filter((key) => latest.blockedBy.includes(key) || key in CHECKS);
  const gated = certification ? Object.keys(certification.scores) : attempted;
  // LangSmith writes its own scores with the prefix ls_. They are not checks.
  const watched = Object.keys(production.scores)
    .filter((key) => !gated.includes(key) && !key.startsWith('ls_'))
    .sort();
  const blocked = latest && !latest.passed ? latest : null;
  const base = workspaceId ? `/o/${workspaceId}` : null;
  const evidence =
    base && certification && `${base}/datasets/${agent.datasetId}/compare?selectedSessions=${certification.experimentId}`;
  const awaiting = certification?.release?.state === 'awaiting approval';
  // Production is behind when the certified build is not the one that is deployed. Its scores are then the older build's.
  const behind = Boolean(deployed && certification && deployed.experimentId !== certification.experimentId);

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
        {awaiting && (
          <Badge color="warning" size="sm">
            Awaiting approval
          </Badge>
        )}
        {blocked && (
          // A blocked pull request says nothing about the certified build, so it must not read as a stop sign.
          <Badge color={blocked.branch === 'main' ? 'error' : 'plain'} size="sm">
            {blocked.branch === 'main' ? 'main is blocked' : 'A pull request is blocked'}
          </Badge>
        )}
        {drift.length > 0 && (
          <Badge color="warning" size="sm">
            {behind ? 'Production runs an older build' : 'Production is below the certified score'}
          </Badge>
        )}
      </div>

      <div className="flex flex-col gap-space-1">
        <Text variant="sm" color="secondary">
          {status(certification)}
        </Text>
        {deployed && deployed.experimentId !== certification?.experimentId && (
          <Text variant="sm" color="secondary">
            {`Production still runs the older build, commit ${deployed.commit}, deployed on ${day(deployed.release?.deployedAt)}. The scores below under "In production" are that build's.`}
          </Text>
        )}
        {latest && (blocked || !certification) && (
          <Text variant="sm" color="secondary">
            {latest.passed
              ? `The latest build to reach the gate, ${build(latest.commit)}, passed on ${day(latest.at)}. It is not merged.`
              : `${latest.branch === 'main' ? 'The gate blocked main' : `Separately, the gate blocked the pull request ${latest.branch}`}, ` +
                `${build(latest.commit?.slice(0, 7))}, on ${day(latest.at)}` +
                (latest.blockedBy.length > 0 ? `: ${latest.blockedBy.join(', ')} did not pass.` : '.') +
                (latest.branch === 'main' || !certification ? '' : ' This does not affect the certified build.')}
          </Text>
        )}
        <Text variant="xs" color="tertiary">
          Identifier <span className="font-mono">{agent.id}</span>
        </Text>
      </div>

      {awaiting && <Approval experimentId={certification.experimentId} evidence={evidence} onApproved={onApproved} />}

      {/* Two kinds of check, in two tables: the ones that the gate certifies, and the ones that only Production scores. */}
      {gated.length > 0 && (
        <CheckTable
          title="Certification checks"
          note={
            certification
              ? 'The gate scores these before a build is certified. A check fails in Production when it is more than 5 points below its certified score.'
              : 'No build is certified. These are the scores of the latest build that reached the gate. Red is a check that blocked it.'
          }
          headings={
            certification
              ? ['Check', 'At certification', `In Production, last ${DRIFT_WINDOW_DAYS} days`, 'Status']
              : ['Check', 'At certification', `In Production, last ${DRIFT_WINDOW_DAYS} days`]
          }
        >
          {gated.map((key) => (
            <CheckRow
              key={key}
              name={key}
              certified={certification ? certification.scores[key] : latest?.scores[key]}
              blocked={!certification && Boolean(latest?.blockedBy.includes(key))}
              noStatus={!certification}
              live={production.scores[key]}
              alert={production.alerts[key]}
              failing={drift.includes(key)}
            />
          ))}
        </CheckTable>
      )}
      {watched.length > 0 && (
        <CheckTable
          title={gated.length > 0 ? 'Production-only checks' : 'Production checks'}
          note={
            gated.length > 0
              ? 'Production scores these. They are not part of the certification, so there is no certified score to compare with.'
              : 'The certification has never run for this agent, so the checks have a Production score only.'
          }
          headings={
            gated.length > 0
              ? ['Check', `In Production, last ${DRIFT_WINDOW_DAYS} days`]
              : ['Check', 'At certification', `In Production, last ${DRIFT_WINDOW_DAYS} days`]
          }
        >
          {watched.map((key) => (
            <CheckRow
              key={key}
              name={key}
              live={production.scores[key]}
              alert={production.alerts[key]}
              productionOnly
              // With no certified build, say so in its own column. That is a different fact from the Production score.
              notCertified={gated.length > 0 ? undefined : 'Never run'}
            />
          ))}
        </CheckTable>
      )}

      {base && (
        <div className="flex flex-wrap gap-space-4">
          <Open to={`${base}/projects/p/${agent.productionProjectId}`}>Production traces</Open>
          <Open to={`${base}/projects/p/${agent.stagingProjectId}`}>Staging traces</Open>
          <Open to={`${base}/datasets/${agent.datasetId}`}>Certification dataset</Open>
          {evidence && <Open to={evidence}>Certification evidence</Open>}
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

// The button that approves a build for Production. Each viewer sees it. LangSmith refuses the update
// if the viewer's role cannot update the experiment, and the reason is shown as LangSmith gave it.
function Approval(props: { experimentId: string; evidence: string | null; onApproved: () => void }) {
  const { experimentId, evidence, onApproved } = props;
  const [approving, setApproving] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);

  const approveBuild = () => {
    setApproving(true);
    setRefusal(null);
    approve(experimentId)
      .then(onApproved, (e) => setRefusal(reason(e)))
      .finally(() => setApproving(false));
  };

  return (
    <div className="flex flex-col gap-space-2">
      <div className="flex flex-wrap items-center gap-space-4">
        <Button size="sm" loading={approving} disabled={approving} onClick={approveBuild}>
          Approve for Production
        </Button>
        {evidence && <Open to={evidence}>Read the evidence first</Open>}
      </div>
      {refusal && (
        <Banner intent="error" title="The build was not approved">
          {refusal} LangSmith decides who can approve: your role must have permission to update the experiment
          (projects:update).
        </Banner>
      )}
    </div>
  );
}

const COMPARES = { lt: 'below', lte: 'at or below', gt: 'above', gte: 'at or above' } as const;

// A table of checks with its own title, so that the two kinds of check do not mix in one list.
function CheckTable(props: { title: string; note: string; headings: string[]; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-space-1">
      <Text variant="sm" className="font-medium">
        {props.title}
      </Text>
      <Text variant="xs" color="tertiary">
        {props.note}
      </Text>
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-default">
            {props.headings.map((heading) => (
              <th key={heading} className="py-space-2 pr-space-4 font-medium text-tertiary">
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{props.children}</tbody>
      </table>
    </div>
  );
}

function CheckRow(props: {
  name: string;
  certified?: number;
  live?: { avg: number; n: number };
  alert?: Alert;
  failing?: boolean;
  productionOnly?: boolean;
  notCertified?: string;
  blocked?: boolean;
  noStatus?: boolean;
}) {
  const { name, certified, live, alert, failing = false, productionOnly = false, notCertified, blocked = false, noStatus = false } = props;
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
      {!productionOnly && (
        <td className="py-space-2 pr-space-4">
          {certified !== undefined ? (
            // Green for a check that passed the gate, and red for one that blocked the build.
            <Badge color={blocked ? 'error' : 'success'} size="sm">
              {percent(certified)}
            </Badge>
          ) : (
            '—'
          )}
        </td>
      )}
      {notCertified && (
        <td className="py-space-2 pr-space-4">
          <Text as="span" variant="xs" color="tertiary">
            {notCertified}
          </Text>
        </td>
      )}
      <td className="py-space-2 pr-space-4">
        {live ? (
          <div className="flex items-center gap-space-2">
            <span className="w-12">{percent(live.avg)}</span>
            <PassRate share={live.avg} drifting={failing} />
            <Text as="span" variant="xs" color="tertiary">
              {live.n} runs
            </Text>
          </div>
        ) : (
          <Text as="span" variant="xs" color="tertiary">
            No runs scored
          </Text>
        )}
        {alert && (
          <Text variant="xs" color="tertiary">
            {`An alert fires when the mean over ${alert.windowMinutes} minutes is ${COMPARES[alert.operator]} ${percent(alert.threshold)}.`}
          </Text>
        )}
      </td>
      {!productionOnly && !noStatus && (
        <td className="py-space-2 text-right">
          {failing ? (
            <Badge color="error" size="sm">
              Fail
            </Badge>
          ) : live ? (
            <Badge color="success" size="sm">
              Pass
            </Badge>
          ) : null}
        </td>
      )}
    </tr>
  );
}

// The share of runs that pass, as a bar. The bar is red when the check is drifting.
function PassRate({ share, drifting }: { share: number; drifting: boolean }) {
  return (
    <span className="inline-block h-1.5 w-24 overflow-hidden rounded-full" style={{ backgroundColor: 'rgba(128,128,128,0.25)' }}>
      <span
        className={`block h-full rounded-full ${drifting ? 'bg-error' : 'bg-brand-primary'}`}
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
