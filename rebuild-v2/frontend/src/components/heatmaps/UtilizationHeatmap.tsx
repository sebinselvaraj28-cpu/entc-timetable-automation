"use client";

interface HeatmapCell {
  day_of_week: number;
  period_no: number;
  occupied: boolean;
  division_name: string;
  subject_short_name: string;
  session_type: string;
  faculty_code: string;
  batch_name: string;
}

export interface RoomHeatmapItem {
  room_id: number;
  room_code: string;
  room_name: string;
  room_type: string;
  occupied_slots: number;
  total_slots: number;
  utilization_pct: number;
  cells: HeatmapCell[];
}

interface UtilizationHeatmapProps {
  title: string;
  subtitle: string;
  items: RoomHeatmapItem[];
  days: string[];
  targetPct?: number;
}

export function UtilizationHeatmap({ title, subtitle, items, days, targetPct = 50 }: UtilizationHeatmapProps) {
  const periods = [1, 2, 3, 4, 5, 6];

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-base font-semibold text-slate-900">{title}</h2>
        <p className="text-xs text-slate-500">{subtitle}</p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {items.map((room) => {
          const cellMap = new Map<string, HeatmapCell>();
          for (const c of room.cells) {
            cellMap.set(`${c.day_of_week}-${c.period_no}`, c);
          }

          return (
            <div key={room.room_id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <div className="mb-3 flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">{room.room_code}</h3>
                  <p className="text-xs text-slate-500">{room.room_name}</p>
                </div>
                <div className="text-right">
                  <span
                    className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                      room.utilization_pct >= targetPct
                        ? "bg-emerald-50 text-emerald-700"
                        : "bg-slate-100 text-slate-700"
                    }`}
                  >
                    {room.utilization_pct}% ({room.occupied_slots}/{room.total_slots})
                  </span>
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-[11px]">
                  <thead>
                    <tr className="text-slate-500">
                      <th className="py-1 pr-2 text-left font-medium">Day</th>
                      {periods.map((p) => (
                        <th key={p} className="px-1 py-1 text-center font-medium">
                          P{p}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {days.map((dayName, dIdx) => (
                      <tr key={dayName}>
                        <td className="py-1 pr-2 font-medium text-slate-700">{dayName.slice(0, 3)}</td>
                        {periods.map((pNo) => {
                          const cell = cellMap.get(`${dIdx}-${pNo}`);
                          const occupied = cell?.occupied ?? false;
                          return (
                            <td key={pNo} className="p-0.5">
                              <div
                                title={
                                  occupied && cell
                                    ? `${cell.division_name} · ${cell.subject_short_name} (${cell.session_type}) · ${cell.faculty_code}${
                                        cell.batch_name ? ` · ${cell.batch_name}` : ""
                                      }`
                                    : "Free"
                                }
                                className={`flex h-7 items-center justify-center rounded px-1 text-[10px] font-medium ${
                                  occupied
                                    ? cell?.session_type === "PRACTICAL"
                                      ? "bg-indigo-100 text-indigo-800"
                                      : "bg-blue-100 text-blue-800"
                                    : "bg-slate-50 text-slate-400"
                                }`}
                              >
                                {occupied ? `${cell?.division_name}` : "Free"}
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
