import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Check, CircleX, OctagonPause, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useRefresh } from "@/components/ApplyFlow";
import { Field, Note, Page, Panel } from "@/components/bits";
import { EmailAlerts, HermesSetup, TokenMaker, useSettings } from "@/components/Connections";
import { BasicFields, BreakerFields, HistoryFields, PlaceFields, SkillFields } from "@/components/ProfileForm";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { api, type Profile, type ProfileData, type SourceItem, type Sources } from "@/lib/api";
import { ago } from "@/lib/format";
import { cn } from "@/lib/utils";
import { FetchButton } from "@/pages/Jobs";
import { CvUpload } from "@/pages/Onboarding";

const TABS = [["profile", "Profile"], ["sources", "Job sources"], ["email", "Email finder"], ["account", "Account"]] as const;

export default function Settings() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "profile";
  return (
    <Page title="Settings" className="max-w-4xl">
      <div role="tablist" aria-label="Settings" className="mb-5 flex gap-1 overflow-x-auto">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setParams({ tab: key }, { replace: true })}
            className={cn("h-10 shrink-0 rounded-lg px-3.5 text-sm font-medium", tab === key ? "bg-foreground text-background" : "text-muted-foreground hover:bg-muted")}>{label}</button>
        ))}
      </div>
      {tab === "sources" ? <SourcesTab /> : tab === "email" ? <EmailTab /> : tab === "account" ? <AccountTab /> : <ProfileTab />}
    </Page>
  );
}

function ProfileTab() {
  const client = useQueryClient();
  const refresh = useRefresh();
  const profile = useQuery({ queryKey: ["profile"], queryFn: () => api<Profile>("/profile"), staleTime: Number.POSITIVE_INFINITY });
  const [draft, setDraft] = useState<ProfileData | null>(null);
  const [version, setVersion] = useState(0);
  const save = useMutation({
    mutationFn: (data: ProfileData) => api<Profile>("/profile", "PUT", { data, step: 5, onboarded: true }),
    onSuccess: (p) => { client.setQueryData(["profile"], p); setDraft(null); refresh(); toast.success("Saved. Jobs are being scored again."); },
    onError: (e) => toast.error(e.message),
  });
  if (!profile.data) return <Skeleton className="h-96" />;
  const data = draft ?? profile.data.data;
  const set = (patch: Partial<ProfileData>) => setDraft((d) => ({ ...(d ?? profile.data.data), ...patch }));
  return (
    <div className="space-y-4 pb-20" key={version}>
      <Panel title="Roles and skills"><SkillFields data={data} set={set} /></Panel>
      <Panel title="Places and pay"><PlaceFields data={data} set={set} /></Panel>
      <Panel title="Deal-breakers"><BreakerFields data={data} set={set} /></Panel>
      <Panel title="About you"><BasicFields data={data} set={set} /></Panel>
      <Panel title="Your history" hint="For the most accurate reading of your CV, run /profile in Claude Code on your PC."><HistoryFields data={data} set={set} /></Panel>
      <Panel title="Replace from a new CV" hint="Fills in your details, skills and history again. Nothing is kept until you save."><CvUpload onDraft={(d) => { set(d); setVersion((v) => v + 1); }} /></Panel>
      {draft && (
        <div className="fixed inset-x-3 bottom-[calc(4.75rem+env(safe-area-inset-bottom))] z-40 mx-auto flex max-w-md items-center gap-2 rounded-xl bg-foreground p-2 pl-4 text-background shadow-lg md:bottom-5">
          <span className="mr-auto text-sm">Unsaved changes</span>
          <Button variant="ghost" onClick={() => { setDraft(null); setVersion((v) => v + 1); }}>Discard</Button>
          <Button disabled={save.isPending} onClick={() => save.mutate(draft)}>Save</Button>
        </div>
      )}
    </div>
  );
}

