// Reads the registry from LangSmith with the viewer's own permissions.
//
// An agent is in the registry if its Production environment has a `Risk_Tier` tag
// (register.py sets it). The gate writes its decisions on the experiments of the
// agent's certification dataset (gate/certify.py), and the registry reads them there.
// The production scores come from the Production environment's feedback statistics, over all its runs.
// The release of a certified build to Production is also a mark on its experiment (gate/release.py).
// A viewer approves a build here, and LangSmith decides if that viewer may.

export type Agent = {
  id: string;
  name: string;
  tier: number;
  datasetId: string;
  stagingProjectId: string;
  productionProjectId: string;
};

// Where a certified build is on its way to Production. gate/release.py describes the states.
export type Release = {
  state: 'awaiting approval' | 'approved' | 'deployed';
  approvedBy?: string;
  approvedAt?: string;
  deployedAt?: string;
};

export type Certification = {
  experimentId: string;
  at: string;
  policy: string;
  commit: string;
  scores: Record<string, number>;
  release: Release | null; // Null for a build that was certified before the gate recorded releases.
};

// The gate's latest decision. It can be newer than the certification: a blocked attempt, for example.
// `branch` is where the build came from: main, or the branch of a pull request.
// `scores` are the mean scores of that build's experiment, by check. They are there for a blocked build too.
export type Attempt = {
  experimentId: string;
  at: string;
  commit: string;
  branch: string;
  passed: boolean;
  blockedBy: string[];
  scores: Record<string, number>;
};

// An alert on a feedback score of the Production environment. LangSmith's API gives the rule, not whether it fires.
export type Alert = { operator: 'lt' | 'lte' | 'gt' | 'gte'; threshold: number; windowMinutes: number };

export type Production = { scores: Record<string, { avg: number; n: number }>; alerts: Record<string, Alert> };

export type Entry = {
  agent: Agent;
  certification: Certification | null; // The latest certified build.
  deployed: Certification | null; // The latest build that went to Production through the release workflow.
  latest: Attempt | null;
  production: Production;
};

type LangSmithAgent = {
  id: string;
  name: string;
  environments: { environment: string; tracer_session_id: string }[];
};
type ResourceTag = { key: string; values: { value: string }[] };
type Experiment = { id: string; start_time: string; extra?: { metadata?: Record<string, string> } };
type RunStats = { feedback_stats?: Record<string, { avg: number | null; n: number }> | null };
type AlertRule = { attribute: string; filter?: string; operator: Alert['operator']; threshold?: number; window_minutes: number };

const get = <T,>(path: string, params: Record<string, string> = {}) =>
  window.langsmith.call(`GET ${path}`, { params }) as Promise<T>;

// An agent is certified on its own dataset, or on the dataset of a Harbor suite.
// If more than one Harbor dataset matches, the name that sorts first is used.
async function certificationDataset(agentId: string): Promise<string | undefined> {
  type Dataset = { id: string; name: string };
  const [own] = await get<Dataset[]>('/api/v1/datasets', { name: `${agentId}-certification` });
  if (own) return own.id;
  const suites = await get<Dataset[]>('/api/v1/datasets', { name_contains: `${agentId}-harbor-` });
  const [suite] = suites.sort((a, b) => (a.name < b.name ? -1 : 1));
  return suite?.id;
}

async function registered(agent: LangSmithAgent): Promise<Agent | null> {
  const project = (environment: string) =>
    agent.environments.find((e) => e.environment === environment)?.tracer_session_id;
  const production = project('PRODUCTION');
  const staging = project('STAGING');
  if (!production || !staging) return null;

  const tags = await get<ResourceTag[]>('/api/v1/workspaces/current/tags/resource', {
    resource_type: 'project',
    resource_id: production,
  });
  const tier = tags.find((tag) => tag.key === 'Risk_Tier')?.values[0]?.value;
  if (!tier) return null;

  const datasetId = await certificationDataset(agent.id);
  if (!datasetId) return null;

  return {
    id: agent.id,
    name: agent.name,
    tier: Number(tier),
    datasetId,
    stagingProjectId: staging,
    productionProjectId: production,
  };
}

const marks = (experiment: Experiment) => experiment.extra?.metadata ?? {};

