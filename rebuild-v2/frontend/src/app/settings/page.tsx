"use client";

import { useEffect, useState } from "react";
import { Save } from "lucide-react";
import { apiRequest } from "@/lib/api";
import type { BreakBandConfig, PeriodSlotConfig } from "@/types/timetable";

interface SettingsData {
  days: string[];
  periods: PeriodSlotConfig[];
  breaks: BreakBandConfig[];
  p7_duration_minutes: number;
  p7_locked: boolean;
  lab_target_utilization_pct: number;
}

export default function SettingsPage() {
  const [data, setData] = useState<SettingsData | null>(null);
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");

  useEffect(() => {
    apiRequest<SettingsData>("/setup/settings")
      .then(setData)
      .catch((err) => setStatusMsg(err instanceof Error ? err.message : "Failed to load settings"));
  }, []);

  const updateP7Duration = (mins: number) => {
    if (!data) return;
    const updatedPeriods = data.periods.map((p) => {
      if (!p.is_p7) return p;
      const [sh, sm] = p.start_time.split(":").map(Number);
      const total = sh * 60 + sm + mins;
      const eh = String(Math.floor(total / 60)).padStart(2, "0");
      const em = String(total % 60).padStart(2, "0");
      return { ...p, duration_minutes: mins, end_time: `${eh}:${em}` };
    });
    setData({ ...data, p7_duration_minutes: mins, periods: updatedPeriods });
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!data) return;
    setSaving(true);
    setStatusMsg("");
    try {
      const saved = await apiRequest<SettingsData>("/setup/settings", {
        method: "PUT",
        body: JSON.stringify(data),
      });
      setData(saved);
      setStatusMsg("Schedule settings saved.");
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  };

  if (!data) {
    return <div className="h-48 animate-pulse rounded-xl bg-slate-200" />;
  }

  return (
    <section className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Schedule Settings</h1>
        <p className="text-sm text-slate-600">
          Configure P7 flexible timing, break bands, and laboratory utilization target.
        </p>
      </div>

      {statusMsg && (
        <div className="rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-800">{statusMsg}</div>
      )}

      <form onSubmit={handleSave} className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">P7 Duration (minutes)</label>
            <div className="flex gap-2">
              {[30, 45].map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => updateP7Duration(preset)}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-medium ${
                    data.p7_duration_minutes === preset
                      ? "border-blue-600 bg-blue-50 text-blue-700"
                      : "border-slate-300 text-slate-700"
                  }`}
                >
                  {preset}m
                </button>
              ))}
              <input
                type="number"
                min={15}
                max={120}
                value={data.p7_duration_minutes}
                onChange={(e) => updateP7Duration(Number(e.target.value))}
                className="w-20 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Lock P7 Slot</label>
            <button
              type="button"
              onClick={() => setData({ ...data, p7_locked: !data.p7_locked })}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium ${
                data.p7_locked ? "border-amber-300 bg-amber-50 text-amber-800" : "border-slate-300 text-slate-700"
              }`}
            >
              {data.p7_locked ? "P7 Locked" : "P7 Unlocked"}
            </button>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Lab Target Utilization (%)</label>
            <input
              type="number"
              min={0}
              max={100}
              value={data.lab_target_utilization_pct}
              onChange={(e) => setData({ ...data, lab_target_utilization_pct: Number(e.target.value) })}
              className="w-28 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
        </div>

        <div className="pt-2">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800 disabled:opacity-60"
          >
            <Save className="h-4 w-4" />
            {saving ? "Saving..." : "Save Settings"}
          </button>
        </div>
      </form>
    </section>
  );
}
