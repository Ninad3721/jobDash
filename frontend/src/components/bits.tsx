import { X } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Status } from "@/lib/api";
import { STATUSES } from "@/lib/format";
import { cn } from "@/lib/utils";

export const matchColor = (score: number) =>
  score >= 75 ? "var(--match-great)" : score >= 55 ? "var(--match-good)" : score >= 35 ? "var(--match-fair)" : "var(--match-low)";
const matchWord = (score: number) => (score >= 75 ? "Strong" : score >= 55 ? "Good" : score >= 35 ? "Partial" : "Weak");

export function Ring({ value, color, size, stroke = 4, children, label }: {
  value: number; color: string; size: number; stroke?: number; children: ReactNode; label: string;
}) {
  const r = (size - stroke) / 2;
  const length = 2 * Math.PI * r;
  return (
    <div className="relative grid shrink-0 place-items-center" style={{ width: size, height: size }} role="img" aria-label={label}>
      <svg width={size} height={size} className="absolute inset-0 -rotate-90" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--heat-0)" strokeWidth={stroke} />
        {value > 0 && (
          <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={stroke} strokeLinecap="round"
            strokeDasharray={`${length * Math.min(1, value)} ${length}`} className="transition-[stroke-dasharray] duration-500" />
        )}
      </svg>
      <div className="relative text-center leading-none">{children}</div>
    </div>
  );
}

export function MatchRing({ score, size = 48 }: { score: number; size?: number }) {
  return (
    <div className="flex flex-col items-center gap-1">
      <Ring value={score / 100} color={matchColor(score)} size={size} label={`${score}% match`}>
        <span className="text-sm font-semibold tabular-nums">{score}<span className="text-[0.65em] font-medium">%</span></span>
      </Ring>
      <span className="text-[11px] text-muted-foreground" aria-hidden>{matchWord(score)}</span>
    </div>
  );
}

export function StatusBadge({ status, className }: { status: Status; className?: string }) {
  const color = `var(--st-${status})`;
  return (
    <span className={cn("inline-flex h-6 w-fit items-center gap-1.5 rounded-full px-2.5 text-xs font-medium whitespace-nowrap", className)}
      style={{ background: `color-mix(in oklab, ${color} 13%, transparent)` }}>
      <span className="size-2 rounded-full" style={{ background: color }} />
      {STATUSES.find((s) => s.key === status)?.label}
    </span>
  );
}

export function Page({ title, actions, children, className }: { title: string; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={cn("mx-auto w-full max-w-6xl px-4 py-5 md:px-8 md:py-7", className)}>
      <header className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </header>
      {children}
    </div>
  );
}

export function Panel({ title, hint, actions, children, className }: {
  title?: string; hint?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={cn("rounded-xl border bg-card p-4 md:p-5", className)}>
      {(title || actions) && (
        <div className="mb-3 flex items-start justify-between gap-3">
          <div>
            {title && <h2 className="font-semibold">{title}</h2>}
            {hint && <p className="mt-0.5 max-w-prose text-sm text-muted-foreground">{hint}</p>}
          </div>
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="grid place-items-center gap-2 rounded-xl border border-dashed px-6 py-12 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="max-w-md text-sm text-muted-foreground">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

/** Use `group` when the content is more than one control, so a tap on the text doesn't press a button inside. */
export function Field({ label, hint, children, className, group }: {
  label: string; hint?: ReactNode; children: ReactNode; className?: string; group?: boolean;
}) {
  const Tag = group ? "div" : "label";
  return (
    <Tag className={cn("block space-y-1.5", className)} {...(group ? { role: "group", "aria-label": label } : {})}>
      <span className="block text-sm font-medium">{label}</span>
      {group && hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
      {children}
      {!group && hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
    </Tag>
  );
}

export function Note({ tone = "info", children }: { tone?: "info" | "warn" | "bad"; children: ReactNode }) {
  const styles = {
    info: "bg-accent text-accent-foreground", warn: "bg-[var(--warn-bg)] text-[var(--warn)]", bad: "bg-destructive/10 text-destructive",
  };
  return <div className={cn("rounded-lg px-3.5 py-2.5 text-sm", styles[tone])}>{children}</div>;
}

/** Type and press Enter or comma to add. Pasting a comma-separated list adds them all. */
export function TagInput({ value, onChange, placeholder, label, suggestions = [] }: {
  value: string[]; onChange: (v: string[]) => void; placeholder?: string; label: string; suggestions?: string[];
}) {
  const [text, setText] = useState("");
  const add = (raw: string) => {
    const next = [...value];
    for (const part of raw.split(/[,\n]/).map((s) => s.trim()).filter(Boolean))
      if (!next.some((v) => v.toLowerCase() === part.toLowerCase())) next.push(part);
    onChange(next);
    setText("");
  };
  const open = suggestions.filter((s) => !value.some((v) => v.toLowerCase() === s.toLowerCase()));
  return (
    <div className="space-y-2">
      {value.length > 0 && (
        <ul className="flex flex-wrap gap-1.5">
          {value.map((v) => (
            <li key={v} className="inline-flex items-center rounded-full bg-secondary pl-3 text-sm">
              {v}
              <button type="button" aria-label={`Remove ${v}`} onClick={() => onChange(value.filter((x) => x !== v))}
                className="grid size-8 place-items-center rounded-full text-muted-foreground hover:text-foreground"><X className="size-3.5" /></button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex gap-2">
        <Input aria-label={label} value={text} placeholder={placeholder} enterKeyHint="done"
          onChange={(e) => (e.target.value.includes(",") ? add(e.target.value) : setText(e.target.value))}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(text); } }} onBlur={() => text.trim() && add(text)} />
        <Button type="button" variant="outline" onClick={() => add(text)} disabled={!text.trim()}>Add</Button>
      </div>
      {open.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {open.slice(0, 10).map((s) => (
            <button key={s} type="button" onClick={() => onChange([...value, s])}
              className="min-h-8 rounded-full border border-dashed px-3 text-sm text-muted-foreground hover:border-solid hover:text-foreground">{s}</button>
          ))}
        </div>
      )}
    </div>
  );
}

export function Choice({ options, value, onChange }: { options: [string, string][]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map(([key, label]) => {
        const on = value.includes(key);
        return (
          <button key={key} type="button" aria-pressed={on} onClick={() => onChange(on ? value.filter((v) => v !== key) : [...value, key])}
            className={cn("min-h-9 rounded-full border px-3.5 text-sm transition-colors", on ? "border-primary bg-primary text-primary-foreground" : "bg-card hover:bg-muted")}>
            {label}
          </button>
        );
      })}
    </div>
  );
}
