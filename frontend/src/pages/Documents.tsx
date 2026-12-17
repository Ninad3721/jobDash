import { useMutation, useQuery } from "@tanstack/react-query";
import { CircleX, Clock, FileCheck2, Trash2 } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { useRefresh } from "@/components/ApplyFlow";
import { Empty, Note, Page } from "@/components/bits";
import { Button, buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type Doc } from "@/lib/api";
import { ago, plural } from "@/lib/format";

const STATE = {
  ready: { icon: FileCheck2, text: "Ready", color: "var(--primary)" },
  queued: { icon: Clock, text: "Waiting for Claude", color: "var(--muted-foreground)" },
  blocked: { icon: CircleX, text: "Needs fixing", color: "var(--destructive)" },
};

export default function Documents() {
  const go = useNavigate();
  const refresh = useRefresh();
  const docs = useQuery({ queryKey: ["documents"], queryFn: () => api<Doc[]>("/documents"), refetchInterval: 15_000 });
  const create = useMutation({ mutationFn: () => api<Doc>("/documents", "POST", { how: "manual" }), onSuccess: (d) => { refresh(); go(`/cvs/${d.id}`); }, onError: (e) => toast.error(e.message) });
  const remove = useMutation({ mutationFn: (id: number) => api(`/documents/${id}`, "DELETE"), onSuccess: refresh, onError: (e) => toast.error(e.message) });
  const queued = docs.data?.filter((d) => d.status === "queued").length ?? 0;
  return (
    <Page title="CVs" actions={<Button size="lg" variant="outline" disabled={create.isPending} onClick={() => create.mutate()}>New general CV</Button>}>
      <div className="space-y-3">
        {queued > 0 && <Note>{plural(queued, "CV")} waiting. On your PC, open Claude Code in the project folder and run <b>/tailor</b>. It uses your Claude subscription and handles several per run.</Note>}
        {docs.isLoading && <Skeleton className="h-40" />}
        {docs.data?.length === 0 && <Empty title="No CVs yet" action={<Link to="/jobs" className={buttonVariants()}>Find a job</Link>}>Open a job and choose Queue for Claude, or make a general CV to send anywhere.</Empty>}
        <ul className="space-y-2">
          {docs.data?.map((d) => {
            const { icon: Icon, text, color } = STATE[d.status];
            return (
              <li key={d.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border bg-card p-3.5">
                <Link to={`/cvs/${d.id}`} className="min-w-0 flex-1 basis-60">
                  <span className="block truncate font-medium hover:underline">{d.label}</span>
                  <span className="mt-1 flex flex-wrap items-center gap-x-3 text-sm text-muted-foreground">
                    <span className="inline-flex items-center gap-1.5 text-foreground"><Icon className="size-4" style={{ color }} />{text}</span>
                    {d.warnings > 0 && <span>{plural(d.warnings, "suggestion")}</span>}
                    {d.has_letter && <span>With cover letter</span>}
                    <span>{ago(d.updated_at)}</span>
                  </span>
                  {d.note && <span className="text-sm">{d.note}</span>}
                </Link>
                <span className="flex gap-1">
                  {d.status === "ready" && <a href={`/api/documents/${d.id}/resume.pdf`} className={buttonVariants({ variant: "outline" })}>Resume PDF</a>}
                  <Button variant="ghost" size="icon" aria-label={`Delete ${d.label}`} onClick={() => { if (confirm(`Delete the CV for "${d.label}"?`)) remove.mutate(d.id); }}><Trash2 /></Button>
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </Page>
  );
}
