import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ListChecks, Plus, RefreshCw, SlidersHorizontal } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useApply, useRefresh } from "@/components/ApplyFlow";
import { Empty, Page } from "@/components/bits";
import { JobCard } from "@/components/JobCard";
import JobPanel from "@/components/JobPanel";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type Counts, type Job, type Sources } from "@/lib/api";
import { plural } from "@/lib/format";
import { cn } from "@/lib/utils";

const TABS = [["new", "New"], ["saved", "Saved"], ["filtered", "Filtered"], ["skipped", "Skipped"]] as const;
type JobPage = { total: number; items: Job[] };

export function useWide() {
  const [wide, setWide] = useState(() => matchMedia("(min-width: 1024px)").matches);
  useEffect(() => {
    const media = matchMedia("(min-width: 1024px)");
    const change = () => setWide(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  return wide;
}

export function FetchButton() {
  const client = useQueryClient();
  const refresh = useRefresh();
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api<Sources>("/sources"), refetchInterval: (q) => (q.state.data?.fetching ? 3000 : false) });
  const busy = !!sources.data?.fetching;
  const was = useRef(false);
  useEffect(() => {
    if (was.current && !busy) { refresh(); toast.success(`Fetch finished: ${sources.data?.last_result}`); }
    was.current = busy;
  }, [busy, refresh, sources.data?.last_result]);
  const start = useMutation({ mutationFn: () => api("/sources/fetch", "POST"), onSuccess: () => client.invalidateQueries({ queryKey: ["sources"] }), onError: (e) => toast.error(e.message) });
  return <Button variant="outline" size="lg" disabled={busy || start.isPending} onClick={() => start.mutate()}><RefreshCw className={cn(busy && "animate-spin")} />{busy ? "Fetching..." : "Fetch now"}</Button>;
}

export default function Jobs() {
  const [params, setParams] = useSearchParams();
  const wide = useWide();
  const client = useQueryClient();
  const refresh = useRefresh();
  const { apply } = useApply();
  const [limit, setLimit] = useState(30);
  const [selected, setSelected] = useState<number[]>([]);
  const [selecting, setSelecting] = useState(false);
  const [filters, setFilters] = useState(false);
  const [search, setSearch] = useState(params.get("q") ?? "");

  const get = (key: string, fallback = "") => params.get(key) ?? fallback;
  const put = (patch: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) v ? next.set(k, v) : next.delete(k);
    setParams(next, { replace: true });
  };
  const status = get("status", "new");
  const query = new URLSearchParams({
    status, q: get("q"), source: get("source"), mode: get("mode"), min_score: get("min", "0"), days: get("days", "0"), sort: get("sort", "score"), limit: String(limit),
  }).toString();
  const list = useQuery({ queryKey: ["jobs", query], queryFn: () => api<JobPage>(`/jobs?${query}`), placeholderData: keepPreviousData });
  const counts = useQuery({ queryKey: ["counts"], queryFn: () => api<Counts>("/jobs/counts") });
  const items = list.data?.items ?? [];
  const wanted = Number(get("open")) || null;
  const openId = wanted ?? (wide ? items[0]?.id ?? null : null);

  useEffect(() => {
    const t = setTimeout(() => { if (search !== get("q")) put({ q: search, open: "" }); }, 300);
    return () => clearTimeout(t);
  });

  const act = useMutation({
    mutationFn: ({ ids, action }: { ids: number[]; action: string }) => api<{ done: number }>("/jobs/bulk", "POST", { ids, action }),
    onMutate: ({ ids, action }) => {
      if (action === "queue_cv") return;
      // Remove from the list straight away so the next job is ready to judge.
      const next = items[items.findIndex((j) => ids.includes(j.id)) + ids.length]?.id;
      client.setQueryData<JobPage>(["jobs", query], (old) => old && { total: old.total - ids.length, items: old.items.filter((j) => !ids.includes(j.id)) });
      if (wide) put({ open: next ? String(next) : "" });
      else put({ open: "" });
    },
    onSuccess: (r, { ids, action }) => {
      refresh();
      setSelected([]);
      setSelecting(false);
      if (action === "queue_cv") toast.success(`${plural(r.done, "CV")} queued. Run /tailor in Claude Code on your PC.`);
      else toast(action === "saved" ? "Saved" : action === "skipped" ? "Skipped" : "Moved back to New", { action: { label: "Undo", onClick: () => api("/jobs/bulk", "POST", { ids, action: status === "filtered" ? "new" : status }).then(refresh) } });
    },
    onError: (e) => { refresh(); toast.error(e.message); },
  });

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (e.ctrlKey || e.metaKey || e.altKey || el.closest("input, textarea, select, [role=dialog]") || !items.length) return;
      const at = Math.max(0, items.findIndex((j) => j.id === openId));
      const job = items[at];
      const k = e.key.toLowerCase();
      if (k === "j" || k === "k") {
        const to = items[Math.min(items.length - 1, Math.max(0, at + (k === "j" ? 1 : -1)))];
        put({ open: String(to.id) });
        document.getElementById(`job-${to.id}`)?.scrollIntoView({ block: "nearest" });
      } else if (k === "s") act.mutate({ ids: [job.id], action: "saved" });
      else if (k === "x") act.mutate({ ids: [job.id], action: "skipped" });
      else if (k === "a") apply(job);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });

  const one = (action: string) => openId && act.mutate({ ids: [openId], action });
  const active = ["source", "mode", "min", "days"].filter((k) => get(k)).length;
  const toggle = (id: number) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  return (
    <Page title="Jobs" className="max-w-7xl" actions={<><FetchButton /><Link to="/share" className={buttonVariants({ variant: "outline", size: "lg" })}><Plus />Add a job</Link></>}>
      <div className="mb-3 flex gap-1 overflow-x-auto" role="tablist" aria-label="Job lists">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={status === key} onClick={() => { put({ status: key === "new" ? "" : key, open: "" }); setSelected([]); setLimit(30); }}
            className={cn("flex h-10 shrink-0 items-center gap-2 rounded-lg px-3.5 text-sm font-medium", status === key ? "bg-foreground text-background" : "text-muted-foreground hover:bg-muted")}>
            {label}<span className="text-xs tabular-nums opacity-75">{counts.data?.[key] ?? ""}</span>
          </button>
        ))}
      </div>
      <div className="mb-4 space-y-2">
        <div className="flex gap-2">
          <Input type="search" aria-label="Search jobs" className="h-10 bg-card" placeholder="Search title, company, skill" value={search} onChange={(e) => setSearch(e.target.value)} />
          <Button variant="outline" className="h-10 lg:hidden" aria-expanded={filters} onClick={() => setFilters(!filters)}><SlidersHorizontal />Filters{active > 0 && ` (${active})`}</Button>
          <Button variant="outline" className="h-10" aria-pressed={selecting} onClick={() => { setSelecting(!selecting); setSelected([]); }}><ListChecks /><span className="hidden sm:inline">Select</span></Button>
        </div>
        <div className={cn("grid-cols-2 gap-2 sm:grid-cols-3 lg:grid lg:grid-cols-5", filters ? "grid" : "hidden")}>
          <Pick label="Match" value={get("min")} onChange={(min) => put({ min, open: "" })} options={[["", "Any match"], ["75", "75% and up"], ["55", "55% and up"], ["35", "35% and up"]]} />
          <Pick label="Source" value={get("source")} onChange={(source) => put({ source, open: "" })} options={[["", "All sources"], ...(counts.data?.sources ?? []).map((s) => [s.key, `${s.label} (${s.count})`] as [string, string])]} />
          <Pick label="Work mode" value={get("mode")} onChange={(mode) => put({ mode, open: "" })} options={[["", "Remote or office"], ["remote", "Remote"], ["hybrid", "Hybrid"], ["onsite", "On-site"]]} />
          <Pick label="Posted" value={get("days")} onChange={(days) => put({ days, open: "" })} options={[["", "Any time"], ["1", "Last 24 hours"], ["3", "Last 3 days"], ["7", "Last week"]]} />
          <Pick label="Sort" value={get("sort")} onChange={(sort) => put({ sort, open: "" })} options={[["", "Best match first"], ["date", "Newest first"]]} />
        </div>
      </div>

      <div className="lg:grid lg:grid-cols-[minmax(0,26rem)_1fr] lg:items-start lg:gap-5">
        <div className="lg:sticky lg:top-4 lg:max-h-[calc(100dvh-2rem)] lg:overflow-y-auto lg:pr-1">
          {list.error && <Empty title={list.error.message} action={<Button onClick={() => list.refetch()}>Try again</Button>} />}
          {list.isLoading && <div className="space-y-2">{[1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-32" />)}</div>}
          {list.data && items.length === 0 && (
            <Empty title={status === "new" && !active && !get("q") ? "You're all caught up" : "Nothing here"}>
              {status === "new" ? "New jobs arrive every day. You can also fetch now or loosen the filters." : status === "filtered" ? "Jobs that hit a deal-breaker show up here with the reason." : "Jobs you move here will show up in this list."}
            </Empty>
          )}
          <ul className="space-y-2">
            {items.map((job) => (
              <JobCard key={job.id} job={job} active={wide && job.id === openId} selecting={selecting} selected={selected.includes(job.id)}
                  onSelect={() => { setSelecting(true); toggle(job.id); }} onOpen={() => (selecting ? toggle(job.id) : put({ open: String(job.id) }))}
                  onSave={() => act.mutate({ ids: [job.id], action: "saved" })} onSkip={() => act.mutate({ ids: [job.id], action: "skipped" })} />
            ))}
          </ul>
          {list.data && list.data.total > items.length && (
            <Button variant="outline" size="lg" className="mt-3 w-full" disabled={list.isFetching} onClick={() => setLimit(limit + 30)}>Show more ({list.data.total - items.length} left)</Button>
          )}
        </div>
        {wide && (
          <div className="rounded-xl border bg-card">
            {openId ? <JobPanel key={openId} id={openId} onStatus={one} /> : <p className="p-10 text-center text-sm text-muted-foreground">Pick a job to see its details.</p>}
            {openId && <p className="border-t px-6 py-3 text-xs text-muted-foreground"><Keys k="J" /> <Keys k="K" /> next and previous, <Keys k="S" /> save, <Keys k="X" /> skip, <Keys k="A" /> apply</p>}
          </div>
        )}
      </div>

      {!wide && (
        <Sheet open={!!wanted} onOpenChange={(open) => { if (!open) put({ open: "" }); }}>
          <SheetContent side="bottom" className="data-[side=bottom]:h-[92dvh] gap-0 overflow-y-auto rounded-t-2xl">
            <SheetTitle className="sr-only">Job details</SheetTitle>
            <div className="pt-6">{wanted && <JobPanel id={wanted} onStatus={one} />}</div>
          </SheetContent>
        </Sheet>
      )}

      {selecting && (
        <div className="fixed inset-x-3 bottom-[calc(4.75rem+env(safe-area-inset-bottom))] z-40 mx-auto flex max-w-2xl flex-wrap items-center gap-2 rounded-xl bg-foreground p-2 pl-4 text-background shadow-lg md:bottom-5">
          <span className="mr-auto text-sm">{selected.length} selected</span>
          <Button variant="ghost" onClick={() => setSelected(selected.length === items.length ? [] : items.map((j) => j.id))}>{selected.length === items.length ? "None" : "All shown"}</Button>
          <Button variant="ghost" disabled={!selected.length} onClick={() => act.mutate({ ids: selected, action: "saved" })}>Save</Button>
          <Button variant="ghost" disabled={!selected.length} onClick={() => act.mutate({ ids: selected, action: "skipped" })}>Skip</Button>
          <Button disabled={!selected.length} onClick={() => act.mutate({ ids: selected, action: "queue_cv" })}>Queue CVs</Button>
        </div>
      )}
    </Page>
  );
}

const Keys = ({ k }: { k: string }) => <kbd className="rounded border bg-muted px-1.5 py-0.5 font-sans">{k}</kbd>;

function Pick({ label, value, options, onChange }: { label: string; value: string; options: [string, string][]; onChange: (v: string) => void }) {
  return (
    <NativeSelect aria-label={label} className="w-full bg-card" value={value} onChange={(e) => onChange(e.target.value)}>
      {options.map(([v, l]) => <NativeSelectOption key={v} value={v}>{l}</NativeSelectOption>)}
    </NativeSelect>
  );
}
