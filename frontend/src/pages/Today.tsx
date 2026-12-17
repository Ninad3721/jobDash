import { useQuery } from "@tanstack/react-query";
import { Bell, Flame, TriangleAlert } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Empty, Page, Panel, Ring, StatusBadge } from "@/components/bits";
import { Heatmap } from "@/components/Heatmap";
import { JobCard } from "@/components/JobCard";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { type Application, api, type Counts, type Job, type Sources, type Stats } from "@/lib/api";
import { day, plural } from "@/lib/format";
import { FetchButton } from "@/pages/Jobs";

export default function Today() {
  const go = useNavigate();
  const stats = useQuery({ queryKey: ["stats"], queryFn: () => api<Stats>("/stats") });
  const counts = useQuery({ queryKey: ["counts"], queryFn: () => api<Counts>("/jobs/counts") });
  const top = useQuery({ queryKey: ["jobs", "top"], queryFn: () => api<{ items: Job[] }>("/jobs?limit=6") });
  const saved = useQuery({ queryKey: ["jobs", "saved-top"], queryFn: () => api<{ total: number; items: Job[] }>("/jobs?status=saved&limit=4") });
  const apps = useQuery({ queryKey: ["applications"], queryFn: () => api<Application[]>("/applications") });
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api<Sources>("/sources") });
  const s = stats.data;
  const due = (apps.data ?? []).filter((a) => a.due).slice(0, 6);
  const broken = (sources.data?.items ?? []).filter((x) => x.enabled && (x.status === "error" || x.status === "stopped"));
  if (!s) return <Page title="Today"><Skeleton className="h-64" /></Page>;
  const left = Math.max(0, s.goal - s.today);

  return (
    <Page title={day(s.date, { weekday: "long", day: "numeric", month: "long" })} actions={<FetchButton />}>
      <div className="space-y-5">
        <Panel>
          <div className="flex flex-col gap-6 lg:flex-row lg:items-center">
            <div className="flex items-center gap-5">
              <Ring value={s.today / s.goal} color="var(--primary)" size={116} stroke={11} label={`${s.today} of ${s.goal} applications today`}>
                <span className="block text-3xl font-semibold tabular-nums">{s.today}</span>
                <span className="text-xs text-muted-foreground">of {s.goal}</span>
              </Ring>
              <div className="space-y-1.5">
                <p className="text-lg leading-snug font-semibold">{left === 0 ? "Goal met today" : s.today === 0 ? `${s.goal} to go today` : `${left} more to reach your goal`}</p>
                <p className="flex items-center gap-1.5 text-sm">
                  <Flame className="size-4" style={{ color: s.streak ? "var(--st-interview)" : "var(--muted-foreground)" }} />
                  {s.streak ? `${s.streak}-day streak` : "Apply once to start a streak"}
                  {s.best_streak > s.streak && <span className="text-muted-foreground">(best {s.best_streak})</span>}
                </p>
                <p className="text-sm text-muted-foreground">{s.total} of {s.target} in total, {s.week} this week</p>
              </div>
            </div>
            <div className="min-w-0 lg:ml-auto"><Heatmap days={s.days} today={s.date} goal={s.goal} weeks={26} /></div>
          </div>
        </Panel>

        {broken.length > 0 && (
          <Link to="/settings?tab=sources" className="flex min-h-11 items-center gap-3 rounded-xl bg-[var(--warn-bg)] px-4 py-2.5 text-sm text-[var(--warn)]">
            <TriangleAlert className="size-4 shrink-0" />
            <span>{broken.map((b) => b.label).join(", ")} {broken.length === 1 ? "needs" : "need"} attention. See sources</span>
          </Link>
        )}

        <div className="grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] lg:items-start">
          <section className="space-y-3">
            <div className="flex items-baseline justify-between">
              <h2 className="font-semibold">Best new matches</h2>
              <Link to="/jobs" className="text-sm text-primary underline-offset-4 hover:underline">All {counts.data?.new ?? ""} new{counts.data?.fresh ? `, ${counts.data.fresh} in the last day` : ""}</Link>
            </div>
            {top.isLoading && <Skeleton className="h-40" />}
            {top.data?.items.length === 0 && (
              <Empty title={sources.data?.fetching ? "Finding your first jobs" : "No new jobs right now"}>{sources.data?.fetching ? "This takes a minute or two. The list fills in by itself." : "Try Fetch now, or add more roles and cities in Settings."}</Empty>
            )}
            <ul className="space-y-2">{top.data?.items.map((j) => <JobCard key={j.id} job={j} onOpen={() => go(`/jobs?open=${j.id}`)} />)}</ul>
          </section>
          <div className="space-y-5">
            <Panel title="Follow up today">
              {due.length === 0 ? <p className="text-sm text-muted-foreground">Nothing due. Reminders appear 7 days after you apply.</p> : (
                <ul className="-my-2 divide-y">
                  {due.map((a) => (
                    <li key={a.id}>
                      <Link to={`/tracker?open=${a.id}`} className="flex min-h-12 items-center gap-3 py-2">
                        <Bell className="size-4 shrink-0 text-[var(--st-interview)]" />
                        <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{a.role}</span><span className="block truncate text-xs text-muted-foreground">{a.company}, {a.next_action || "Follow up"}</span></span>
                        <StatusBadge status={a.status} />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </Panel>
            <Panel title="Saved to apply" hint={saved.data?.total ? `${plural(saved.data.total, "job")} waiting` : undefined}>
              {saved.data?.items.length ? (
                <ul className="-my-1 divide-y">
                  {saved.data.items.map((j) => (
                    <li key={j.id}><Link to={`/jobs?status=saved&open=${j.id}`} className="flex min-h-12 items-center justify-between gap-3 py-2 text-sm">
                      <span className="min-w-0"><span className="block truncate font-medium">{j.title}</span><span className="block truncate text-xs text-muted-foreground">{j.company}</span></span>
                      <span className="tabular-nums">{j.score}%</span>
                    </Link></li>
                  ))}
                </ul>
              ) : <p className="text-sm text-muted-foreground">Swipe right on a job, or press S, to save it here.</p>}
              {!!saved.data?.total && <Link to="/jobs?status=saved" className={buttonVariants({ variant: "outline", className: "mt-3 w-full" })}>Open saved jobs</Link>}
            </Panel>
          </div>
        </div>
      </div>
    </Page>
  );
}
