/** Typed API client for the playground backend (cookies handle auth). */

const BASE = `${import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000"}/api`;

async function errorMessage(res: Response): Promise<string> {
  const text = await res.text();
  try {
    const { detail } = JSON.parse(text);
    return typeof detail === "string" ? detail : text;
  } catch {
    return text;
  }
}

async function request<T>(path: string, opts: RequestInit = {}): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    credentials: "include",
    ...opts,
  });
  if (!res.ok) throw new Error(await errorMessage(res));
  return res.json() as Promise<T>;
}

// ── Auth ──────────────────────────────────────────────────────────────────────

export interface User {
  id: number;
  email: string;
}

export async function requestMagicLink(email: string): Promise<void> {
  await request("/auth/request-link", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
  });
}

export async function verifyMagicLink(token: string): Promise<User> {
  const res = await request<{ user: User }>(`/auth/verify?token=${encodeURIComponent(token)}`);
  return res.user;
}

export async function getCurrentUser(): Promise<User | null> {
  try {
    const res = await request<{ user: User }>("/auth/me");
    return res.user;
  } catch {
    return null;
  }
}

export async function logout(): Promise<void> {
  await request("/auth/logout", { method: "POST" });
}

// ── Experiments ───────────────────────────────────────────────────────────────

export type ExperimentType = "mmm" | "holdout_design" | "holdout_result";
export type ExperimentState = "designed" | "completed";

export interface ExperimentSummary {
  id: string;
  name: string;
  type: ExperimentType;
  state: ExperimentState;
  parent_id: string | null;
  is_public: number;
  created_at: number;
  updated_at: number;
}

export interface Experiment extends ExperimentSummary {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  payload: any;
  user_id: number;
}

export async function listExperiments(): Promise<ExperimentSummary[]> {
  const res = await request<{ experiments: ExperimentSummary[] }>("/experiments");
  return res.experiments;
}

export async function getExperiment(id: string): Promise<Experiment> {
  const res = await request<{ experiment: Experiment }>(`/experiments/${id}`);
  return res.experiment;
}

export async function updateExperiment(
  id: string,
  patch: { name?: string; is_public?: boolean }
): Promise<Experiment> {
  const res = await request<{ experiment: Experiment }>(`/experiments/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  return res.experiment;
}

export async function deleteExperiment(id: string): Promise<void> {
  await request(`/experiments/${id}`, { method: "DELETE" });
}

// ── Holdout — design ──────────────────────────────────────────────────────────

export interface HoldoutDesignConfig {
  name: string;
  n_treated: number;
  duration_weeks: number;
  expected_lift_pct: number;
  significance_level: number;
  unit_column: string;
  family_column?: string;
  treated_units?: string[];
}

export async function designHoldout(
  baselineFile: File,
  config: HoldoutDesignConfig
): Promise<Experiment> {
  const form = new FormData();
  form.append("baseline_file", baselineFile);
  form.append("req", JSON.stringify(config));
  const res = await fetch(`${BASE}/holdout/design`, {
    method: "POST",
    body: form,
    credentials: "include",
  });
  if (!res.ok) throw new Error(await errorMessage(res));
  const body = await res.json();
  return body.experiment;
}

// ── Holdout — analyze ─────────────────────────────────────────────────────────

export interface HoldoutAnalyzeConfig {
  parent_id: string;
  pre_period_end: string;
  post_period_start: string;
  treated_units: string[];
  spend_change?: number;
  unit_column: string;
  family_column?: string;
}

export async function analyzeHoldout(
  experimentFile: File,
  config: HoldoutAnalyzeConfig
): Promise<Experiment> {
  const form = new FormData();
  form.append("experiment_file", experimentFile);
  form.append("req", JSON.stringify(config));
  const res = await fetch(`${BASE}/holdout/analyze`, {
    method: "POST",
    body: form,
    credentials: "include",
  });
  if (!res.ok) throw new Error(await errorMessage(res));
  const body = await res.json();
  return body.experiment;
}
