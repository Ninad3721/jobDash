import { ChevronDown, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Choice, Field, TagInput } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import type { Entry, Level, ProfileData } from "@/lib/api";
import { cn } from "@/lib/utils";

export type Edit = { data: ProfileData; set: (patch: Partial<ProfileData>) => void };
const grid = "grid gap-4 sm:grid-cols-2";
const COUNTRIES = ["India", "United States", "United Kingdom", "Canada", "Germany", "Netherlands", "Ireland", "Singapore", "United Arab Emirates", "Australia", "Pakistan", "Bangladesh", "Sri Lanka", "Nepal", "Philippines", "Nigeria", "Kenya", "Brazil", "Poland", "Spain", "France"];
const ROLES = ["Software Engineer", "Full Stack Developer", "Frontend Developer", "Backend Developer", "AI Engineer", "Data Analyst", "Data Engineer", "DevOps Engineer", "Mobile Developer", "Product Manager"];
const CITIES = ["Bengaluru", "Hyderabad", "Pune", "Mumbai", "Delhi NCR", "Gurugram", "Noida", "Chennai", "Kolkata"];
const num = (v: string) => (v === "" ? null : Math.max(0, Number(v)));

export function BasicFields({ data, set }: Edit) {
  return (
    <div className="space-y-4">
      <div className={grid}>
        <Field label="Full name"><Input value={data.name} onChange={(e) => set({ name: e.target.value })} autoComplete="name" /></Field>
        <Field label="Email on your CV"><Input type="email" value={data.email} onChange={(e) => set({ email: e.target.value })} autoComplete="email" /></Field>
        <Field label="Phone"><Input type="tel" value={data.phone} onChange={(e) => set({ phone: e.target.value })} autoComplete="tel" /></Field>
        <Field label="City you live in"><Input value={data.location} onChange={(e) => set({ location: e.target.value })} /></Field>
      </div>
      <Field label="Links" hint="One per line, such as your LinkedIn, GitHub or portfolio"><LinksBox data={data} set={set} /></Field>
      <Field label="Headline" hint="Shown under your name on CVs">
        <Input value={data.headline} onChange={(e) => set({ headline: e.target.value })} placeholder="Full Stack Developer" />
      </Field>
      <Field label="Summary"><Textarea rows={4} value={data.summary} onChange={(e) => set({ summary: e.target.value })} /></Field>
    </div>
  );
}

