import { Bookmark, Check, EyeOff, Mail } from "lucide-react";
import { type PointerEvent, useRef, useState } from "react";
import { MatchRing } from "@/components/bits";
import type { Job } from "@/lib/api";
import { ago, experience, MODES, salary } from "@/lib/format";
import { cn } from "@/lib/utils";

const SWIPE = 90;

export function JobMeta({ job }: { job: Job }) {
  const bits = [job.location, MODES[job.work_mode], experience(job), salary(job)].filter(Boolean);
  return (
    <ul className="flex flex-wrap gap-x-3 gap-y-1 text-sm text-muted-foreground">
      {bits.map((b, i) => <li key={i} className="max-w-60 truncate">{b}</li>)}
    </ul>
  );
}

export function JobCard({ job, active, selected, selecting, onOpen, onSelect, onSave, onSkip }: {
  job: Job; active?: boolean; selected?: boolean; selecting?: boolean;
  onOpen: () => void; onSelect?: () => void; onSave?: () => void; onSkip?: () => void;
}) {
  const start = useRef<{ x: number; y: number } | null>(null);
  const moved = useRef(false);
  const [dx, setDx] = useState(0);

  // Touch only. `touch-action: pan-y` leaves vertical scrolling to the browser.
  const down = (e: PointerEvent) => {
    moved.current = false;
    if (e.pointerType === "touch" && onSave && onSkip) start.current = { x: e.clientX, y: e.clientY };
  };
  const move = (e: PointerEvent) => {
    if (!start.current) return;
    const x = e.clientX - start.current.x;
    if (Math.abs(x) > 10) { moved.current = true; setDx(x); }
  };
  const end = () => {
    if (!start.current) return;
    start.current = null;
    if (dx > SWIPE) onSave?.();
    else if (dx < -SWIPE) onSkip?.();
    setDx(0);
  };

  return (
    <li id={`job-${job.id}`} className="relative overflow-hidden rounded-xl">
      {dx !== 0 && (
        <div className="absolute inset-0 flex items-center justify-between px-5 text-sm font-medium text-white" style={{ background: dx > 0 ? "var(--primary)" : "#64716b" }} aria-hidden>
          <span className={cn("flex items-center gap-2", dx < 0 && "invisible")}><Bookmark className="size-4" />Save</span>
          <span className={cn("flex items-center gap-2", dx > 0 && "invisible")}>Skip<EyeOff className="size-4" /></span>
        </div>
      )}
      <div onPointerDown={down} onPointerMove={move} onPointerUp={end} onPointerCancel={() => { start.current = null; setDx(0); }}
        className={cn("relative flex touch-pan-y gap-3 rounded-xl border bg-card p-3.5 transition-colors", active ? "border-primary bg-accent" : "hover:border-input", selected && "border-primary")}
        style={{ transform: dx ? `translateX(${dx}px)` : undefined }}>
        {onSelect && (
          <button type="button" aria-label={`Select ${job.title}`} aria-pressed={selected} onClick={onSelect}
            className={cn("absolute top-2 right-2 z-10 size-9 place-items-center rounded-lg", selecting || selected ? "grid" : "hidden md:grid md:opacity-0 md:focus-visible:opacity-100 md:[li:hover_&]:opacity-100")}>
            <span className={cn("grid size-5 place-items-center rounded-md border-2 bg-card", selected ? "border-primary bg-primary text-primary-foreground" : "border-input")}>{selected && <Check className="size-3.5" strokeWidth={3} />}</span>
          </button>
        )}
        <MatchRing score={job.score} />
        <button type="button" className="min-w-0 flex-1 text-left outline-none after:absolute after:inset-0 after:rounded-xl focus-visible:after:ring-3 focus-visible:after:ring-ring/50" onClick={() => { if (!moved.current) onOpen(); }}>
          <span className={cn("line-clamp-2 leading-snug font-medium", (selecting || onSelect) && "pr-7")}>{job.title}</span>
          <span className="mt-0.5 block truncate text-sm">{job.company || job.poster_name || "Company not stated"}</span>
          <span className="mt-1.5 block"><JobMeta job={job} /></span>
          {job.blocked && <span className="mt-1.5 block text-sm text-[var(--warn)]">{job.blocked}</span>}
          <span className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
            <span>{job.sources.map((s) => s.label).join(", ")}</span>
            <span>{ago(job.posted_at ?? job.first_seen)}</span>
            {job.kind === "post" && <span className="rounded-full bg-secondary px-2 py-0.5 text-foreground">Hiring post</span>}
            {job.repost && <span className="rounded-full bg-secondary px-2 py-0.5 text-foreground">Reposted</span>}
            {job.has_email && <span className="inline-flex items-center gap-1 rounded-full bg-accent px-2 py-0.5 text-accent-foreground"><Mail className="size-3" />Email in post</span>}
          </span>
        </button>
      </div>
    </li>
  );
}