const STATE = {
  ok: <span className="inline-flex items-center gap-1 text-primary"><Check className="size-3.5" />Working</span>,
  error: <span className="inline-flex items-center gap-1 text-destructive"><CircleX className="size-3.5" />Failed</span>,
  stopped: <span className="inline-flex items-center gap-1 text-[var(--warn)]"><OctagonPause className="size-3.5" />Stopped</span>,
  idle: <span>Not run yet</span>,
};

function SourceRow({ s, waiting }: { s: SourceItem; waiting: boolean }) {
  const client = useQueryClient();
  const toggle = useMutation({
    mutationFn: (enabled: boolean) => api(`/sources/${s.key}`, "PATCH", { enabled }),
    onSettled: () => client.invalidateQueries({ queryKey: ["sources"] }),
    onError: (e) => toast.error(e.message),
  });
  const canToggle = s.via === "feed" || s.via === "hermes" || s.via === "email";
  return (
    <li className="flex items-start justify-between gap-4 py-3">
      <div className="min-w-0 text-sm">
        <p className="font-medium">{s.label}</p>
        <p className="text-muted-foreground">{s.note}</p>
        {!waiting && <p className="mt-1 flex flex-wrap gap-x-3 text-xs text-muted-foreground">{STATE[s.status]}{s.last_run && <span>{ago(s.last_run)}</span>}{s.status === "ok" && <span>{s.found} found, {s.added} new for you</span>}</p>}
        {s.message && <p className="mt-1 text-xs break-words">{s.message}</p>}
        {s.status === "stopped" && <Button className="mt-2" size="sm" variant="outline" onClick={() => toggle.mutate(true)}>Try it again tomorrow</Button>}
      </div>
      {canToggle && <Switch checked={s.enabled && !waiting} disabled={waiting} onCheckedChange={(v) => toggle.mutate(v)} aria-label={`Use ${s.label}`} />}
    </li>
  );
}

function SourcesTab() {
  const { settings, save } = useSettings();
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api<Sources>("/sources") });
  const tokens = useQuery({ queryKey: ["tokens"], queryFn: () => api<{ kind: string; last_used_at: string | null }[]>("/auth/tokens") });
  if (!settings || !sources.data) return <Skeleton className="h-96" />;
  const by = (...via: string[]) => sources.data.items.filter((s) => via.includes(s.via));
  const claude = tokens.data?.find((t) => t.kind === "claude");
  return (
    <div className="space-y-4">
      <Panel title="Daily fetch" hint={sources.data.last_fetch ? `Last finished ${ago(sources.data.last_fetch)}: ${sources.data.last_result}` : undefined} actions={<FetchButton />}>
        <Field label="Fetch every day at" className="max-w-40"><Input type="time" defaultValue={settings.fetch_time} onBlur={(e) => e.target.value && e.target.value !== settings.fetch_time && save.mutate({ fetch_time: e.target.value })} /></Field>
      </Panel>
      <Panel title="Job sites, read from your PC">
        <HermesSetup />
        <ul className="mt-4 divide-y border-t">{by("hermes").map((s) => <SourceRow key={s.key} s={s} waiting={!settings.hermes_consent} />)}</ul>
      </Panel>
      <Panel title="Job-alert emails"><EmailAlerts /><ul className="mt-4 border-t">{by("email").map((s) => <SourceRow key={s.key} s={s} waiting={!sources.data.email_ready} />)}</ul></Panel>
      <Panel title="Claude Code" hint="Connects Claude Code on your PC, using your own subscription. /tailor writes CVs, /profile reads your CV, /hunt searches the web for hiring posts.">
        <TokenMaker kind="claude" connected={!!claude} seen={claude?.last_used_at ?? null} command={(t) => `[Environment]::SetEnvironmentVariable('JOBDASH_TOKEN','${t}','User'); [Environment]::SetEnvironmentVariable('JOBDASH_URL','${location.origin}','User')`} />
        <p className="mt-3 text-sm text-muted-foreground">Then open a new terminal in the project folder, start <code className="rounded bg-muted px-1">claude</code> and approve the jobdash server.</p>
      </Panel>
      <Panel title="Free feeds"><ul className="-my-3 divide-y">{by("feed").map((s) => <SourceRow key={s.key} s={s} waiting={false} />)}</ul></Panel>
      <Boards />
    </div>
  );
}

