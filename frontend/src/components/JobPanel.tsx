import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bookmark, Check, ExternalLink, EyeOff, FileText, Mail, Search } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { useApply, useRefresh } from "@/components/ApplyFlow";
import { Field, MatchRing, Note } from "@/components/bits";
import { copy } from "@/components/Connections";
import { JobMeta } from "@/components/JobCard";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { api, type ContactResult, type JobDetail, type Mail as MailDraft } from "@/lib/api";
import { ago } from "@/lib/format";

const PARTS = [["skills", "Skills"], ["experience", "Experience"], ["title", "Job title"], ["location", "Location"], ["salary", "Salary"]] as const;

export default function JobPanel({ id, onStatus }: { id: number; onStatus?: (status: "saved" | "skipped" | "new") => void }) {
  const { data: job, error } = useQuery({ queryKey: ["job", id], queryFn: () => api<JobDetail>(`/jobs/${id}`) });
  const { apply, log } = useApply();
  if (error) return <p className="p-6 text-sm">{error.message}</p>;
  if (!job) return <div className="space-y-3 p-5"><Skeleton className="h-7 w-2/3" /><Skeleton className="h-5 w-1/2" /><Skeleton className="h-40" /></div>;
  const ready = job.document?.status === "ready" ? job.document.id : null;
  const pending = { id: job.id, title: job.title, company: job.company, document_id: ready };

  return (
    <article className="space-y-6 p-4 md:p-6">
      <header className="flex gap-4">
        <div className="min-w-0 flex-1 space-y-1.5">
          <h2 className="text-xl leading-snug font-semibold tracking-tight">{job.title}</h2>
          <p>{job.company || "Company not stated"}</p>
          <JobMeta job={job} />
          <p className="text-sm text-muted-foreground">
            Found {ago(job.first_seen)} on{" "}
            {job.sources.map((s, i) => <span key={s.key + s.url}>{i > 0 && ", "}<a className="underline underline-offset-2" href={s.url} target="_blank" rel="noreferrer">{s.label}</a></span>)}
          </p>
        </div>
        <MatchRing score={job.score} size={60} />
      </header>

      <div className="flex flex-wrap gap-2">
        {job.application_id ? (
          <Link to={`/tracker?open=${job.application_id}`} className={buttonVariants({ size: "lg" })}><Check />Applied, open in tracker</Link>
        ) : (
          <>
            <Button size="lg" onClick={() => apply({ ...pending, url: job.url })}><ExternalLink />Apply</Button>
            <Button size="lg" variant="outline" onClick={() => log(pending)}><Check />I already applied</Button>
            {onStatus && (job.status === "saved"
              ? <Button size="lg" variant="outline" onClick={() => onStatus("new")}><Bookmark className="fill-current" />Saved</Button>
              : <Button size="lg" variant="outline" onClick={() => onStatus("saved")}><Bookmark />Save</Button>)}
            {onStatus && job.status !== "skipped" && <Button size="lg" variant="ghost" onClick={() => onStatus("skipped")}><EyeOff />Skip</Button>}
            {onStatus && job.status === "skipped" && <Button size="lg" variant="ghost" onClick={() => onStatus("new")}>Bring back</Button>}
          </>
        )}
      </div>

      {job.blocked && <Note tone="warn">Filtered out: {job.blocked}</Note>}

      <section className="space-y-3">
        <h3 className="font-semibold">Why {job.score}%</h3>
        <ul className="space-y-1 text-sm">{job.match.notes.map((n) => <li key={n}>{n}</li>)}</ul>
        <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
          {PARTS.map(([key, label]) => {
            const v = job.match.parts[key];
            return (
              <div key={key} className="grid grid-cols-[5.5rem_1fr_3.6rem] items-center gap-2 text-sm">
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="h-2 overflow-hidden rounded-full bg-[var(--heat-0)]"><span className="block h-full rounded-full bg-primary" style={{ width: `${v ?? 0}%` }} /></dd>
                <dd className="text-right tabular-nums">{v === null ? <span className="text-xs text-muted-foreground">not stated</span> : `${v}%`}</dd>
              </div>
            );
          })}
        </dl>
        {(job.match.have.length > 0 || job.match.missing.length > 0) && (
          <div className="flex flex-wrap gap-1.5">
            {job.match.have.map((s) => <span key={s} className="inline-flex items-center gap-1 rounded-full bg-accent px-2.5 py-1 text-xs font-medium text-accent-foreground"><Check className="size-3" />{s}</span>)}
            {job.match.missing.map((s) => <span key={s} className="rounded-full border border-dashed px-2.5 py-1 text-xs text-muted-foreground">{s}<span className="sr-only"> (not on your profile)</span></span>)}
          </div>
        )}
      </section>

      <CvSection job={job} />
      <ContactSection key={job.id} job={job} />

      <section className="space-y-2">
        <h3 className="font-semibold">Description</h3>
        {job.partial && <PasteDescription id={job.id} />}
        {job.description && <div className="max-w-prose text-sm leading-relaxed break-words whitespace-pre-line">{job.description}</div>}
      </section>
    </article>
  );
}

function PasteDescription({ id }: { id: number }) {
  const [text, setText] = useState("");
  const refresh = useRefresh();
  const save = useMutation({
    mutationFn: () => api(`/jobs/${id}/description`, "PUT", { description: text }),
    onSuccess: () => { refresh(); toast.success("Saved and scored again"); },
    onError: (e) => toast.error(e.message),
  });
  return (
    <div className="space-y-2 rounded-lg border p-3">
      <Field label="Only a short version was available" hint="Open the posting, copy its text and paste it here for a proper score and a better CV.">
        <Textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} />
      </Field>
      <Button variant="outline" disabled={text.trim().length < 20 || save.isPending} onClick={() => save.mutate()}>Save full text</Button>
    </div>
  );
}

