import { useQuery } from "@tanstack/react-query";
import { Page, Panel } from "@/components/bits";
import { Heatmap } from "@/components/Heatmap";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type Group, type Stats } from "@/lib/api";
import { percent } from "@/lib/format";

const Stat = ({ label, value, sub }: { label: string; value: string | number; sub?: string }) => (
  <div className="rounded-xl border bg-card p-4"><p className="text-sm text-muted-foreground">{label}</p><p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>{sub && <p className="text-xs text-muted-foreground">{sub}</p>}</div>
);

function Rates({ rows, name }: { rows: Group[]; name: string }) {
  if (!rows.length) return <p className="text-sm text-muted-foreground">Shows up once you've logged applications{name === "CV" ? " with a CV version" : ""}.</p>;
  return (
    <table className="w-full text-sm">
      <thead className="text-left text-muted-foreground"><tr><th scope="col" className="pb-2 font-medium">{name}</th><th scope="col" className="pb-2 text-right font-medium">Applied</th><th scope="col" className="pb-2 text-right font-medium">Heard back</th><th scope="col" className="pb-2 text-right font-medium">Interview</th></tr></thead>
      <tbody className="divide-y border-t">
        {rows.map((r) => <tr key={r.label}><td className="max-w-40 truncate py-2 pr-2">{r.label}</td><td className="py-2 text-right tabular-nums">{r.applied}</td><td className="py-2 text-right tabular-nums">{r.replied} <span className="text-muted-foreground">({percent(r.replied, r.applied)})</span></td><td className="py-2 text-right tabular-nums">{r.interview}</td></tr>)}
      </tbody>
    </table>
  );
}

export default function Progress() {
  const { data: s } = useQuery({ queryKey: ["stats"], queryFn: () => api<Stats>("/stats") });
  if (!s) return <Page title="Progress"><Skeleton className="h-96" /></Page>;
  const pace = s.week >= 7 ? s.week / 7 : 0; // too little data says nothing about pace
  const left = Math.max(0, s.target - s.total);
  return (
    <Page title="Progress">
      <div className="space-y-5">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Applications" value={s.total} sub={`of ${s.target}`} />
          <Stat label="Last 7 days" value={s.week} sub={`${(s.week / 7).toFixed(1)} a day`} />
          <Stat label="Current streak" value={s.streak} sub={s.streak === 1 ? "day" : "days"} />
          <Stat label="Best streak" value={s.best_streak} sub={s.best_streak === 1 ? "day" : "days"} />
        </div>
        <Panel title={`${percent(s.total, s.target)} of the way to ${s.target}`} hint={left === 0 ? "Target reached." : pace > 0 ? `At this week's pace you'll get there in about ${Math.ceil(left / pace)} days.` : `At ${s.goal} a day it takes ${Math.ceil(left / s.goal)} days.`}>
          <div className="h-3 overflow-hidden rounded-full bg-[var(--heat-0)]" role="img" aria-label={`${s.total} of ${s.target}`}><div className="h-full rounded-full bg-primary" style={{ width: `${Math.min(100, (100 * s.total) / s.target)}%` }} /></div>
        </Panel>
        <Panel title="Every day counts" hint="One square per day. The strongest shade means you reached your goal."><Heatmap days={s.days} today={s.date} goal={s.goal} /></Panel>
        <Panel title="From application to offer">
          <ul className="space-y-3">
            {s.funnel.map((f, i) => (
              <li key={f.label} className="grid grid-cols-[6rem_1fr_6rem] items-center gap-3 text-sm" title={`${f.label}: ${f.count}`}>
                <span>{f.label}</span>
                <span className="h-6"><span className="block h-full rounded-r bg-primary" style={{ width: f.count ? `max(4px, ${(100 * f.count) / Math.max(1, s.funnel[0].count)}%)` : 0 }} /></span>
                <span className="text-right tabular-nums">{f.count}{i > 0 && <span className="text-muted-foreground"> ({percent(f.count, s.funnel[0].count)})</span>}</span>
              </li>
            ))}
          </ul>
        </Panel>
        <div className="grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[repeat(2,minmax(0,1fr))]">
          <Panel title="Which sources reply"><Rates rows={s.by_source} name="Source" /></Panel>
          <Panel title="Which CVs get replies"><Rates rows={s.by_cv} name="CV" /></Panel>
        </div>
      </div>
    </Page>
  );
}
