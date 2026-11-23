// Reads the registry from LangSmith with the viewer's own permissions.
//
// An agent is in the registry if its Production environment has a `Risk_Tier` tag
// (register.py sets it). The certification comes from the latest certified
// experiment on the agent's certification dataset (gate/certify.py marks it).
// The production scores come from the Production environment's feedback statistics.

export type Agent = {
  id: string;
  name: string;
  owner: string;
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

export type Production = { runs: number; scores: Record<string, { avg: number; n: number }> };

export type Entry = { agent: Agent; certification: Certification | null; production: Production };

type LangSmithAgent = {
  id: string;
  name: string;
  owner?: string;
  environments: { environment: string; tracer_session_id: string }[];
};
type ResourceTag = { key: string; values: { value: string }[] };
type Experiment = { id: string; start_time: string; extra?: { metadata?: Record<string, string> } };
type Project = { run_count?: number; feedback_stats?: Record<string, { avg: number | null; n: number }> };

const get = <T,>(path: string, params: Record<string, string> = {}) =>
  window.langsmith.call(`GET ${path}`, { params }) as Promise<T>;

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

  const [dataset] = await get<{ id: string }[]>('/api/v1/datasets', { name: `${agent.id}-certification` });
  if (!dataset) return null;

  return {
    id: agent.id,
    name: agent.name,
    owner: agent.owner ?? '—',
    tier: Number(tier),
    datasetId: dataset.id,
    stagingProjectId: staging,
    productionProjectId: production,
  };
}

async function certification(agent: Agent): Promise<Certification | null> {
  const experiments = await get<Experiment[]>('/api/v1/sessions', {
    reference_dataset: agent.datasetId,
    sort_by: 'start_time',
    sort_by_desc: 'true',
    limit: '50',
  });
  const certified = experiments.find((e) => e.extra?.metadata?.certified === 'true');
  if (!certified) return null;
  const meta = certified.extra!.metadata!;
  return {
    experimentId: certified.id,
    at: certified.start_time,
    policy: meta.policy_version,
    commit: meta.git_sha,
    scores: JSON.parse(meta.scores),
  };
}

async function production(agent: Agent): Promise<Production> {
  const project = await get<Project>(`/api/v1/sessions/${agent.productionProjectId}`, { include_stats: 'true' });
  const scores: Production['scores'] = {};
  for (const [key, stat] of Object.entries(project.feedback_stats ?? {})) {
    if (stat.avg !== null) scores[key] = { avg: stat.avg, n: stat.n };
  }
  return { runs: project.run_count ?? 0, scores };
}

export async function loadRegistry(): Promise<Entry[]> {
  const { items } = await get<{ items: LangSmithAgent[] }>('/api/v1/agents', { page_size: '100' });
  const entries: Entry[] = [];
  for (const item of items) {
    // One agent at a time. Parallel calls reach the rate limit sooner.
    const agent = await registered(item);
    if (!agent) continue;
    entries.push({ agent, certification: await certification(agent), production: await production(agent) });
  }
  return entries.sort((a, b) => a.agent.tier - b.agent.tier || a.agent.name.localeCompare(b.agent.name));
}

// A production score that is this far below the certified score needs recertification (policy.yaml: drift.tolerance).
export const DRIFT_TOLERANCE = 0.05;

export function drifted(entry: Entry): string[] {
  const certified = entry.certification?.scores ?? {};
  return Object.keys(certified).filter(
    (key) => entry.production.scores[key] && certified[key] - entry.production.scores[key].avg > DRIFT_TOLERANCE
  );
}
