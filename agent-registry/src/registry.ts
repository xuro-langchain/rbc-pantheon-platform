// Reads the registry from LangSmith with the viewer's own permissions: the
// agents (mirrored into the `pantheon-registry` dataset by register.py), each
// agent's last certification, and its production scores.

export type Agent = {
  name: string;
  description: string;
  owner: string;
  source: string;
  tier: number;
  dataset_id: string;
  precert_project_id: string;
  production_project_id: string;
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

type Experiment = { id: string; start_time: string; extra?: { metadata?: Record<string, string> } };
type Project = { run_count?: number; feedback_stats?: Record<string, { avg: number | null; n: number }> };

const get = <T,>(path: string, params: Record<string, string> = {}) =>
  window.langsmith.call(`GET ${path}`, { params }) as Promise<T>;

async function certification(agent: Agent): Promise<Certification | null> {
  const experiments = await get<Experiment[]>('/api/v1/sessions', {
    reference_dataset: agent.dataset_id,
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
  const project = await get<Project>(`/api/v1/sessions/${agent.production_project_id}`, {
    include_stats: 'true',
  });
  const scores: Production['scores'] = {};
  for (const [key, stat] of Object.entries(project.feedback_stats ?? {})) {
    if (stat.avg !== null) scores[key] = { avg: stat.avg, n: stat.n };
  }
  return { runs: project.run_count ?? 0, scores };
}

export async function loadRegistry(): Promise<Entry[]> {
  const [registry] = await get<{ id: string }[]>('/api/v1/datasets', { name: 'pantheon-registry' });
  if (!registry) return [];
  const examples = await get<{ outputs: Agent }[]>('/api/v1/examples', { dataset: registry.id });
  const entries: Entry[] = [];
  for (const { outputs: agent } of examples) {
    // One agent at a time: parallel fan-out only trips the rate limit sooner.
    entries.push({ agent, certification: await certification(agent), production: await production(agent) });
  }
  return entries.sort((a, b) => a.agent.tier - b.agent.tier || a.agent.name.localeCompare(b.agent.name));
}

// A production score this far below the certified one calls for recertification (policy.yaml: drift.tolerance).
export const DRIFT_TOLERANCE = 0.05;

export function drifted(entry: Entry): string[] {
  const certified = entry.certification?.scores ?? {};
  return Object.keys(certified).filter(
    (key) => entry.production.scores[key] && certified[key] - entry.production.scores[key].avg > DRIFT_TOLERANCE
  );
}
