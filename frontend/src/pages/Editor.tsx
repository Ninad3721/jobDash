import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, CircleX, Plus, Trash2, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { toast } from "sonner";
import { useRefresh } from "@/components/ApplyFlow";
import { Empty, Field, Note, Page, Panel, TagInput } from "@/components/bits";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { api, type Content, type DocDetail, type Profile } from "@/lib/api";
import { cn } from "@/lib/utils";

const ICON = { block: <CircleX className="text-destructive" />, warn: <TriangleAlert className="text-[var(--warn)]" />, ok: <Check className="text-primary" /> };

export default function Editor() {
  const { id } = useParams();
  const client = useQueryClient();
  const refresh = useRefresh();
  const doc = useQuery({ queryKey: ["document", id], queryFn: () => api<DocDetail>(`/documents/${id}`) });
  const profile = useQuery({ queryKey: ["profile"], queryFn: () => api<Profile>("/profile"), staleTime: Number.POSITIVE_INFINITY });
  const [c, setC] = useState<Content | null>(null);
  const [dirty, setDirty] = useState(false);
  useEffect(() => { if (doc.data && !dirty) setC(doc.data.content); }, [doc.data, dirty]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    if (dirty) window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  const save = useMutation({
    mutationFn: (content: Content) => api<DocDetail>(`/documents/${id}`, "PUT", content),
    onSuccess: (d) => { setDirty(false); client.setQueryData(["document", id], d); refresh(); toast[d.status === "ready" ? "success" : "warning"](d.status === "ready" ? "Saved and checked" : "Saved, but some lines need fixing"); },
    onError: (e) => toast.error(e.message),
  });
  if (doc.error) return <Page title="CV"><Empty title={doc.error.message} action={<Link to="/cvs" className={buttonVariants()}>All CVs</Link>} /></Page>;
  if (!doc.data || !c || !profile.data) return <Page title="CV"><Skeleton className="h-96" /></Page>;

  const d = doc.data;
  const source = profile.data.data.entries;
  const set = (patch: Partial<Content>) => { setC({ ...c, ...patch }); setDirty(true); };
  const bad = new Set(d.checks.filter((x) => x.level === "block").map((x) => x.where));
  const bulletsOf = (eid: string) => c.entries.find((e) => e.id === eid)?.bullets ?? [];
  const setBullets = (eid: string, bullets: Content["entries"][0]["bullets"]) =>
    set({ entries: c.entries.some((e) => e.id === eid) ? c.entries.map((e) => (e.id === eid ? { ...e, bullets } : e)) : [...c.entries, { id: eid, bullets }] });
  const files = [["resume", "1-page resume"], ["cv", "Full CV"], ...(c.letter.length ? [["letter", "Cover letter"]] : [])];
  const locked = d.status === "blocked" || dirty;

  return (
    <Page title={d.label} actions={<Button size="lg" disabled={!dirty || save.isPending} onClick={() => save.mutate(c)}>{save.isPending ? "Checking..." : dirty ? "Save and check" : "Saved"}</Button>}>
      <Link to="/cvs" className="-mt-3 mb-4 inline-flex min-h-9 items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" />All CVs</Link>
      {d.status === "queued" && <div className="mb-4"><Note>This one is waiting for Claude. Run /tailor in Claude Code on your PC, or write it here yourself.</Note></div>}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[minmax(0,1fr)_20rem] lg:items-start">
        <div className="space-y-4">
          <Panel>
            <div className="space-y-4">
              <Field label="Headline"><Input value={c.headline} onChange={(e) => set({ headline: e.target.value })} /></Field>
              <Field label="Summary"><Textarea rows={4} value={c.summary} onChange={(e) => set({ summary: e.target.value })} className={cn(bad.has("summary") && "border-destructive")} /></Field>
              <Field group label="Skills shown" hint="In the order they appear">
                <TagInput label="Add a skill" value={c.skills} onChange={(skills) => set({ skills })} suggestions={profile.data.data.skills.filter((s) => s.level !== "learning").map((s) => s.name)} />
              </Field>
            </div>
          </Panel>
          {source.map((e) => {
            const included = c.entries.some((x) => x.id === e.id);
            const bullets = bulletsOf(e.id);
            const unused = e.bullets.filter((b) => !bullets.some((x) => x.ref === b.id));
            return (
              <Panel key={e.id} title={[e.title, e.org].filter(Boolean).join(", ")} hint={[e.start, e.end].filter(Boolean).join(" - ")} actions={
                <Button variant="outline" size="sm" onClick={() => set({ entries: included ? c.entries.filter((x) => x.id !== e.id) : [...c.entries, { id: e.id, bullets: [] }] })}>{included ? "Leave out" : "Include"}</Button>
              }>
                {included && (
                  <ul className="space-y-3">
                    {bullets.map((b, i) => {
                      const original = e.bullets.find((x) => x.id === b.ref)?.text;
                      return (
                        <li key={`${b.ref}-${i}`} className="space-y-1">
                          <div className="flex gap-2">
                            <Textarea rows={2} aria-label={`Line ${i + 1}`} value={b.text} className={cn(bad.has(b.ref) && "border-destructive")} onChange={(ev) => setBullets(e.id, bullets.map((x, n) => (n === i ? { ...x, text: ev.target.value } : x)))} />
                            <Button variant="ghost" size="icon-lg" aria-label="Remove line" onClick={() => setBullets(e.id, bullets.filter((_, n) => n !== i))}><Trash2 /></Button>
                          </div>
                          {original && original !== b.text && <p className="text-xs text-muted-foreground">Original: {original}</p>}
                        </li>
                      );
                    })}
                    {unused.map((b) => (
                      <li key={b.id}><button type="button" onClick={() => setBullets(e.id, [...bullets, { ref: b.id, text: b.text }])} className="flex min-h-9 w-full items-start gap-2 rounded-lg border border-dashed px-3 py-2 text-left text-sm text-muted-foreground hover:border-solid hover:text-foreground"><Plus className="mt-0.5 size-4 shrink-0" />{b.text}</button></li>
                    ))}
                  </ul>
                )}
              </Panel>
            );
          })}
          <Panel title="Cover letter" hint="Leave a blank line between paragraphs. Empty means no letter.">
            <Textarea rows={9} aria-label="Cover letter" value={c.letter.join("\n\n")} onChange={(e) => set({ letter: e.target.value ? e.target.value.split(/\n\n/) : [] })} />
          </Panel>
        </div>
        <aside className="space-y-4 lg:sticky lg:top-5">
          <Panel title="Download">
            {locked && <p className="mb-3 text-sm text-muted-foreground">{dirty ? "Save first to download the latest version." : "Fix the lines marked in red to download."}</p>}
            <ul className="space-y-3">
              {files.map(([kind, label]) => (
                <li key={kind} className="flex items-center justify-between gap-2 text-sm">{label}
                  <span className={cn("flex gap-1", locked && "pointer-events-none opacity-40")} inert={locked}>
                    <a className={buttonVariants({ variant: "ghost" })} href={`/api/documents/${id}/${kind}.pdf?inline=true`} target="_blank" rel="noreferrer">View</a>
                    <a className={buttonVariants({ variant: "outline" })} href={`/api/documents/${id}/${kind}.pdf`}>PDF</a>
                    <a className={buttonVariants({ variant: "outline" })} href={`/api/documents/${id}/${kind}.docx`}>DOCX</a>
                  </span>
                </li>
              ))}
            </ul>
          </Panel>
          <Panel title="Checks">
            <ul className="space-y-2.5 text-sm">
              {[...d.checks].sort((a, b) => "bwo".indexOf(a.level[0]) - "bwo".indexOf(b.level[0])).map((x) => <li key={x.text} className="flex gap-2 [&_svg]:mt-0.5 [&_svg]:size-4 [&_svg]:shrink-0">{ICON[x.level]}<span><span className="sr-only">{{ block: "Must fix: ", warn: "Advice: ", ok: "Passed: " }[x.level]}</span>{x.text}</span></li>)}
              {d.checks.length === 0 && <li className="text-muted-foreground">Checks run when you save.</li>}
            </ul>
          </Panel>
        </aside>
      </div>
    </Page>
  );
}