function Boards() {
  const client = useQueryClient();
  const boards = useQuery({ queryKey: ["boards"], queryFn: () => api<{ id: number; ats: string; name: string }[]>("/boards") });
  const done = () => client.invalidateQueries({ queryKey: ["boards"] });
  const add = useMutation({ mutationFn: (b: object) => api("/boards", "POST", b), onSuccess: () => { done(); toast.success("Company added"); }, onError: (e) => toast.error(e.message) });
  const remove = useMutation({ mutationFn: (id: number) => api(`/boards/${id}`, "DELETE"), onSuccess: done, onError: (e) => toast.error(e.message) });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    add.mutate(Object.fromEntries(new FormData(form)), { onSuccess: () => form.reset() });
  };
  return (
    <Panel title="Companies you follow" hint="Their career pages are checked every day for your roles.">
      <form onSubmit={submit} className="mb-4 grid gap-3 sm:grid-cols-[1.5fr_1fr_auto] sm:items-end">
        <Field label="Careers page link"><Input name="url" required placeholder="jobs.lever.co/company" inputMode="url" autoCapitalize="none" /></Field>
        <Field label="Name (optional)"><Input name="name" /></Field>
        <Button type="submit" variant="outline" disabled={add.isPending}>Add company</Button>
      </form>
      <p className="mb-3 text-xs text-muted-foreground">Works with greenhouse.io, lever.co and ashbyhq.com links. You can find them under a company's Apply button.</p>
      <ul className="grid gap-x-6 sm:grid-cols-2 lg:grid-cols-3">
        {boards.data?.map((b) => <li key={b.id} className="flex items-center justify-between border-b text-sm"><span className="truncate">{b.name}</span><Button variant="ghost" size="icon-lg" aria-label={`Remove ${b.name}`} onClick={() => remove.mutate(b.id)}><Trash2 className="text-muted-foreground" /></Button></li>)}
      </ul>
    </Panel>
  );
}

