import type { Job, Status } from "./api";

export const STATUSES: { key: Status; label: string }[] = [
  { key: "saved", label: "Saved" }, { key: "applied", label: "Applied" }, { key: "screening", label: "Screening" },
  { key: "interview", label: "Interview" }, { key: "offer", label: "Offer" }, { key: "rejected", label: "Rejected" }, { key: "ghosted", label: "Ghosted" },
];
export const MODES: Record<string, string> = { remote: "Remote", hybrid: "Hybrid", onsite: "On-site" };

export function ago(iso: string | null): string {
  if (!iso) return "";
  const minutes = Math.max(0, (Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 60) return minutes < 2 ? "just now" : `${Math.floor(minutes)} min ago`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)}h ago`;
  const days = Math.floor(minutes / 1440);
  return days === 1 ? "yesterday" : days < 30 ? `${days} days ago` : `${Math.floor(days / 30)} mo ago`;
}

/** Formats a plain YYYY-MM-DD date without shifting it across time zones. */
export function day(iso: string | null, options: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" }): string {
  if (!iso) return "";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-GB", options);
}

export function salary(j: Pick<Job, "salary_min" | "salary_max" | "currency">): string {
  if (!j.salary_max) return "";
  const low = j.salary_min ?? j.salary_max;
  const inr = j.currency === "INR";
  const one = (n: number) => (inr ? `${+(n / 1e5).toFixed(1)}` : `${Math.round(n / 1000)}k`);
  const sign = { USD: "$", EUR: "€", GBP: "£", INR: "₹" }[j.currency] ?? `${j.currency} `;
  return `${sign}${low === j.salary_max ? one(low) : `${one(low)}-${one(j.salary_max)}`}${inr ? " LPA" : ""}`;
}

export function experience(j: Pick<Job, "exp_min" | "exp_max">): string {
  if (j.exp_min === null) return "";
  return j.exp_max ? `${j.exp_min}-${j.exp_max} yrs` : `${j.exp_min}+ yrs`;
}

export const percent = (part: number, whole: number) => (whole ? `${Math.round((100 * part) / whole)}%` : "0%");
export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