function LinksBox({ data, set }: Edit) {
  const [text, setText] = useState(data.links.map((l) => l.url).join("\n"));
  const save = () => {
    const urls = text.split(/\s+/).filter((u) => /\w\.\w/.test(u)).map((u) => (/^https?:\/\//i.test(u) ? u : `https://${u}`));
    set({ links: urls.map((url) => ({ url, label: url.replace(/^https?:\/\/(www\.)?/, "").split(/[./]/)[0] })) });
    setText(urls.join("\n"));
  };
  return <Textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} onBlur={save} placeholder="linkedin.com/in/you" inputMode="url" autoCapitalize="none" />;
}

const LEVELS: { key: Level; label: string; hint: string }[] = [
  { key: "core", label: "Core", hint: "Use daily" },
  { key: "good", label: "Good", hint: "Comfortable" },
  { key: "learning", label: "Learning", hint: "Left off CVs" },
];

export function SkillFields({ data, set }: Edit) {
  const addSkills = (names: string[]) => {
    const fresh = names.filter((n) => !data.skills.some((s) => s.name.toLowerCase() === n.toLowerCase()));
    set({ skills: [...data.skills, ...fresh.map((name) => ({ name, level: "good" as Level }))] });
  };
  return (
    <div className="space-y-5">
      <Field group label="Roles you want" hint="The first three are used for daily searches">
        <TagInput label="Add a role" value={data.roles} onChange={(roles) => set({ roles })} placeholder="Full Stack Developer" suggestions={ROLES} />
      </Field>
      <Field label="Years of experience" className="max-w-48">
        <Input type="number" min={0} max={60} step={0.5} inputMode="decimal" value={data.years ?? ""} onChange={(e) => set({ years: num(e.target.value) })} />
      </Field>
      <Field group label="Skills" hint="Core skills count most in your match score. Learning skills are left off CVs.">
        {data.skills.length > 0 && (
          <ul className="grid gap-x-6 sm:grid-cols-2">
            {data.skills.map((s) => (
              <li key={s.name} className="flex items-center justify-between gap-2 border-b py-1">
                <span className="min-w-0 truncate text-sm">{s.name}</span>
                <span className="flex shrink-0 items-center">
                  {LEVELS.map((l) => (
                    <button key={l.key} type="button" title={l.hint} aria-pressed={s.level === l.key} aria-label={`${s.name}: ${l.label}`}
                      onClick={() => set({ skills: data.skills.map((x) => (x.name === s.name ? { ...x, level: l.key } : x)) })}
                      className={cn("h-8 rounded-md px-2 text-xs", s.level === l.key ? "bg-accent font-medium text-accent-foreground" : "text-muted-foreground hover:bg-muted")}>
                      {l.label}
                    </button>
                  ))}
                  <Button type="button" variant="ghost" size="icon" aria-label={`Remove ${s.name}`} onClick={() => set({ skills: data.skills.filter((x) => x.name !== s.name) })}>
                    <Trash2 className="text-muted-foreground" />
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        )}
        <TagInput label="Add skills" value={[]} placeholder="React, Python, AWS" onChange={addSkills} />
      </Field>
    </div>
  );
}

const KINDS: [Entry["kind"], string][] = [["experience", "Work experience"], ["project", "Projects"], ["education", "Education"], ["certification", "Certifications"]];

export function HistoryFields({ data, set }: Edit) {
  const change = (id: string, patch: Partial<Entry>) => set({ entries: data.entries.map((e) => (e.id === id ? { ...e, ...patch } : e)) });
  const add = (kind: Entry["kind"]) => {
    const used = new Set(data.entries.map((e) => e.id));
    let n = 1;
    while (used.has(`e${n}`)) n++;
    set({ entries: [...data.entries, { id: `e${n}`, kind, title: "", org: "", start: "", end: "", bullets: [] }] });
  };
  return (
    <div className="space-y-6">
      <p className="text-sm text-muted-foreground">Tailored CVs can only use what is written here, so check dates, numbers and achievements.</p>
      {KINDS.map(([kind, label]) => (
        <section key={kind} className="space-y-2">
          <div className="flex items-center justify-between">
            <h3 className="font-medium">{label}</h3>
            <Button type="button" variant="outline" size="sm" onClick={() => add(kind)}><Plus />Add</Button>
          </div>
          {data.entries.filter((e) => e.kind === kind).map((e) => (
            <EntryCard key={e.id} entry={e} change={(p) => change(e.id, p)} remove={() => set({ entries: data.entries.filter((x) => x.id !== e.id) })} />
          ))}
        </section>
      ))}
    </div>
  );
}

function EntryCard({ entry, change, remove }: { entry: Entry; change: (p: Partial<Entry>) => void; remove: () => void }) {
  const [open, setOpen] = useState(!entry.title);
  const [text, setText] = useState(entry.bullets.map((b) => b.text).join("\n"));
  const saveBullets = () => {
    const lines = text.split("\n").map((l) => l.replace(/^\s*[-•*]\s*/, "").trim()).filter(Boolean);
    // Unchanged lines keep their ID, so existing tailored CVs still point at them.
    const left = [...entry.bullets];
    const kept = lines.map((l) => {
      const i = left.findIndex((b) => b.text === l);
      return i < 0 ? "" : left.splice(i, 1)[0].id;
    });
    const sameCount = lines.length === entry.bullets.length;
    change({ bullets: lines.map((l, i) => ({ text: l, id: kept[i] || (sameCount ? left.shift()?.id ?? "" : "") })) });
  };
  const sub = [entry.org, [entry.start, entry.end].filter(Boolean).join(" - ")].filter(Boolean).join(", ");
  const titleLabel = { education: "Degree", experience: "Job title", project: "Project name", certification: "Name" }[entry.kind];
  return (
    <div className="rounded-lg border">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex min-h-12 w-full items-center justify-between gap-3 px-3 py-2 text-left">
        <span className="min-w-0">
          <span className="block truncate text-sm font-medium">{entry.title || "New entry"}</span>
          {sub && <span className="block truncate text-xs text-muted-foreground">{sub}</span>}
        </span>
        <ChevronDown className={cn("size-4 shrink-0 transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <div className="space-y-3 border-t p-3">
          <div className={grid}>
            <Field label={titleLabel}><Input value={entry.title} onChange={(e) => change({ title: e.target.value })} /></Field>
            <Field label={entry.kind === "education" ? "School" : "Company or organisation"}><Input value={entry.org} onChange={(e) => change({ org: e.target.value })} /></Field>
            <Field label="Start"><Input value={entry.start} onChange={(e) => change({ start: e.target.value })} placeholder="Jan 2023" /></Field>
            <Field label="End"><Input value={entry.end} onChange={(e) => change({ end: e.target.value })} placeholder="Present" /></Field>
          </div>
          <Field label="Achievements" hint="One per line. Include real numbers where you have them.">
            <Textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} onBlur={saveBullets} />
          </Field>
          <Button type="button" variant="destructive" size="sm" onClick={remove}><Trash2 />Remove entry</Button>
        </div>
      )}
    </div>
  );
}

export function PlaceFields({ data, set }: Edit) {
  const lakh = data.currency === "INR";
  const shown = data.salary_min === null ? "" : lakh ? +(data.salary_min / 1e5).toFixed(2) : data.salary_min;
  return (
    <div className="space-y-5">
      <Field group label="How you want to work">
        <Choice options={[["remote", "Remote"], ["hybrid", "Hybrid"], ["onsite", "On-site"]]} value={data.work_modes} onChange={(work_modes) => set({ work_modes })} />
      </Field>
      <Field group label="Cities">
        <TagInput label="Add a city" value={data.locations} onChange={(locations) => set({ locations })} placeholder="Bengaluru" suggestions={data.country === "India" ? CITIES : []} />
      </Field>
      <div className="flex items-center justify-between gap-4 rounded-lg border p-3">
        <span className="text-sm">I'd move to another city for the right job</span>
        <Switch checked={data.relocate} onCheckedChange={(relocate) => set({ relocate })} aria-label="Open to relocating" />
      </div>
      <div className={grid}>
        <Field label="Country you live in">
          <NativeSelect className="w-full" value={data.country} onChange={(e) => set({ country: e.target.value })}>
            {[...new Set([data.country, ...COUNTRIES])].map((c) => <NativeSelectOption key={c}>{c}</NativeSelectOption>)}
          </NativeSelect>
        </Field>
        <Field label="Notice period"><Input value={data.notice} onChange={(e) => set({ notice: e.target.value })} placeholder="30 days" /></Field>
        <Field label={lakh ? "Lowest salary, lakhs a year" : "Lowest salary, per year"}>
          <Input type="number" min={0} inputMode="decimal" value={shown}
            onChange={(e) => { const n = num(e.target.value); set({ salary_min: n === null ? null : lakh ? n * 1e5 : n }); }} />
        </Field>
        <Field label="Currency">
          <NativeSelect className="w-full" value={data.currency} onChange={(e) => set({ currency: e.target.value, salary_min: null })}>
            {["INR", "USD", "EUR", "GBP", "CAD", "AUD", "SGD", "AED"].map((c) => <NativeSelectOption key={c}>{c}</NativeSelectOption>)}
          </NativeSelect>
        </Field>
      </div>
      <Field group label="Other countries you can legally work in" hint="On-site jobs anywhere else are filtered out. Leave empty if none.">
        <TagInput label="Add a country" value={data.authorized} onChange={(authorized) => set({ authorized })} placeholder="Germany" />
      </Field>
      <Field group label="Languages you work in" hint="Jobs that require other languages are filtered out">
        <TagInput label="Add a language" value={data.languages} onChange={(languages) => set({ languages })} placeholder="English" />
      </Field>
    </div>
  );
}

const SKIP: [string, string][] = [["intern", "Internships"], ["junior", "Junior"], ["senior", "Senior"], ["lead", "Lead and manager"], ["staff", "Staff and principal"], ["director", "Director and up"]];

export function BreakerFields({ data, set }: Edit) {
  return (
    <div className="space-y-5">
      <p className="text-sm text-muted-foreground">Jobs that match any of these are hidden. You can still see them under Filtered.</p>
      <Field group label="Companies to avoid">
        <TagInput label="Add a company" value={data.avoid_companies} onChange={(avoid_companies) => set({ avoid_companies })} placeholder="Your current employer" />
      </Field>
      <Field group label="Words to avoid">
        <TagInput label="Add a word" value={data.avoid_keywords} onChange={(avoid_keywords) => set({ avoid_keywords })} placeholder="night shift" suggestions={["night shift", "unpaid", "service bond", "commission only"]} />
      </Field>
      <Field group label="Levels to skip"><Choice options={SKIP} value={data.avoid_levels} onChange={(avoid_levels) => set({ avoid_levels })} /></Field>
    </div>
  );
}