function certification(experiment: Experiment): Certification {
  const { release, release_commit, git_sha, policy_version, scores, approved_by, approved_at, deployed_at } =
    marks(experiment);
  return {
    experimentId: experiment.id,
    at: experiment.start_time,
    policy: policy_version,
    // The experiment can be from a pull request. The build that is released is the commit on main.
    commit: (release_commit ?? git_sha).slice(0, 7),
    scores: JSON.parse(scores),
    release: release
      ? { state: release as Release['state'], approvedBy: approved_by, approvedAt: approved_at, deployedAt: deployed_at }
      : null,
  };
}

async function gateDecisions(agent: Agent): Promise<Pick<Entry, 'certification' | 'deployed' | 'latest'>> {
  const experiments = await get<Experiment[]>('/api/v1/sessions', {
    reference_dataset: agent.datasetId,
    sort_by: 'start_time',
    sort_by_desc: 'true',
    limit: '50',
  });
  const certified = experiments.find((e) => marks(e).certified === 'true');
  const deployed = experiments.find((e) => marks(e).release === 'deployed');
  const gated = experiments.find((e) => marks(e).gate);
  // The gate writes the scores on an experiment only when it certifies the build. For each other build,
  // read them from the experiment's feedback statistics.
  const stats = gated
    ? await get<RunStats>(`/api/v1/sessions/${gated.id}`, { include_stats: 'true' }).catch(() => ({}) as RunStats)
    : ({} as RunStats);
  const scores = Object.fromEntries(
    Object.entries(stats.feedback_stats ?? {})
      .filter(([, stat]) => stat.avg !== null)
      .map(([key, stat]) => [key, stat.avg as number])
  );
  return {
    certification: certified ? certification(certified) : null,
    deployed: deployed ? certification(deployed) : null,
    latest: gated
      ? {
          experimentId: gated.id,
          at: gated.start_time,
          commit: marks(gated).git_sha,
          branch: marks(gated).git_ref ?? 'main',
          passed: marks(gated).gate === 'passed',
          blockedBy: JSON.parse(marks(gated).blocked_by ?? '[]'),
          scores,
        }
      : null,
  };
}

// The alerts on a project that watch a feedback score, by feedback key. An alert names its key in its filter.
// The list call is not in LangSmith's API reference, and an item can hold the rule under `rule`.
// A viewer who cannot read runs cannot list alerts. That viewer sees no alerts.
async function alerts(projectId: string): Promise<Record<string, Alert>> {
  type Listed = { session_alert_rules: (AlertRule | { rule: AlertRule })[] | null };
  const listed = await get<Listed>(`/api/v1/platform/alerts/${projectId}`).catch(() => null);
  const watched: Record<string, Alert> = {};
  for (const item of listed?.session_alert_rules ?? []) {
    const rule = 'rule' in item ? item.rule : item;
    const key = rule.filter?.match(/eq\(feedback_key, "([^"]+)"\)/)?.[1];
    if (rule.attribute === 'feedback_score' && key && rule.threshold !== undefined) {
      watched[key] = { operator: rule.operator, threshold: rule.threshold, windowMinutes: rule.window_minutes };
    }
  }
  return watched;
}

// The scores of the production runs in the drift window. A score needs no trace content.
async function production(agent: Agent): Promise<Production> {
  const since = new Date(Date.now() - DRIFT_WINDOW_DAYS * 24 * 60 * 60 * 1000).toISOString();
  const stats = (await window.langsmith.call('POST /api/v1/runs/stats', {
    body: { session: [agent.productionProjectId], is_root: true, start_time: since },
  })) as RunStats;
  const scores: Production['scores'] = {};
  for (const [key, stat] of Object.entries(stats.feedback_stats ?? {})) {
    if (stat.avg !== null) scores[key] = { avg: stat.avg, n: stat.n };
  }
  return { scores, alerts: await alerts(agent.productionProjectId) };
}

// Who is signed in, for the approval record: the viewer's LangSmith user ID. LangSmith's audit log is
// the authority on who approved. An API key has no user, so under `langsmith apps dev` the record names no person.
async function viewer(): Promise<string> {
  const userId = await get<string>('/api/v1/me/ls_user_id').catch(() => null);
  return userId ?? 'a signed-in user (refer to the audit log)';
}

