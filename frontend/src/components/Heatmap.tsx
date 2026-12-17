import { useEffect, useMemo, useRef, useState } from "react";
import { day, plural } from "@/lib/format";

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** One square per day. The strongest shade means the daily goal was met. */
export function Heatmap({ days, today, goal, weeks = 53 }: { days: Record<string, number>; today: string; goal: number; weeks?: number }) {
  const scroller = useRef<HTMLDivElement>(null);
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null);

  const { columns, months } = useMemo(() => {
    const [y, m, d] = today.split("-").map(Number);
    const end = new Date(y, m - 1, d);
    const monday = new Date(y, m - 1, d - ((end.getDay() + 6) % 7) - (weeks - 1) * 7);
    const months: { at: number; label: string }[] = [];
    const columns = Array.from({ length: weeks }, (_, w) =>
      Array.from({ length: 7 }, (_, i) => {
        const date = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + w * 7 + i);
        if (date.getDate() === 1 && w < weeks - 1) months.push({ at: w, label: date.toLocaleDateString("en-GB", { month: "short" }) });
        return date > end ? null : iso(date);
      }));
    return { columns, months };
  }, [today, weeks]);

  useEffect(() => { scroller.current?.scrollTo({ left: 99999 }); }, [columns]);

  const level = (n: number) => (n === 0 ? 0 : n >= goal ? 4 : n >= goal * 0.6 ? 3 : n >= goal * 0.25 ? 2 : 1);
  const show = (el: HTMLElement, key: string) => {
    const box = el.getBoundingClientRect();
    const n = days[key] ?? 0;
    setTip({ x: Math.min(Math.max(box.left + box.width / 2, 90), innerWidth - 90), y: box.top, text: `${n ? plural(n, "application") : "No applications"}, ${day(key, { weekday: "short", day: "numeric", month: "short" })}` });
  };

  return (
    <div>
      <div ref={scroller} className="overflow-x-auto pb-2" onScroll={() => setTip(null)}>
        <div className="w-max" onPointerLeave={() => setTip(null)}>
          <div className="relative mb-1 ml-8 h-4 text-xs text-muted-foreground" aria-hidden>
            {months.map((m) => <span key={`${m.at}${m.label}`} className="absolute" style={{ left: m.at * 16 }}>{m.label}</span>)}
          </div>
          <div className="flex gap-[3px]">
            <div className="mr-1 grid w-6 grid-rows-7 gap-[3px] text-[11px] leading-[13px] text-muted-foreground" aria-hidden>
              {["Mon", "", "Wed", "", "Fri", "", ""].map((l, i) => <span key={i} className="h-[13px]">{l}</span>)}
            </div>
            {columns.map((week, w) => (
              <div key={w} className="grid grid-rows-7 gap-[3px]">
                {week.map((key, i) => key
                  ? <span key={key} onPointerEnter={(e) => show(e.currentTarget, key)} onPointerDown={(e) => show(e.currentTarget, key)}
                      className={key === today ? "size-[13px] rounded-[3px] outline-2 outline-offset-1 outline-foreground/50" : "size-[13px] rounded-[3px]"}
                      style={{ background: `var(--heat-${level(days[key] ?? 0)})` }} />
                  : <span key={i} className="size-[13px]" />)}
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="mt-1 flex items-center justify-end gap-1.5 text-xs text-muted-foreground">
        <span>Less</span>
        {[0, 1, 2, 3, 4].map((l) => <span key={l} className="size-[13px] rounded-[3px]" style={{ background: `var(--heat-${l})` }} />)}
        <span>{goal} a day</span>
      </div>
      {tip && (
        <div role="status" className="pointer-events-none fixed z-50 -translate-x-1/2 -translate-y-[calc(100%+6px)] rounded-md bg-foreground px-2.5 py-1.5 text-xs whitespace-nowrap text-background" style={{ left: tip.x, top: tip.y }}>
          {tip.text}
        </div>
      )}
    </div>
  );
}
