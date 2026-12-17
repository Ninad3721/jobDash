import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Field, Note, Panel } from "@/components/bits";
import { EmailAlerts, HermesSetup, useSettings } from "@/components/Connections";
import { BasicFields, BreakerFields, HistoryFields, PlaceFields, SkillFields } from "@/components/ProfileForm";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, type Profile, type ProfileData } from "@/lib/api";

const STEPS = ["Your CV", "Roles and skills", "Places and pay", "Deal-breakers", "Job sources"];

export function CvUpload({ onDraft }: { onDraft: (d: Partial<ProfileData>) => void }) {
  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return api<Partial<ProfileData>>("/profile/cv", "POST", form);
    },
    onSuccess: (d) => { onDraft(d); toast.success("CV read. Check the details below."); },
    onError: (e) => toast.error(e.message),
  });
  return (
    <label
      className="flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed bg-card p-7 text-center transition-colors focus-within:border-ring hover:bg-muted"
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) upload.mutate(f); }}
    >
      <FileUp className="size-6 text-primary" />
      <span className="font-medium">{upload.isPending ? "Reading your CV..." : "Choose your CV, or drop it here"}</span>
      <span className="text-sm text-muted-foreground">PDF, DOCX or TXT. It stays on your server.</span>
      <input type="file" accept=".pdf,.docx,.txt" className="sr-only" disabled={upload.isPending}
        onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = ""; }} />
    </label>
  );
}

export default function Onboarding({ profile }: { profile: Profile }) {
  const client = useQueryClient();
  const [step, setStep] = useState(Math.min(profile.step, STEPS.length - 1));
  const [data, setData] = useState(profile.data);
  const [version, setVersion] = useState(0); // remounts the form after a CV fills it in
  const [ready, setReady] = useState(profile.has_cv || !!profile.data.name);
  const { settings, save: saveSettings } = useSettings();
  const set = (patch: Partial<ProfileData>) => setData((d) => ({ ...d, ...patch }));

  const save = useMutation({
    mutationFn: ({ to, finish }: { to: number; finish?: boolean }) => api<Profile>("/profile", "PUT", { data, step: to, onboarded: !!finish }),
    onSuccess: (p, { to, finish }) => {
      setData(p.data);
      if (finish) { client.removeQueries({ queryKey: ["sources"] }); client.setQueryData(["profile"], p); }
      else { setStep(to); window.scrollTo({ top: 0 }); }
    },
    onError: (e) => toast.error(e.message),
  });
  const last = step === STEPS.length - 1;
  const problem =
    step === 0 && !data.name.trim() ? "Add your name to continue"
    : step === 1 && (!data.roles.length || !data.skills.length) ? "Add at least one role and one skill"
    : "";

  return (
    <div className="mx-auto max-w-3xl px-4 pt-6 pb-28">
      <div className="mb-6">
        <div className="mb-4 flex items-center gap-2 font-semibold"><img src="/icon.svg" alt="" className="size-7" />JobDash</div>
        <div className="flex gap-1.5" aria-hidden>
          {STEPS.map((s, i) => <span key={s} className="h-1.5 flex-1 rounded-full" style={{ background: i <= step ? "var(--primary)" : "var(--heat-0)" }} />)}
        </div>
        <p className="mt-3 text-sm text-muted-foreground">Step {step + 1} of {STEPS.length}</p>
        <h1 className="text-2xl font-semibold tracking-tight">{STEPS[step]}</h1>
      </div>

      <div className="space-y-4" key={`${step}-${version}`}>
        {step === 0 && (
          <>
            <CvUpload onDraft={(d) => { set(d); setReady(true); setVersion((v) => v + 1); }} />
            {ready ? (
              <>
                <Panel title="About you"><BasicFields data={data} set={set} /></Panel>
                <Panel title="Your history"><HistoryFields data={data} set={set} /></Panel>
              </>
            ) : (
              <div className="text-center"><Button variant="link" onClick={() => setReady(true)}>I'll type it in instead</Button></div>
            )}
          </>
        )}
        {step === 1 && <Panel><SkillFields data={data} set={set} /></Panel>}
        {step === 2 && <Panel><PlaceFields data={data} set={set} /></Panel>}
        {step === 3 && <Panel><BreakerFields data={data} set={set} /></Panel>}
        {step === 4 && settings && (
          <>
            <Panel title="Your daily goal" hint="The heat map shows its strongest shade on days you reach it.">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Applications a day">
                  <Input type="number" min={1} max={200} defaultValue={settings.daily_goal}
                    onBlur={(e) => saveSettings.mutate({ daily_goal: Math.min(200, Math.max(1, Math.round(Number(e.target.value)) || 25)) })} />
                </Field>
                <Field label="Gmail address for sending" hint="Email drafts open in this account">
                  <Input type="email" defaultValue={settings.gmail} placeholder={data.email} onBlur={(e) => saveSettings.mutate({ gmail: e.target.value.trim() })} />
                </Field>
              </div>
            </Panel>
            <Panel title="Ready now">
              <p className="text-sm">We Work Remotely, six more remote boards and 41 company career pages are on. They need no setup and are fetched when you finish.</p>
            </Panel>
            <Panel title="Job sites, read from your PC"><HermesSetup /></Panel>
            <Panel title="Job-alert emails"><EmailAlerts /></Panel>
            <Note>You can skip the last two and set them up later in Settings.</Note>
          </>
        )}
      </div>

      <div className="fixed inset-x-0 bottom-0 z-30 border-t bg-card pb-[env(safe-area-inset-bottom)]">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-3 px-4 py-3">
          <Button variant="ghost" size="lg" disabled={step === 0 || save.isPending} onClick={() => save.mutate({ to: step - 1 })}>Back</Button>
          <span className="text-right text-sm text-muted-foreground">{problem}</span>
          <Button size="lg" disabled={!!problem || save.isPending} onClick={() => save.mutate({ to: last ? step : step + 1, finish: last })}>
            {last ? "Finish and find jobs" : "Continue"}
          </Button>
        </div>
      </div>
    </div>
  );
}