// The email of each user ID. An app cannot read the list of members. LangSmith gives an app this lookup
// so that it can show a person in place of an ID. An ID with no result stays as it is.
async function emails(userIds: string[]): Promise<Record<string, string>> {
  if (userIds.length === 0) return {};
  type Found = { user_infos: Record<string, { email: string }> };
  const found = (await window.langsmith
    .call('POST /workspaces/current/users/info', { body: { ls_user_ids: userIds } })
    .catch(() => ({ user_infos: {} }))) as Found;
  return Object.fromEntries(Object.entries(found.user_infos).map(([id, user]) => [id, user.email]));
}

const USER_ID = /[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}/;

// Approve a certified build for Production. The update needs permission on the experiment,
// so LangSmith decides who can approve. An update writes the whole metadata, so read it again first.
export async function approve(experimentId: string): Promise<void> {
  const metadata = marks(await get<Experiment>(`/api/v1/sessions/${experimentId}`));
  if (metadata.release !== 'awaiting approval') {
    throw new Error('This build is not awaiting approval now. Load the page again.');
  }
  const approval = { release: 'approved', approved_by: await viewer(), approved_at: new Date().toISOString() };
  await window.langsmith.call(`PATCH /api/v1/sessions/${experimentId}`, {
    body: { extra: { metadata: { ...metadata, ...approval } } },
  });
}

// An alert that LangSmith fired. A LangSmith alert keeps no record of itself, so each alert adds a row
// to the alert log, the dataset `pantheon-alerts` (terraform/alerts.tf). The row's creation time is when it fired.
export type Fired = { id: string; agent: string; check: string; below: number; windowMinutes: number; at: string };
type LogRow = { id: string; created_at: string; inputs: { agent: string; check: string; below: number; window_minutes: number } };

// The latest alerts, newest first. A viewer who cannot read the alert log sees none.
export async function firedAlerts(): Promise<Fired[]> {
  const [log] = await get<{ id: string }[]>('/api/v1/datasets', { name: 'pantheon-alerts' }).catch(() => []);
  if (!log) return [];
  const rows = await get<LogRow[]>('/api/v1/examples', { dataset: log.id, order: 'recently_created', limit: '100' }).catch(() => []);
  return rows.map(({ id, created_at, inputs }) => ({
    id,
    agent: inputs.agent,
    check: inputs.check,
    below: inputs.below,
    windowMinutes: inputs.window_minutes,
    at: created_at,
  }));
}

export async function loadRegistry(): Promise<Entry[]> {
  const { items } = await get<{ items: LangSmithAgent[] }>('/api/v1/agents', { page_size: '100' });
  const entries: Entry[] = [];
  for (const item of items) {
    // One agent at a time. Parallel calls reach the rate limit sooner.
    const agent = await registered(item);
    if (!agent) continue;
    entries.push({ agent, ...(await gateDecisions(agent)), production: await production(agent) });
  }
  // An approval record holds the approver's user ID. Show the email in its place.
  const releases = entries
    .flatMap(({ certification, deployed }) => [certification?.release, deployed?.release])
    .filter((release): release is Release => release != null);
  const approverId = (release: Release) => release.approvedBy?.match(USER_ID)?.[0];
  const email = await emails([...new Set(releases.map(approverId).filter((id): id is string => id !== undefined))]);
  for (const release of releases) {
    release.approvedBy = email[approverId(release) ?? ''] ?? release.approvedBy;
  }
  return entries.sort((a, b) => a.agent.tier - b.agent.tier || a.agent.name.localeCompare(b.agent.name));
}

// A production score that is this far below the certified score, over this many days, needs recertification.
// These values must match `drift` in the platform's policy/policy.yaml.
export const DRIFT_TOLERANCE = 0.05;
export const DRIFT_WINDOW_DAYS = 7;

export function drifted(entry: Entry): string[] {
  const certified = entry.certification?.scores ?? {};
  return Object.keys(certified).filter(
    (key) => entry.production.scores[key] && certified[key] - entry.production.scores[key].avg > DRIFT_TOLERANCE
  );
}