function CvSection({ job }: { job: JobDetail }) {
  const [letter, setLetter] = useState(false);
  const refresh = useRefresh();
  const create = useMutation({
    mutationFn: (how: "queue" | "manual") => api("/documents", "POST", { job_id: job.id, how, letter }),
    onSuccess: (_, how) => { refresh(); toast.success(how === "queue" ? "Queued. Run /tailor in Claude Code on your PC." : "Draft created"); },
    onError: (e) => toast.error(e.message),
  });
  const doc = job.document;
  return (
    <section className="space-y-3 rounded-xl border p-4">
      <h3 className="flex items-center gap-2 font-semibold"><FileText className="size-4 text-primary" />CV for this job</h3>
      {doc?.status === "queued" && <p className="text-sm">Waiting for Claude. On your PC, open Claude Code in the project folder and run <code className="rounded bg-muted px-1">/tailor</code>.</p>}
      {doc && doc.status !== "queued" && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>{doc.status === "ready" ? "Your tailored CV is ready." : "Some lines don't match your profile and need fixing."}</span>
          <Link to={`/cvs/${doc.id}`} className={buttonVariants({ variant: "outline" })}>Open</Link>
          {doc.status === "ready" && <a href={`/api/documents/${doc.id}/resume.pdf`} className={buttonVariants({ variant: "outline" })}>Download PDF</a>}
        </div>
      )}
      {!doc && (
        <>
          {job.reuse && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span>Your CV for <b>{job.reuse.label}</b> already covers this job's skills.</span>
              <a href={`/api/documents/${job.reuse.id}/resume.pdf`} className={buttonVariants({ variant: "outline" })}>Use that one</a>
            </div>
          )}
          <div className="flex items-center gap-2 text-sm"><Switch checked={letter} onCheckedChange={setLetter} aria-label="Also write a cover letter" />Also write a cover letter</div>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" disabled={create.isPending} onClick={() => create.mutate("queue")}>Queue for Claude</Button>
            <Button variant="ghost" disabled={create.isPending} onClick={() => create.mutate("manual")}>Edit it myself</Button>
          </div>
        </>
      )}
    </section>
  );
}

function MailButton({ mail }: { mail: MailDraft }) {
  return (
    <span className="flex gap-1">
      <Button variant="ghost" onClick={() => copy(mail.to, "Email copied")}>Copy</Button>
      <a href={mail.url} target="_blank" rel="noreferrer" className={buttonVariants()}><Mail />Open in Gmail</a>
    </span>
  );
}

function ContactSection({ job }: { job: JobDetail }) {
  const client = useQueryClient();
  const [domain, setDomain] = useState(job.domain);
  const [name, setName] = useState(job.kind === "post" || job.poster_name.includes(" ") ? job.poster_name : "");
  const find = useMutation({
    mutationFn: (again: boolean) => api<ContactResult>(`/jobs/${job.id}/contacts`, "POST", { domain, name, again }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["credits"] }),
    onError: (e) => toast.error(e.message),
  });
  const direct = useMutation({
    mutationFn: (email: string) => api<MailDraft>(`/jobs/${job.id}/mail`, "POST", { email, name: job.poster_name }),
    onSuccess: (mail) => window.open(mail.url, "_blank", "noopener"),
    onError: (e) => toast.error(e.message),
  });
  const result = find.data;
  return (
    <section className="space-y-3 rounded-xl border p-4">
      <h3 className="flex items-center gap-2 font-semibold"><Mail className="size-4 text-primary" />Reach a person</h3>
      {job.poster_name && <p className="text-sm">Posted by {job.poster_url ? <a className="underline underline-offset-2" href={job.poster_url} target="_blank" rel="noreferrer">{job.poster_name}</a> : job.poster_name}</p>}
      {job.emails.map((e) => (
        <div key={e} className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <span className="break-all">{e} <span className="text-muted-foreground">(in the posting)</span></span>
          <Button onClick={() => direct.mutate(e)} disabled={direct.isPending}><Mail />Open in Gmail</Button>
        </div>
      ))}
      <form className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); find.mutate(false); }}>
        <Field label="Company website"><Input required value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="example.com" inputMode="url" autoCapitalize="none" /></Field>
        <Field label="Person (optional)"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Anyone who hires" /></Field>
        <Button type="submit" variant="outline" disabled={find.isPending}><Search />{find.isPending ? "Looking..." : "Find email"}</Button>
      </form>
      {result && (
        <div className="space-y-2">
          <ul className="divide-y">
            {result.contacts.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                <div className="min-w-0">
                  <p className="font-medium">{c.name || "Shared inbox"}{c.title && <span className="font-normal text-muted-foreground">, {c.title}</span>}</p>
                  <p className="break-all">{c.email}</p>
                  <p className="text-xs text-muted-foreground">{c.guess ? "Guess from the company's usual address style, so it may bounce" : `${c.confidence !== null ? `${c.confidence}% sure, ` : ""}from ${c.provider}`}</p>
                </div>
                <MailButton mail={c.mail} />
              </li>
            ))}
          </ul>
          {result.contacts.length === 0 && (
            <p className="text-sm">
              {result.tried.length ? "No one was found at that address." : <>No email finder is set up yet. <Link className="underline" to="/settings?tab=email">Add a free key</Link>.</>}
            </p>
          )}
          <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
            {result.cached ? "Saved result, no credits used." : result.tried.map((t) => `${t.provider}: ${t.result}`).join(". ")}
            {result.cached && <button type="button" className="min-h-8 underline" onClick={() => find.mutate(true)}>Search again</button>}
          </p>
        </div>
      )}
    </section>
  );
}
