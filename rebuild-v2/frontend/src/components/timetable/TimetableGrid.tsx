"use client";

import { Lock } from "lucide-react";
import type { BreakBandConfig, PeriodSlotConfig, ScheduledSessionItem } from "@/types/timetable";

interface TimetableGridProps {
  days: string[];
  periods: PeriodSlotConfig[];
  breaks: BreakBandConfig[];
  sessions: ScheduledSessionItem[];
  editable: boolean;
  onSelectSession: (session: ScheduledSessionItem) => void;
  onDropSession?: (session: ScheduledSessionItem, targetDay: number, targetPeriod: number) => void;
}

export function TimetableGrid({
  days,
  periods,
  breaks,
  sessions,
  editable,
  onSelectSession,
  onDropSession,
}: TimetableGridProps) {
  const breakAfterMap = new Map<number, BreakBandConfig>();
  for (const brk of breaks) {
    breakAfterMap.set(brk.after_period, brk);
  }

  // Build ordered columns: Period | Break | Period ...
  const columns: Array<{ kind: "period"; period: PeriodSlotConfig } | { kind: "break"; brk: BreakBandConfig }> = [];
  for (const p of periods) {
    columns.push({ kind: "period", period: p });
    const brk = breakAfterMap.get(p.period_no);
    if (brk) columns.push({ kind: "break", brk });
  }

  const tint = (name: string) => `hsl(${[...name].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7)} 70% 93%)`;

  const getSessionsAt = (dayIdx: number, periodNo: number) =>
    sessions.filter(
      (s) =>
        s.day_of_week === dayIdx &&
        s.start_period <= periodNo &&
        periodNo < s.start_period + s.duration_periods
    );

  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-xs">
      <table className="w-full min-w-[820px] border-collapse text-left text-xs">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50/90 text-slate-700">
            <th className="w-28 px-3 py-2.5 font-semibold">Day</th>
            {columns.map((col, idx) =>
              col.kind === "break" ? (
                <th
                  key={`brk-${col.brk.id}-${idx}`}
                  className="w-12 border-x border-amber-200/80 bg-amber-50/70 px-1 py-2 text-center text-[10px] font-semibold uppercase tracking-wider text-amber-800"
                >
                  <div>{col.brk.label.split(" ")[0]}</div>
                  <div className="font-normal text-amber-700">{col.brk.duration_minutes}m</div>
                </th>
              ) : (
                <th key={`p-${col.period.period_no}`} className="border-l border-slate-200 px-2.5 py-2 font-semibold">
                  <div className="flex items-center justify-between">
                    <span>{col.period.label}</span>
                    {col.period.is_p7 && (
                      <span className="rounded bg-slate-200 px-1 py-0.5 text-[10px] font-medium text-slate-700">
                        {col.period.duration_minutes}m
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] font-normal text-slate-500">
                    {col.period.start_time}–{col.period.end_time}
                  </div>
                </th>
              )
            )}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-200">
          {days.map((dayName, dayIdx) => (
            <tr key={dayName} className="align-top">
              <td className="bg-slate-50/50 px-3 py-3 font-semibold text-slate-800">{dayName}</td>
              {columns.map((col, colIdx) => {
                if (col.kind === "break") {
                  // One vertical block per break, spanning every day.
                  return dayIdx === 0 ? (
                    <td key={`brk-cell-${colIdx}`} rowSpan={days.length} className="border-x border-amber-300 bg-amber-100 text-center align-middle">
                      <span className="inline-block rotate-180 whitespace-nowrap text-xs font-semibold tracking-wide text-amber-900 [writing-mode:vertical-rl]">
                        {col.brk.label.charAt(0) + col.brk.label.slice(1).toLowerCase()}
                      </span>
                    </td>
                  ) : null;
                }

                const pNo = col.period.period_no;
                const cellSessions = getSessionsAt(dayIdx, pNo);

                return (
                  <td
                    key={`cell-${dayIdx}-${pNo}`}
                    onDragOver={(e) => {
                      if (editable && onDropSession) e.preventDefault();
                    }}
                    onDrop={(e) => {
                      if (!editable || !onDropSession) return;
                      e.preventDefault();
                      const raw = e.dataTransfer.getData("application/json");
                      if (!raw) return;
                      try {
                        const dropped = JSON.parse(raw) as ScheduledSessionItem;
                        onDropSession(dropped, dayIdx, pNo);
                      } catch {
                        // Ignore malformed drag payload
                      }
                    }}
                    className="min-h-[72px] border-l border-slate-200 p-1.5 align-top transition-colors hover:bg-slate-50/70"
                  >
                    <div className="space-y-1.5">
                      {cellSessions.map((s) => {
                        const isPractical = s.session_type === "PRACTICAL" || s.session_type === "TUTORIAL";
                        return (
                          <button
                            key={`${s.id}-${pNo}`}
                            type="button"
                            draggable={editable && !s.is_locked}
                            onDragStart={(e) => {
                              e.dataTransfer.setData("application/json", JSON.stringify(s));
                            }}
                            onClick={() => onSelectSession(s)}
                            style={{ borderLeftColor: s.faculty_color || "#1d4ed8", backgroundColor: tint(s.subject_short_name || "") }}
                            className={`w-full rounded-lg border border-slate-200 border-l-4 px-2 py-1.5 text-left shadow-2xs transition hover:shadow-xs ${
                              isPractical ? "border-dashed" : ""
                            }`}
                          >
                            <div className="flex items-center justify-between gap-1">
                              <span className="truncate font-semibold text-slate-900">
                                {s.custom_label || s.subject_short_name}
                              </span>
                              <div className="flex items-center gap-1">
                                {s.practical_group_name && (
                                  <span className="rounded bg-indigo-100 px-1 py-0.5 text-[10px] font-medium text-indigo-800">
                                    {s.practical_group_name}
                                  </span>
                                )}
                                {s.is_locked && <Lock className="h-3 w-3 text-amber-600" />}
                              </div>
                            </div>
                            <div className="mt-0.5 flex items-center justify-between text-[11px] text-slate-600">
                              <span>
                                {s.division_name} · {s.faculty_code}
                              </span>
                              <span className="font-medium text-slate-700">{s.room_code || "—"}</span>
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
