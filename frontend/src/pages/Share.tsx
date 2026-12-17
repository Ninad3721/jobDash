import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useRefresh } from "@/components/ApplyFlow";
import { Field, Page, Panel } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { api, type Job } from "@/lib/api";

/** Also the target of the phone's Share menu, which puts the link in either `url` or `text`. */
export default function Share() {
  const [params] = useSearchParams();
  const go = useNavigate();
  const refresh = useRefresh();
  const shared = params.get("text") ?? "";
  const link = params.get("url") || shared.match(/https?:\/\/\S+/)?.[0] || "";
  const [url, setUrl] = useState(link);
  const [text, setText] = useState(shared.replace(link, "").trim());
  const save = useMutation({
    mutationFn: (body: object) => api<{ result: string; note: string; job: Job }>("/jobs/share", "POST", body),
    onSuccess: (r) => {
      refresh();
      toast[r.note ? "warning" : "success"](r.result === "duplicate" ? "You already have this job" : "Saved", { description: r.note || undefined });
      go(r.job.status === "applied" ? "/tracker" : `/jobs?status=saved&open=${r.job.id}`, { replace: true });
    },
    onError: (e) => toast.error(e.message),
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate({ url: url.trim(), text }); };
  return (
    <Page title="Add a job" className="max-w-2xl">
      <Panel>
        <form onSubmit={submit} className="space-y-4">
          <Field label="Link"><Input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" autoFocus={!link} /></Field>
          <Field label="Text of the post or job" hint="Needed for LinkedIn, X, Naukri and similar sites, which JobDash doesn't open from a link. Career pages are read for you."><Textarea rows={9} value={text} onChange={(e) => setText(e.target.value)} /></Field>
          <Button type="submit" size="lg" disabled={save.isPending || (!url.trim() && text.trim().length < 40)}>{save.isPending ? "Saving..." : "Save job"}</Button>
        </form>
      </Panel>
      <p className="mt-4 text-sm text-muted-foreground">On Android, install JobDash from the browser menu and it appears in the Share menu of other apps.</p>
    </Page>
  );
}