function EmailTab() {
  const client = useQueryClient();
  const { settings, save } = useSettings();
  const credits = useQuery({ queryKey: ["credits"], queryFn: () => api<Record<string, number | null>>("/providers/credits"), staleTime: 60_000 });
  if (!settings) return <Skeleton className="h-96" />;
  const order = settings.providers;
  const move = (i: number, by: number) => { const next = [...order]; [next[i], next[i + by]] = [next[i + by], next[i]]; save.mutate({ providers: next }); };
  const submit = (p: string) => (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const secrets = Object.fromEntries([...new FormData(form)].filter(([, v]) => v).map(([k, v]) => [`${p}_${k}`, String(v)]));
    if (Object.keys(secrets).length) save.mutate({ secrets }, { onSuccess: () => { form.reset(); client.invalidateQueries({ queryKey: ["credits"] }); toast.success("Key saved"); } });
  };
  return (
    <div className="space-y-4">
      <Panel title="Email finders" hint="Tried from top to bottom. When one runs out of free credits, the next takes over by itself.">
        <Note>Use one account per service. Hunter's rules allow only one per person and it can block extras, so more services is the safe way to get more lookups.</Note>
        <ul className="mt-2 divide-y">
          {order.map((p, i) => {
            const info = settings.provider_info[p];
            const on = info.fields.every((f) => settings.secrets[`${p}_${f}`]);
            const paused = settings.providers_paused.includes(p);
            return (
              <li key={p} className="space-y-3 py-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="text-sm">
                    <p className="font-medium">{i + 1}. {info.label}</p>
                    <p className="text-muted-foreground">{info.note}. <a className="underline" href={info.url} target="_blank" rel="noreferrer">Get a key</a></p>
                    {on && <p className="mt-1">{paused ? "Paused" : credits.data?.[p] != null ? `${credits.data[p]} lookups left` : "Key saved"}</p>}
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <Button variant="ghost" size="icon-lg" aria-label={`Move ${info.label} up`} disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp /></Button>
                    <Button variant="ghost" size="icon-lg" aria-label={`Move ${info.label} down`} disabled={i === order.length - 1} onClick={() => move(i, 1)}><ArrowDown /></Button>
                    {on && <Switch checked={!paused} aria-label={`Use ${info.label}`} onCheckedChange={(v) => save.mutate({ providers_paused: v ? settings.providers_paused.filter((x) => x !== p) : [...settings.providers_paused, p] })} />}
                  </div>
                </div>
                <form onSubmit={submit(p)} className="flex flex-wrap gap-2">
                  {info.fields.map((f) => <Input key={f} name={f} type="password" autoComplete="off" className="min-w-40 flex-1" aria-label={`${info.label} ${f === "key" ? "API key" : "secret"}`} placeholder={settings.secrets[`${p}_${f}`] ? "Saved. Paste to replace" : f === "key" ? "API key" : "Secret"} />)}
                  <Button type="submit" variant="outline" disabled={save.isPending}>Save key</Button>
                  {on && <Button type="button" variant="destructive" onClick={() => save.mutate({ secrets: Object.fromEntries(info.fields.map((f) => [`${p}_${f}`, ""])) })}>Remove</Button>}
                </form>
              </li>
            );
          })}
        </ul>
      </Panel>
      <Panel title="Email template" hint="Words in curly brackets are filled in for each job: {first_name} {role} {company} {years} {skills} {my_name} {my_phone} {my_link}">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); const f = new FormData(e.currentTarget); save.mutate({ gmail: String(f.get("gmail")).trim(), email_subject: String(f.get("subject")), email_body: String(f.get("body")) }, { onSuccess: () => toast.success("Template saved") }); }}>
          <Field label="Send from this Gmail account" hint="Drafts open in this account, if you're signed in to it in the browser"><Input name="gmail" type="email" defaultValue={settings.gmail} /></Field>
          <Field label="Subject"><Input name="subject" defaultValue={settings.email_subject} /></Field>
          <Field label="Message"><Textarea name="body" rows={12} defaultValue={settings.email_body} /></Field>
          <Button type="submit" disabled={save.isPending}>Save template</Button>
        </form>
      </Panel>
    </div>
  );
}

function AccountTab() {
  const client = useQueryClient();
  const { settings, save } = useSettings();
  const password = useMutation({ mutationFn: (b: object) => api("/auth/password", "POST", b), onSuccess: () => toast.success("Password changed. Other devices are signed out."), onError: (e) => toast.error(e.message) });
  if (!settings) return <Skeleton className="h-64" />;
  const number = (key: "daily_goal" | "target", low: number, high: number) => ({
    type: "number", min: low, max: high, defaultValue: settings[key],
    onBlur: (e: { target: HTMLInputElement }) => { const n = Math.min(high, Math.max(low, Math.round(Number(e.target.value)) || settings[key])); e.target.value = String(n); if (n !== settings[key]) save.mutate({ [key]: n }); },
  });
  return (
    <div className="space-y-4">
      <Panel title="Goals"><div className="grid grid-cols-2 gap-4"><Field label="Applications a day"><Input {...number("daily_goal", 1, 200)} /></Field><Field label="Total to aim for"><Input {...number("target", 10, 10000)} /></Field></div></Panel>
      <Panel title="Change password">
        <form className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); const form = e.currentTarget; password.mutate(Object.fromEntries(new FormData(form)), { onSuccess: () => form.reset() }); }}>
          <Field label="Current password"><Input name="current" type="password" required autoComplete="current-password" /></Field>
          <Field label="New password"><Input name="new" type="password" required minLength={10} autoComplete="new-password" /></Field>
          <Button type="submit" variant="outline" disabled={password.isPending}>Change</Button>
        </form>
      </Panel>
      <Panel title="Sign out"><Button variant="outline" onClick={() => api("/auth/logout", "POST").finally(() => { client.clear(); location.assign("/"); })}>Sign out on this device</Button></Panel>
    </div>
  );
}
