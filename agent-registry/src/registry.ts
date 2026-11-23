// Reads the registry from LangSmith with the viewer's own permissions.
//
// An agent is in the registry if its Production environment has a `Risk_Tier` tag
// (register.py sets it). The gate writes its decisions on the experiments of the
// agent's certification dataset (gate/certify.py), and the registry reads them there.
// The production scores come from the Production environment's feedback statistics, over all its runs.

export type Agent = {
  id: string;
  name: string;
  tier: number;
  datasetId: string;
  stagingProjectId: string;
  productionProjectId: string;
};

export type Certification = {
  experimentId: string;
  at: string;
  policy: string;
  commit: string;
  scores: Record<string, number>;
};

// The gate's latest decision. It can be newer than the certification: a blocked attempt, for example.
export type Attempt = { experimentId: string; at: string; commit: string; passed: boolean; blockedBy: string[] };

export type Production = { scores: Record<string, { avg: number; n: number }> };

export type Entry = {
  agent: Agent;
  certification: Certification | null;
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
type Project = { feedback_stats?: Record<string, { avg: number | null; n: number }> };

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

async function gateDecisions(agent: Agent): Promise<Pick<Entry, 'certification' | 'latest'>> {
  const experiments = await get<Experiment[]>('/api/v1/sessions', {
    reference_dataset: agent.datasetId,
    sort_by: 'start_time',
    sort_by_desc: 'true',
    limit: '50',
  });
  const marks = (e: Experiment) => e.extra?.metadata ?? {};
  const certified = experiments.find((e) => marks(e).certified === 'true');
  const gated = experiments.find((e) => marks(e).gate);
  return {
    certification: certified
      ? {
          experimentId: certified.id,
          at: certified.start_time,
          policy: marks(certified).policy_version,
          commit: marks(certified).git_sha,
          scores: JSON.parse(marks(certified).scores),
        }
      : null,
    latest: gated
      ? {
          experimentId: gated.id,
          at: gated.start_time,
          commit: marks(gated).git_sha,
          passed: marks(gated).gate === 'passed',
          blockedBy: JSON.parse(marks(gated).blocked_by ?? '[]'),
        }
      : null,
  };
}

async function production(agent: Agent): Promise<Production> {
  const project = await get<Project>(`/api/v1/sessions/${agent.productionProjectId}`, { include_stats: 'true' });
  const scores: Production['scores'] = {};
  for (const [key, stat] of Object.entries(project.feedback_stats ?? {})) {
    if (stat.avg !== null) scores[key] = { avg: stat.avg, n: stat.n };
  }
  return { scores };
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
  return entries.sort((a, b) => a.agent.tier - b.agent.tier || a.agent.name.localeCompare(b.agent.name));
}

// A production score that is this far below the certified score needs recertification.
// This value must match drift.tolerance in the platform's policy/policy.yaml.
export const DRIFT_TOLERANCE = 0.05;

export function drifted(entry: Entry): string[] {
  const certified = entry.certification?.scores ?? {};
  return Object.keys(certified).filter(
    (key) => entry.production.scores[key] && certified[key] - entry.production.scores[key].avg > DRIFT_TOLERANCE
  );
}
