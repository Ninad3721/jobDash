import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Field, Note } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { api, type Settings, type Sources } from "@/lib/api";
import { ago } from "@/lib/format";

type Patch = Omit<Partial<Settings>, "secrets"> & { secrets?: Record<string, string> };

export function useSettings() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["settings"], queryFn: () => api<Settings>("/settings") });
  const save = useMutation({
    mutationFn: (patch: Patch) => api<Settings>("/settings", "PUT", patch),
    onSuccess: (data) => {
      client.setQueryData(["settings"], data);
      client.invalidateQueries({ queryKey: ["sources"] });
      client.invalidateQueries({ queryKey: ["stats"] });
    },
    onError: (e) => toast.error(e.message),
  });
  return { settings: query.data, save };
}

export async function copy(text: string, what = "Copied") {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(what);
  } catch {
    toast.error("Copying is blocked here. Select the text and copy it by hand.");
  }
}

export function Command({ text }: { text: string }) {
  return (
    <div className="flex items-center gap-1 rounded-lg bg-muted pl-3">
      <code className="min-w-0 flex-1 overflow-x-auto py-2.5 text-xs whitespace-nowrap">{text}</code>
      <Button type="button" variant="ghost" size="icon-lg" aria-label="Copy command" onClick={() => copy(text)}><Copy /></Button>
    </div>
  );
}

/** Makes a token for a helper on the PC and shows the command that uses it, once. */
export function TokenMaker({ kind, connected, seen, command }: {
  kind: "hermes" | "claude"; connected: boolean; seen: string | null; command: (token: string) => string;
}) {
  const client = useQueryClient();
  const [token, setToken] = useState("");
  const done = () => {
    client.invalidateQueries({ queryKey: ["sources"] });
    client.invalidateQueries({ queryKey: ["tokens"] });
  };
  const make = useMutation({
    mutationFn: () => api<{ token: string }>(`/auth/tokens/${kind}`, "POST"),
    onSuccess: (r) => { setToken(r.token); done(); },
    onError: (e) => toast.error(e.message),
  });
  const revoke = useMutation({
    mutationFn: () => api(`/auth/tokens/${kind}`, "DELETE"),
    onSuccess: () => { setToken(""); done(); },
    onError: (e) => toast.error(e.message),
  });
  return (
    <div className="space-y-3">
      {token ? (
        <>
          <p className="text-sm">Run this in PowerShell, in the project folder on your PC. The code is shown only once.</p>
          <Command text={command(token)} />
        </>
      ) : (
        <p className="text-sm text-muted-foreground">
          {connected ? (seen ? `Connected, last used ${ago(seen)}.` : "Code created, not used yet.") : "Not connected."}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" onClick={() => make.mutate()} disabled={make.isPending}>{connected ? "Create a new code" : "Create connection code"}</Button>
        {connected && <Button type="button" variant="destructive" onClick={() => revoke.mutate()}>Disconnect</Button>}
      </div>
    </div>
  );
}

export function HermesSetup() {
  const { settings, save } = useSettings();
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api<Sources>("/sources") });
  if (!settings || !sources.data) return null;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        A small reader on your PC, scheduled by Hermes, opens LinkedIn, X, Naukri, Indeed, Foundit, Instahyre and Wellfound once a day and sends what it finds here. It is free and uses no AI.
      </p>
      <Note tone="warn">
        LinkedIn, X and Naukri don't allow automated reading, and others may not either, so an account could be restricted. The reader never likes, messages or applies. It signs in only for LinkedIn posts and X, and stops at any warning or CAPTCHA.
      </Note>
      <div className="flex items-center justify-between gap-4 rounded-lg border p-3 text-sm">
        <span id="consent">I understand the risk. Turn it on.</span>
        <Switch aria-labelledby="consent" checked={settings.hermes_consent} onCheckedChange={(hermes_consent) => save.mutate({ hermes_consent })} />
      </div>
      {settings.hermes_consent && (
        <>
          <Field label="Items per site, per day" hint="Start with 5 and raise it once you've seen it work. The most is 50." className="max-w-72">
            <Input type="number" min={1} max={50} defaultValue={settings.hermes_limit}
              onBlur={(e) => {
                const n = Math.min(50, Math.max(1, Math.round(Number(e.target.value)) || 5));
                e.target.value = String(n);
                if (n !== settings.hermes_limit) save.mutate({ hermes_limit: n });
              }} />
          </Field>
          <TokenMaker kind="hermes" connected={sources.data.hermes_connected} seen={sources.data.hermes_seen}
            command={(t) => `powershell -ExecutionPolicy Bypass -File hermes\\setup.ps1 -Url ${location.origin} -Token ${t}`} />
        </>
      )}
    </div>
  );
}

export function EmailAlerts() {
  const { settings, save } = useSettings();
  const [form, setForm] = useState<{ user?: string; label?: string; password: string }>({ password: "" });
  if (!settings) return null;
  const user = form.user ?? settings.imap_user;
  const label = form.label ?? settings.imap_label;
  const submit = () =>
    save.mutate(
      { imap_user: user.trim(), imap_label: label.trim(), secrets: form.password ? { imap_password: form.password } : {} },
      { onSuccess: () => { setForm({ password: "" }); toast.success("Saved. Alerts are read on the next fetch."); } },
    );
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">The sites send these themselves, so they keep working even when a page reader is blocked.</p>
      <ol className="list-decimal space-y-1.5 pl-5 text-sm">
        <li>Turn on email job alerts on LinkedIn, Naukri, Indeed, Foundit, Instahyre and Wellfound.</li>
        <li>In Gmail, add a filter that gives those emails the label <b>{label}</b>.</li>
        <li>
          Create an <a className="underline" href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">app password</a>, which needs 2-step verification.
          It can open your whole mailbox, but JobDash only opens this label and never changes anything.
        </li>
      </ol>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Gmail address"><Input type="email" value={user} onChange={(e) => setForm({ ...form, user: e.target.value })} /></Field>
        <Field label="Label"><Input value={label} onChange={(e) => setForm({ ...form, label: e.target.value })} /></Field>
        <Field label="App password">
          <Input type="password" autoComplete="off" value={form.password} placeholder={settings.secrets.imap_password ? "Saved" : ""} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </Field>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" disabled={save.isPending || !user.trim()} onClick={submit}>Save alert settings</Button>
        {settings.secrets.imap_password && <Button type="button" variant="destructive" onClick={() => save.mutate({ secrets: { imap_password: "" } })}>Remove password</Button>}
      </div>
    </div>
  );
}
