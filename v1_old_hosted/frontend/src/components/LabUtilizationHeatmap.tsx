"use client";

import { useState } from "react";
import { FlaskConical, Gauge, Save } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { LabUtilizationSummary } from "@/types/timetable";

interface LabUtilizationHeatmapProps {
  labUtilization?: LabUtilizationSummary | null;
  canEdit: boolean;
  onNotify: (msg: string) => void;
  onRefresh: () => Promise<void>;
}

const DAY_ORDER = ["MON", "TUE", "WED", "THU", "FRI"];

export function LabUtilizationHeatmap({
  labUtilization,
  canEdit,
  onNotify,
  onRefresh,
}: LabUtilizationHeatmapProps) {
  const [targetPct, setTargetPct] = useState<number>(labUtilization?.target_utilization_pct ?? 50);
  const [saving, setSaving] = useState(false);

  if (!labUtilization) return null;

  const handleSaveTarget = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await apiFetch("/settings/lab-utilization", {
        method: "PUT",
        body: JSON.stringify({ target_utilization_pct: targetPct, working_hours_per_day: 6 }),
      });
      await onRefresh();
      onNotify(`Saved target laboratory utilization (${targetPct}%).`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to save utilization target");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
      {/* Header Metrics */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-sm font-bold text-[#1E3A5F] flex items-center gap-2">
            <Gauge className="h-4 w-4" /> Laboratory Utilization Analytics &amp; Heatmap (P1–P6 Capacity)
          </h2>
          <p className="mt-0.5 text-xs text-slate-500">
            {labUtilization.advisory_note}
          </p>
        </div>

        {canEdit && (
          <form onSubmit={handleSaveTarget} className="flex items-center gap-2 text-xs">
            <label className="flex items-center gap-1.5 font-semibold text-slate-700">
              Target %
              <input
                type="number"
                min={10}
                max={100}
                step={5}
                value={targetPct}
                onChange={(e) => setTargetPct(Number(e.target.value))}
                className="w-16 rounded border border-slate-300 px-2 py-1 text-center font-mono"
              />
            </label>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1 rounded-lg bg-[#1E3A5F] px-2.5 py-1.5 font-semibold text-white hover:bg-[#152943] disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" /> Save
            </button>
          </form>
        )}
      </div>

      {/* KPI Cards */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div className="text-slate-500 font-medium">Overall Utilization</div>
          <div
            className={`mt-1 text-xl font-bold font-mono ${
              labUtilization.target_achieved ? "text-emerald-700" : "text-amber-700"
            }`}
          >
            {labUtilization.overall_utilization_pct}%
          </div>
          <div className="text-[11px] text-slate-500">Target: {labUtilization.target_utilization_pct}%</div>
        </div>

        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div className="text-slate-500 font-medium">Occupied vs Available</div>
          <div className="mt-1 text-xl font-bold font-mono text-[#1E3A5F]">
            {labUtilization.occupied_hours} / {labUtilization.total_available_hours}h
          </div>
          <div className="text-[11px] text-slate-500">Across {labUtilization.labs.length} labs (30h/lab)</div>
        </div>

        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div className="text-slate-500 font-medium">Unused Lab Capacity</div>
          <div className="mt-1 text-xl font-bold font-mono text-slate-800">{labUtilization.unused_hours}h</div>
          <div className="text-[11px] text-slate-500">Open P1–P6 laboratory periods</div>
        </div>

        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div className="text-slate-500 font-medium">Max Feasible Ceiling</div>
          <div className="mt-1 text-xl font-bold font-mono text-indigo-700">
            {labUtilization.max_feasible_utilization_pct}%
          </div>
          <div className="text-[11px] text-slate-500">Based purely on approved practical demand</div>
        </div>
      </div>

      {/* Visual Slot-by-Slot Heatmap Grid */}
      <div className="table-wrapper rounded-lg border border-slate-200" tabIndex={0} role="region" aria-label="Laboratory Utilization Heatmap">
        <table className="w-full min-w-[920px] border-separate border-spacing-0 text-left text-[11px]">
          <thead className="sticky top-0 bg-slate-100">
            <tr>
              <th className="border-b border-r border-slate-200 px-3 py-2 font-bold text-[#1E3A5F]">Lab</th>
              <th className="border-b border-r border-slate-200 px-3 py-2 font-bold">Weekly % (Occ/Unused)</th>
              {DAY_ORDER.map((dn) => (
                <th key={dn} className="border-b border-r border-slate-200 px-2 py-2 text-center font-bold last:border-r-0">
                  {dn} (P1–P6)
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {labUtilization.labs.map((lab) => {
              const barColor =
                lab.utilization_pct >= 50
                  ? "bg-emerald-600"
                  : lab.utilization_pct >= 30
                    ? "bg-sky-600"
                    : "bg-amber-500";
              return (
                <tr key={lab.room_id} className="hover:bg-slate-50/50">
                  <td className="border-b border-r border-slate-200 px-3 py-2 font-mono font-bold text-[#1E3A5F]">
                    <span className="inline-flex items-center gap-1">
                      <FlaskConical className="h-3.5 w-3.5" /> {lab.room_code}
                    </span>
                  </td>
                  <td className="border-b border-r border-slate-200 px-3 py-2">
                    <div className="flex items-center justify-between gap-2 font-mono font-semibold">
                      <span>{lab.utilization_pct}%</span>
                      <span className="text-[10px] text-slate-500">
                        {lab.occupied_hours}h / -{lab.unused_hours}h
                      </span>
                    </div>
                    <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                      <div className={`h-full ${barColor}`} style={{ width: `${Math.min(100, lab.utilization_pct)}%` }} />
                    </div>
                  </td>
                  {DAY_ORDER.map((dn, dIdx) => {
                    const cells = lab.heatmap
                      .filter((c) => c.day_of_week === dIdx)
                      .sort((a, b) => a.period_no - b.period_no);
                    const dPct = lab.daily_utilization_pct[dn] || 0;
                    return (
                      <td key={dn} className="border-b border-r border-slate-200 p-1.5 last:border-r-0">
                        <div className="flex items-center gap-0.5">
                          {cells.map((c) => (
                            <div
                              key={c.period_no}
                              title={
                                c.occupied
                                  ? `${dn} P${c.period_no}: ${c.division_name} ${c.group_name} ${c.subject_short_name} (${c.faculty_code})`
                                  : `${dn} P${c.period_no}: Open`
                              }
                              className={`flex h-6 flex-1 items-center justify-center rounded text-[9px] font-bold ${
                                c.occupied
                                  ? "bg-indigo-600 text-white"
                                  : "bg-slate-100 text-slate-400"
                              }`}
                            >
                              {c.occupied ? c.division_name.replace("-", "") : `P${c.period_no}`}
                            </div>
                          ))}
                        </div>
                        <div className="mt-0.5 text-center font-mono text-[9px] text-slate-500">
                          {lab.daily_occupied_hours[dn] || 0}/6h ({dPct}%)
                        </div>
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
