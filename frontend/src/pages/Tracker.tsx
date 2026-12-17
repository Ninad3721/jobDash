import { useMutation, useQuery } from "@tanstack/react-query";
import { Bell, Download, Kanban, Mail, Plus, Table, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useRefresh } from "@/components/ApplyFlow";
import { Empty, Field, matchColor, Note, Page, StatusBadge } from "@/components/bits";
import { Button, buttonVariants } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { type Application, api, type Doc, type Status } from "@/lib/api";
import { day, STATUSES } from "@/lib/format";
import { cn } from "@/lib/utils";

const SELECT = "h-9 rounded-lg border border-input bg-card px-2 text-sm";

function StatusPicker({ app, onChange }: { app: Application; onChange: (s: Status) => void }) {
  return (
    <select aria-label={`Status of ${app.role}`} value={app.status} onChange={(e) => onChange(e.target.value as Status)} className={SELECT}
      style={{ borderColor: `var(--st-${app.status})` }}>
      {STATUSES.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
    </select>
  );
}

const Hint = ({ a }: { a: Application }) =>
  a.due ? <span className="inline-flex items-center gap-1 text-xs font-medium text-[var(--st-interview)]"><Bell className="size-3" />{a.next_action || "Follow up"} due</span>
  : a.maybe_ghosted ? <span className="text-xs text-muted-foreground">Quiet for {a.quiet_days} days</span>
  : a.next_action_on && a.quiet_days !== null ? <span className="text-xs text-muted-foreground">{a.next_action || "Next"}, {day(a.next_action_on)}</span>
  : null;

export default function Tracker() {
  const [params, setParams] = useSearchParams();
  const refresh = useRefresh();
  const [view, setView] = useState<"table" | "board">(() => (localStorage.getItem("tracker-view") as "board") ?? "table");
  const [filter, setFilter] = useState<Status | "">("");
  const [search, setSearch] = useState("");
  const [adding, setAdding] = useState(false);
  const [over, setOver] = useState<Status | null>(null);
  const apps = useQuery({ queryKey: ["applications"], queryFn: () => api<Application[]>("/applications") });
  const patch = useMutation({
    mutationFn: ({ id, ...body }: { id: number } & Partial<Application>) => api(`/applications/${id}`, "PATCH", body),
    onSuccess: refresh,
    onError: (e) => toast.error(e.message),
  });
  const all = apps.data ?? [];
  const term = search.toLowerCase();
  const found = all.filter((a) => `${a.role} ${a.company} ${a.location} ${a.contact_name}`.toLowerCase().includes(term));
  const rows = found.filter((a) => !filter || a.status === filter);
  const openId = Number(params.get("open")) || null;
  const open = all.find((a) => a.id === openId);
  const show = (id: number | null) => setParams(id ? { open: String(id) } : {}, { replace: true });
  const choose = (v: "table" | "board") => { setView(v); localStorage.setItem("tracker-view", v); };
  const quiet = all.filter((a) => a.maybe_ghosted);

  return (
    <Page title="Tracker" className={view === "board" ? "max-w-none" : "max-w-7xl"} actions={
      <>
        <div className="flex rounded-lg border bg-card p-0.5">
          <Button variant={view === "table" ? "secondary" : "ghost"} aria-pressed={view === "table"} onClick={() => choose("table")}><Table />List</Button>
          <Button variant={view === "board" ? "secondary" : "ghost"} aria-pressed={view === "board"} onClick={() => choose("board")}><Kanban />Board</Button>
        </div>
        <a href="/api/applications/export.csv" className={buttonVariants({ variant: "outline", size: "lg" })}><Download />CSV</a>
        <Button size="lg" onClick={() => setAdding(true)}><Plus />Add</Button>
      </>
    }>
      {quiet.length > 0 && (
        <div className="mb-4"><Note>
          {quiet.length === 1 ? "1 application has" : `${quiet.length} applications have`} been quiet for 30 days.{" "}
          <button type="button" className="min-h-8 font-medium underline" onClick={() => Promise.all(quiet.map((a) => api(`/applications/${a.id}`, "PATCH", { status: "ghosted" }))).then(refresh, (e) => toast.error(e.message))}>Mark as ghosted</button>
        </Note></div>
      )}
      <div className="mb-4 flex flex-col gap-2 md:flex-row md:items-center">
        <Input type="search" aria-label="Search applications" placeholder="Search role, company or contact" value={search} onChange={(e) => setSearch(e.target.value)} className="h-10 bg-card md:max-w-72" />
        {view === "table" && (
          <div className="flex gap-1 overflow-x-auto pb-1 md:pb-0">
            {[{ key: "" as const, label: "All" }, ...STATUSES].map((s) => (
              <button key={s.key} type="button" aria-pressed={filter === s.key} onClick={() => setFilter(s.key)}
                className={cn("flex h-9 shrink-0 items-center gap-1.5 rounded-full border px-3 text-sm", filter === s.key ? "border-foreground bg-card font-medium" : "border-transparent text-muted-foreground hover:bg-muted")}>
                {s.key && <span className="size-2 rounded-full" style={{ background: `var(--st-${s.key})` }} />}
                {s.label}<span className="text-xs tabular-nums">{s.key ? found.filter((a) => a.status === s.key).length : found.length}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      {apps.isLoading && <Skeleton className="h-64" />}
      {apps.error && <Empty title={apps.error.message} />}
      {apps.data && all.length === 0 && <Empty title="No applications yet" action={<Button onClick={() => setAdding(true)}>Add one by hand</Button>}>Apply to a job and confirm it. It lands here with the description, match score and a follow-up date.</Empty>}

      {view === "table" && rows.length > 0 && (
        <>
          <div className="hidden overflow-x-auto rounded-xl border bg-card md:block">
            <table className="w-full text-sm">
              <thead className="border-b text-left text-muted-foreground"><tr>{["Role", "Status", "Applied", "Match", "Source", "CV sent", "Next"].map((h) => <th key={h} scope="col" className="px-4 py-2.5 font-medium whitespace-nowrap">{h}</th>)}</tr></thead>
              <tbody className="divide-y">
                {rows.map((a) => (
                  <tr key={a.id} className="hover:bg-muted/50">
                    <td className="max-w-72 px-4 py-2.5"><button type="button" className="block w-full text-left" onClick={() => show(a.id)}><span className="block truncate font-medium hover:underline">{a.role}</span><span className="block truncate text-muted-foreground">{[a.company, a.location].filter(Boolean).join(", ")}</span></button></td>
                    <td className="px-4 py-2.5"><StatusPicker app={a} onChange={(status) => patch.mutate({ id: a.id, status })} /></td>
                    <td className="px-4 py-2.5 whitespace-nowrap">{day(a.applied_on) || "Not yet"}</td>
                    <td className="px-4 py-2.5 tabular-nums">{a.match !== null && <span className="inline-flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ background: matchColor(a.match) }} />{a.match}%</span>}</td>
                    <td className="px-4 py-2.5 whitespace-nowrap">{a.source_label}</td>
                    <td className="max-w-44 truncate px-4 py-2.5">{a.document_label}</td>
                    <td className="px-4 py-2.5 whitespace-nowrap"><Hint a={a} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="space-y-2 md:hidden">
            {rows.map((a) => (
              <li key={a.id}><button type="button" onClick={() => show(a.id)} className="w-full rounded-xl border bg-card p-3.5 text-left">
                <span className="flex items-start justify-between gap-3"><span className="min-w-0"><span className="line-clamp-2 font-medium">{a.role}</span><span className="block truncate text-sm">{a.company}</span></span><StatusBadge status={a.status} /></span>
                <span className="mt-2 flex items-center justify-between gap-3 text-xs text-muted-foreground"><span>{a.applied_on ? `Applied ${day(a.applied_on)}` : "Not applied yet"} on {a.source_label}</span><Hint a={a} /></span>
              </button></li>
            ))}
          </ul>
        </>
      )}
      {view === "table" && all.length > 0 && rows.length === 0 && <Empty title="No applications match" />}

      {view === "board" && all.length > 0 && (
        <div className="flex snap-x gap-3 overflow-x-auto pb-4">
          {STATUSES.map((s) => {
            const cards = found.filter((a) => a.status === s.key);
            return (
              <section key={s.key} aria-label={s.label} onDragOver={(e) => { e.preventDefault(); setOver(s.key); }} onDragLeave={() => setOver(null)}
                onDrop={(e) => { e.preventDefault(); setOver(null); const id = Number(e.dataTransfer.getData("text/plain")); if (id) patch.mutate({ id, status: s.key }); }}
                className={cn("w-64 shrink-0 snap-start rounded-xl bg-muted p-2 transition-shadow", over === s.key && "ring-2 ring-ring")}>
                <h2 className="mb-2 flex items-center gap-2 border-t-3 px-1 pt-2 text-sm font-semibold" style={{ borderColor: `var(--st-${s.key})` }}>{s.label}<span className="font-normal text-muted-foreground tabular-nums">{cards.length}</span></h2>
                <ul className="max-h-[62dvh] min-h-16 space-y-2 overflow-y-auto">
                  {cards.map((a) => (
                    <li key={a.id} draggable onDragStart={(e) => e.dataTransfer.setData("text/plain", String(a.id))} className="cursor-grab space-y-2 rounded-lg border bg-card p-3 active:cursor-grabbing">
                      <button type="button" onClick={() => show(a.id)} className="block w-full text-left"><span className="line-clamp-2 text-sm font-medium">{a.role}</span><span className="block truncate text-sm text-muted-foreground">{a.company}</span></button>
                      <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground"><span>{day(a.applied_on)}</span>{a.match !== null && <span className="tabular-nums">{a.match}%</span>}</div>
                      <Hint a={a} />
                      <div className="md:hidden"><StatusPicker app={a} onChange={(status) => patch.mutate({ id: a.id, status })} /></div>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
        </div>
      )}

      <Sheet open={!!open} onOpenChange={(o) => { if (!o) show(null); }}>
        <SheetContent className="w-full! overflow-y-auto sm:max-w-lg!">
          <SheetTitle className="sr-only">Application details</SheetTitle>
          {open && <Details key={open.id} app={open} save={(body) => patch.mutate({ id: open.id, ...body })} close={() => show(null)} />}
        </SheetContent>
      </Sheet>
      <AddDialog open={adding} close={() => setAdding(false)} />
    </Page>
  );
}

function Details({ app, save, close }: { app: Application; save: (b: Partial<Application>) => void; close: () => void }) {
  const refresh = useRefresh();
  const docs = useQuery({ queryKey: ["documents"], queryFn: () => api<Doc[]>("/documents") });
  const full = useQuery({ queryKey: ["application", app.id], queryFn: () => api<Application & { description: string }>(`/applications/${app.id}`), enabled: app.has_description });
  const [sure, setSure] = useState(false);
  const text = (key: "salary" | "contact_name" | "contact_email" | "next_action" | "location") => ({
    defaultValue: app[key], onBlur: (e: { target: { value: string } }) => { if (e.target.value !== app[key]) save({ [key]: e.target.value }); },
  });
  return (
    <div className="space-y-5 p-5">
      <header className="space-y-1 pr-8">
        <h2 className="text-lg leading-snug font-semibold">{app.role}</h2>
        <p className="text-sm">{app.company}</p>
        {app.url && <a href={app.url} target="_blank" rel="noreferrer" className="text-sm text-primary underline underline-offset-2">Open the posting</a>}
      </header>
      <div className="flex flex-wrap items-center gap-3"><StatusPicker app={app} onChange={(status) => save({ status })} />{app.match !== null && <span className="text-sm">{app.match}% match</span>}<span className="text-sm text-muted-foreground">{app.source_label}</span></div>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Applied on"><Input type="date" defaultValue={app.applied_on ?? ""} onChange={(e) => save({ applied_on: e.target.value || null })} /></Field>
        <Field label="Salary"><Input {...text("salary")} /></Field>
        <Field label="Next step"><Input {...text("next_action")} placeholder="Follow up" /></Field>
        <Field label="Due"><Input type="date" defaultValue={app.next_action_on ?? ""} onChange={(e) => save({ next_action_on: e.target.value || null })} /></Field>
        <Field label="Contact"><Input {...text("contact_name")} /></Field>
        <Field label="Contact email"><Input type="email" {...text("contact_email")} /></Field>
      </div>
      {app.contact_email && <a href={`https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(app.contact_email)}&su=${encodeURIComponent(`Following up: ${app.role}`)}`} target="_blank" rel="noreferrer" className={buttonVariants({ variant: "outline" })}><Mail />Write to {app.contact_name || "contact"}</a>}
      <Field label="CV sent">
        <NativeSelect className="w-full" value={app.document_id ?? ""} onChange={(e) => save({ document_id: Number(e.target.value) || null })}>
          <NativeSelectOption value="">Not recorded</NativeSelectOption>
          {docs.data?.filter((d) => d.status !== "queued").map((d) => <NativeSelectOption key={d.id} value={d.id}>{d.label}</NativeSelectOption>)}
        </NativeSelect>
      </Field>
      <Field label="Notes"><Textarea rows={4} defaultValue={app.notes} onBlur={(e) => e.target.value !== app.notes && save({ notes: e.target.value })} /></Field>
      <section>
        <h3 className="mb-2 text-sm font-medium">History</h3>
        <ol className="space-y-1.5">{app.events.map((e, i) => <li key={i} className="flex items-center gap-3 text-sm"><StatusBadge status={e.status} /><span className="text-muted-foreground">{new Date(e.at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}</span></li>)}</ol>
      </section>
      {full.data?.description && <details className="rounded-lg border p-3 text-sm"><summary className="cursor-pointer font-medium">Saved job description</summary><p className="mt-2 leading-relaxed break-words whitespace-pre-line">{full.data.description}</p></details>}
      <div className="border-t pt-4">
        {sure
          ? <div className="flex flex-wrap items-center gap-2 text-sm"><span>Remove this application and its history?</span><Button variant="destructive" onClick={() => api(`/applications/${app.id}`, "DELETE").then(() => { close(); refresh(); }, (e) => toast.error(e.message))}>Remove</Button><Button variant="ghost" onClick={() => setSure(false)}>Keep</Button></div>
          : <Button variant="ghost" onClick={() => setSure(true)}><Trash2 />Remove application</Button>}
      </div>
    </div>
  );
}

function AddDialog({ open, close }: { open: boolean; close: () => void }) {
  const refresh = useRefresh();
  const add = useMutation({
    mutationFn: (body: object) => api("/applications", "POST", body),
    onSuccess: () => { refresh(); close(); toast.success("Added to your tracker"); },
    onError: (e) => toast.error(e.message),
  });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    add.mutate({ ...f, applied_on: f.applied_on || null });
  };
  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) close(); }}>
      <DialogContent>
        <DialogHeader><DialogTitle>Add an application</DialogTitle></DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <Field label="Job title"><Input name="role" required /></Field>
          <Field label="Company"><Input name="company" /></Field>
          <Field label="Link"><Input name="url" type="url" placeholder="https://" /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Status"><NativeSelect name="status" className="w-full" defaultValue="applied">{STATUSES.map((s) => <NativeSelectOption key={s.key} value={s.key}>{s.label}</NativeSelectOption>)}</NativeSelect></Field>
            <Field label="Applied on" hint="Empty means today"><Input name="applied_on" type="date" /></Field>
          </div>
          <DialogFooter><Button type="submit" size="lg" disabled={add.isPending}>Add application</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
