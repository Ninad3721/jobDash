export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function api<T = unknown>(path: string, method = "GET", body?: unknown): Promise<T> {
  const form = body instanceof FormData;
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: { "X-JobDash": "1", ...(body && !form ? { "Content-Type": "application/json" } : {}) },
      body: form ? body : body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Can't reach the server. Check that it is running.", 0);
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    const detail = data?.detail;
    const message = Array.isArray(detail)
      ? detail.map((d: { loc: string[]; msg: string }) => `${d.loc.at(-1)}: ${d.msg}`).join(". ")
      : detail || `The server answered with error ${res.status}`;
    if (res.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event("signed-out"));
    throw new ApiError(message, res.status);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export type Status = "saved" | "applied" | "screening" | "interview" | "offer" | "rejected" | "ghosted";
export type Level = "core" | "good" | "learning";
export type Bullet = { id: string; text: string };
export type Entry = {
  id: string;
  kind: "experience" | "project" | "education" | "certification";
  title: string;
  org: string;
  start: string;
  end: string;
  bullets: Bullet[];
};
export type ProfileData = {
  name: string; email: string; phone: string; location: string;
  links: { label: string; url: string }[];
  headline: string; summary: string; years: number | null;
  roles: string[]; skills: { name: string; level: Level }[]; entries: Entry[];
  locations: string[]; work_modes: string[]; relocate: boolean; country: string; authorized: string[]; languages: string[];
  salary_min: number | null; currency: string; notice: string;
  avoid_companies: string[]; avoid_keywords: string[]; avoid_levels: string[];
};
export type Profile = { data: ProfileData; step: number; onboarded: boolean; has_cv: boolean };
export type Match = {
  parts: Record<"skills" | "experience" | "title" | "location" | "salary", number | null>;
  have: string[]; missing: string[]; notes: string[];
};
export type Job = {
  id: number; kind: "job" | "post"; title: string; company: string; location: string; work_mode: string; url: string;
  score: number; confidence: "high" | "medium" | "low"; match: Match; blocked: string; partial: boolean;
  salary_min: number | null; salary_max: number | null; currency: string; exp_min: number | null; exp_max: number | null;
  posted_at: string | null; first_seen: string; repost: boolean; status: string; poster_name: string; has_email: boolean;
  sources: { key: string; label: string; url: string }[];
};
export type JobDetail = Job & {
  description: string; poster_url: string; emails: string[]; application_id: number | null; domain: string; contacts_known: number;
  document: { id: number; status: string; note: string } | null; reuse: { id: number; label: string } | null;
};
export type Counts = {
  new: number; saved: number; skipped: number; filtered: number; fresh: number; sources: { key: string; label: string; count: number }[];
};
export type Application = {
  id: number; job_id: number | null; company: string; role: string; location: string; url: string; source: string; source_label: string;
  match: number | null; status: Status; applied_on: string | null; salary: string; contact_name: string; contact_email: string;
  document_id: number | null; document_label: string | null; next_action: string; next_action_on: string | null; notes: string;
  has_description: boolean; quiet_days: number | null; due: boolean; maybe_ghosted: boolean; events: { status: Status; at: string }[];
};
export type Group = { label: string; applied: number; replied: number; interview: number };
export type Stats = {
  today: number; date: string; goal: number; target: number; total: number; week: number; streak: number; best_streak: number; due: number;
  days: Record<string, number>; funnel: { label: string; count: number }[]; by_source: Group[]; by_cv: Group[];
};
export type Doc = {
  id: number; job_id: number | null; label: string; status: "queued" | "ready" | "blocked"; want_letter: boolean; has_letter: boolean;
  blocks: number; warnings: number; score: number | null; updated_at: string; note: string;
};
export type Content = {
  headline: string; summary: string; skills: string[]; entries: { id: string; bullets: { ref: string; text: string }[] }[]; letter: string[];
};
export type DocDetail = Doc & {
  content: Content; checks: { level: "block" | "warn" | "ok"; text: string; where: string }[]; job_title: string; job_company: string;
};
export type SourceItem = {
  key: string; label: string; via: "hermes" | "feed" | "email" | "manual" | "claude"; note: string; enabled: boolean;
  status: "idle" | "ok" | "error" | "stopped"; message: string; last_run: string | null; found: number; added: number;
};
export type Sources = {
  items: SourceItem[]; fetching: boolean; last_fetch: string | null; last_result: string; hermes_connected: boolean;
  hermes_seen: string | null; hermes_requested: boolean; email_ready: boolean;
};
export type Settings = {
  daily_goal: number; target: number; fetch_time: string; gmail: string; email_subject: string; email_body: string;
  hermes_consent: boolean; hermes_limit: number; imap_user: string; imap_label: string; providers: string[]; providers_paused: string[];
  secrets: Record<string, boolean>; provider_info: Record<string, { label: string; fields: string[]; url: string; note: string }>;
};
export type Mail = { to: string; subject: string; body: string; url: string };
export type ContactResult = {
  domain: string; cached: boolean; tried: { provider: string; result: string }[];
  contacts: { id: number; name: string; title: string; email: string; confidence: number | null; guess: boolean; provider: string; mail: Mail }[];
};
