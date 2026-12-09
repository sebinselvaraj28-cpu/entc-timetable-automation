"use client";

import { useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  History,
  Lock,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Trash2,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { LabUtilizationHeatmap } from "@/components/LabUtilizationHeatmap";
import { StatusBadge } from "@/components/StatusBadge";
import {
  AdvancedTestGenerateResponse,
  VersionProjection,
  VersionSummary,
} from "@/types/timetable";

interface AdvancedTestModePanelProps {
  projection: VersionProjection | null;
  versions: VersionSummary[];
  canEdit: boolean;
  onNotify: (msg: string) => void;
  onVersionSelected: (versionId: number) => Promise<void>;
  onRefresh: () => Promise<void>;
}

export function AdvancedTestModePanel({
  projection,
  versions,
  canEdit,
  onNotify,
  onVersionSelected,
  onRefresh,
}: AdvancedTestModePanelProps) {
  const [optimizeLabUtil, setOptimizeLabUtil] = useState(true);
  const [targetLabPct, setTargetLabPct] = useState(50);
  const [balanceFaculty, setBalanceFaculty] = useState(true);
  const [minimizeChanges, setMinimizeChanges] = useState(false);
  const [seed, setSeed] = useState(101);
  const [customName, setCustomName] = useState("");
  const [busy, setBusy] = useState(false);
  const [testResult, setTestResult] = useState<AdvancedTestGenerateResponse | null>(null);

  const publishedVersion = useMemo(
    () => versions.find((v) => v.status === "PUBLISHED") || null,
    [versions],
  );
  const experimentalVersions = useMemo(
    () => versions.filter((v) => v.version_type === "EXPERIMENTAL" || v.status === "EXPERIMENTAL"),
    [versions],
  );
  const recoverableVersions = useMemo(
    () => versions.filter((v) => v.status !== "EXPERIMENTAL" && v.version_type !== "EXPERIMENTAL"),
    [versions],
  );

  const handleRunTestEngine = async (mode: "OVERWRITE" | "EXPLORE") => {
    setBusy(true);
    try {
      const nextSeed = mode === "EXPLORE" ? seed + 37 : seed;
      if (mode === "EXPLORE") setSeed(nextSeed);
      const res = await apiFetch<AdvancedTestGenerateResponse>("/timetable/advanced-test/generate", {
        method: "POST",
        body: JSON.stringify({
          base_version_id: publishedVersion?.id || projection?.version.id || null,
          mode,
          name: customName.trim(),
          optimize_lab_utilization: optimizeLabUtil,
          target_lab_utilization_pct: targetLabPct,
          balance_faculty_workload: balanceFaculty,
          minimize_changes: minimizeChanges,
          random_seed: nextSeed,
          max_time_seconds: 30,
        }),
      });
      setTestResult(res);
      await onRefresh();
      if (res.feasible && res.test_version_id) {
        onNotify(
          `Experimental test v${res.test_version_number} ready (${res.impact?.changed_count ?? 0} changed slots, Lab Util: ${res.impact?.utilization_diff.to_overall_pct}%). Approved timetable untouched!`,
        );
      } else {
        onNotify("Experimental solver hit lock/hard-rule infeasibility.");
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Advanced Test generation failed");
    } finally {
      setBusy(false);
    }
  };

  const handleApplyExperimental = async (testVerId: number) => {
    setBusy(true);
    try {
      const approvedProj = await apiFetch<VersionProjection>(
        `/timetable/versions/${testVerId}/apply-experimental`,
        { method: "POST" },
      );
      setTestResult(null);
      await onRefresh();
      await onVersionSelected(approvedProj.version.id);
      onNotify(
        `Confirmed & published v${approvedProj.version.version_number} from Test Mode! Previous approved version preserved for 1-click restore.`,
      );
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Apply failed");
    } finally {
      setBusy(false);
    }
  };

  const handleDiscardExperimental = async (testVerId: number) => {
    setBusy(true);
    try {
      await apiFetch(`/timetable/versions/${testVerId}/discard-experimental`, { method: "POST" });
      if (testResult?.test_version_id === testVerId) setTestResult(null);
      await onRefresh();
      if (publishedVersion) await onVersionSelected(publishedVersion.id);
      onNotify("Discarded experimental version cleanly. Approved production timetable intact.");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Discard failed");
    } finally {
      setBusy(false);
    }
  };

  const handleRestoreVersion = async (verId: number) => {
    setBusy(true);
    try {
      const restored = await apiFetch<VersionProjection>(`/timetable/versions/${verId}/restore`, {
        method: "POST",
      });
      await onRefresh();
      await onVersionSelected(restored.version.id);
      onNotify(`Restored timetable v${restored.version.version_number} (${restored.version.name}) to Published!`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Restore failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Banner Distinguishing Standard Mode vs Experimental Test Mode */}
      <div className="rounded-xl border border-purple-200 bg-purple-50/60 p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full bg-purple-200/70 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-purple-950">
              <Sparkles className="h-3 w-3" /> MODE 2: ADVANCED TEST MODE (EXPERIMENTAL SANDBOX)
            </div>
            <h2 className="mt-1.5 text-base font-bold text-[#1E3A5F]">
              Experimental Scheduling &amp; Overwrite Engine
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Reorganizes all unlocked lectures, practicals, and laboratories across the entire department to resolve conflicts and optimize utilization — while preserving 100% of locked blocks and keeping the approved production timetable safe until confirmation.
            </p>
          </div>
          {publishedVersion && (
            <div className="rounded-lg border border-emerald-200 bg-white px-3 py-2 text-xs">
              <div className="text-[10px] font-bold uppercase text-slate-400">Protected Production Baseline</div>
              <div className="font-bold text-emerald-800">
                v{publishedVersion.version_number} — {publishedVersion.name}
              </div>
            </div>
          )}
        </div>

        {/* Optimization Options */}
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
          <label className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white p-3 font-medium">
            <input
              type="checkbox"
              checked={optimizeLabUtil}
              onChange={(e) => setOptimizeLabUtil(e.target.checked)}
              className="h-4 w-4 rounded text-[#1E3A5F]"
            />
            Optimize Lab Utilization (Target {targetLabPct}%)
          </label>
          <label className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white p-3 font-medium">
            <input
              type="checkbox"
              checked={balanceFaculty}
              onChange={(e) => setBalanceFaculty(e.target.checked)}
              className="h-4 w-4 rounded text-[#1E3A5F]"
            />
            Balance Faculty Daily Workload
          </label>
          <label className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white p-3 font-medium">
            <input
              type="checkbox"
              checked={minimizeChanges}
              onChange={(e) => setMinimizeChanges(e.target.checked)}
              className="h-4 w-4 rounded text-[#1E3A5F]"
            />
            Minimize Unnecessary Changes
          </label>
          <label className="block rounded-lg border border-slate-200 bg-white px-3 py-2">
            <span className="text-[10px] font-bold uppercase text-slate-500">Lab Target % &amp; Label</span>
            <div className="mt-1 flex gap-2">
              <input
                type="number"
                min={10}
                max={100}
                value={targetLabPct}
                onChange={(e) => setTargetLabPct(Number(e.target.value))}
                className="w-14 rounded border border-slate-300 px-1.5 py-0.5 font-mono"
              />
              <input
                type="text"
                placeholder="Test label..."
                value={customName}
                onChange={(e) => setCustomName(e.target.value)}
                className="flex-1 rounded border border-slate-300 px-2 py-0.5"
              />
            </div>
          </label>
        </div>

        {canEdit && (
          <div className="flex flex-wrap items-center gap-3 pt-1 text-xs">
            <button
              type="button"
              disabled={busy}
              onClick={() => handleRunTestEngine("OVERWRITE")}
              className="inline-flex items-center gap-2 rounded-lg bg-[#1E3A5F] px-4 py-2 font-semibold text-white hover:bg-[#152943] disabled:opacity-50"
            >
              <RefreshCw className={`h-4 w-4 ${busy ? "animate-spin" : ""}`} />
              {busy ? "Optimizing Sandbox..." : "REGENERATE / OVERWRITE CURRENT TIMETABLE"}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => handleRunTestEngine("EXPLORE")}
              className="inline-flex items-center gap-2 rounded-lg border border-purple-400 bg-white px-4 py-2 font-semibold text-purple-900 hover:bg-purple-100 disabled:opacity-50"
            >
              <Sparkles className="h-4 w-4" /> Explore Alternative Arrangement
            </button>
          </div>
        )}
      </div>

      {/* Live Experimental Impact & Diff Preview */}
      {testResult && (
        <div className="rounded-xl border border-indigo-200 bg-white p-5 shadow-xs space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              {testResult.feasible ? (
                <CheckCircle2 className="h-5 w-5 text-emerald-600" />
              ) : (
                <AlertTriangle className="h-5 w-5 text-rose-600" />
              )}
              <div>
                <h3 className="text-sm font-bold text-[#1E3A5F]">
                  {testResult.feasible
                    ? `Experimental Preview Ready — Test v${testResult.test_version_number} (${testResult.solver_status}, ${testResult.solve_time_ms}ms)`
                    : "Experimental Generation Blocked"}
                </h3>
                {testResult.impact && (
                  <p className="text-slate-600">
                    Changed: <strong>{testResult.impact.changed_count}</strong> · Unchanged:{" "}
                    <strong>{testResult.impact.unchanged_count}</strong> · Locked Preserved:{" "}
                    <strong>{testResult.impact.locked_count}</strong> · Lab Changes:{" "}
                    <strong>{testResult.impact.lab_changes_count}</strong> · Lab Util:{" "}
                    <strong>
                      {testResult.impact.utilization_diff.from_overall_pct}% →{" "}
                      {testResult.impact.utilization_diff.to_overall_pct}%
                    </strong>{" "}
                    ({testResult.impact.utilization_diff.delta_pct >= 0 ? "+" : ""}
                    {testResult.impact.utilization_diff.delta_pct}%)
                  </p>
                )}
              </div>
            </div>

            {testResult.feasible && testResult.test_version_id && canEdit && (
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => onVersionSelected(testResult.test_version_id!)}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-800 hover:bg-slate-50"
                >
                  Inspect Full Test Grid
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => handleDiscardExperimental(testResult.test_version_id!)}
                  className="inline-flex items-center gap-1 rounded-lg border border-rose-200 px-3 py-1.5 font-semibold text-rose-700 hover:bg-rose-50"
                >
                  <Trash2 className="h-3.5 w-3.5" /> Discard Test
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => handleApplyExperimental(testResult.test_version_id!)}
                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-700 px-4 py-1.5 font-semibold text-white hover:bg-emerald-800"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" /> Confirm &amp; Overwrite Approved
                </button>
              </div>
            )}
          </div>

          {testResult.impact && (
            <div className="table-wrapper max-h-64 rounded-lg border border-slate-200" tabIndex={0} role="region" aria-label="Experimental diff changes">
              <table className="w-full border-separate border-spacing-0 text-left text-[11px]">
                <thead className="sticky top-0 bg-slate-100">
                  <tr>
                    <th className="border-b border-slate-200 px-3 py-2">Change</th>
                    <th className="border-b border-slate-200 px-3 py-2">Class</th>
                    <th className="border-b border-slate-200 px-3 py-2">Subject</th>
                    <th className="border-b border-slate-200 px-3 py-2">Faculty</th>
                    <th className="border-b border-slate-200 px-3 py-2">From Slot</th>
                    <th className="border-b border-slate-200 px-3 py-2">Proposed Slot</th>
                  </tr>
                </thead>
                <tbody>
                  {testResult.impact.diff
                    .filter((d) => d.change_type !== "UNCHANGED")
                    .slice(0, 80)
                    .map((d, idx) => (
                      <tr key={idx} className="hover:bg-slate-50">
                        <td className="border-b border-slate-100 px-3 py-1.5">
                          <StatusBadge status={d.change_type} />
                        </td>
                        <td className="border-b border-slate-100 px-3 py-1.5 font-semibold">
                          {d.division_name} {d.practical_group_name ? `(${d.practical_group_name})` : ""}
                        </td>
                        <td className="border-b border-slate-100 px-3 py-1.5">{d.subject_name}</td>
                        <td className="border-b border-slate-100 px-3 py-1.5 font-mono">{d.faculty_display}</td>
                        <td className="border-b border-slate-100 px-3 py-1.5 font-mono text-slate-500">{d.from_slot || "—"}</td>
                        <td className="border-b border-slate-100 px-3 py-1.5 font-mono font-bold text-[#1E3A5F]">
                          {d.to_slot || "—"}
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Lab Utilization Heatmap in Current / Test View */}
      {projection && (
        <LabUtilizationHeatmap
          labUtilization={projection.occupancy.lab_utilization}
          canEdit={canEdit}
          onNotify={onNotify}
          onRefresh={onRefresh}
        />
      )}

      {/* Active Experimental Sandbox Versions + Approved Version Recovery */}
      <div className="grid gap-6 lg:grid-cols-2 text-xs">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-3">
          <h3 className="text-sm font-bold text-[#1E3A5F] flex items-center gap-2">
            <FlaskConical className="h-4 w-4 text-purple-700" /> Experimental Test Versions
          </h3>
          {experimentalVersions.length === 0 ? (
            <p className="text-slate-500">No experimental test versions saved yet.</p>
          ) : (
            <div className="space-y-2">
              {experimentalVersions.map((ev) => (
                <div key={ev.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-purple-200 bg-purple-50/40 p-3">
                  <div>
                    <div className="font-bold text-slate-900 flex items-center gap-1.5">
                      <span>v{ev.version_number} — {ev.name}</span>
                      <StatusBadge status={ev.status} />
                    </div>
                    <div className="mt-0.5 text-[11px] text-slate-600 font-mono">
                      Conflicts: {ev.hard_conflicts_count} · Sched: {ev.total_scheduled_hours}/{ev.total_required_hours}h
                    </div>
                  </div>
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      onClick={() => onVersionSelected(ev.id)}
                      className="rounded border border-slate-300 bg-white px-2.5 py-1 font-semibold hover:bg-slate-50"
                    >
                      View Grid
                    </button>
                    {canEdit && ev.status === "EXPERIMENTAL" && (
                      <>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleApplyExperimental(ev.id)}
                          className="rounded bg-emerald-700 px-2.5 py-1 font-semibold text-white hover:bg-emerald-800"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleDiscardExperimental(ev.id)}
                          className="rounded border border-rose-200 bg-white px-2.5 py-1 font-semibold text-rose-700 hover:bg-rose-50"
                        >
                          Discard
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-3">
          <h3 className="text-sm font-bold text-[#1E3A5F] flex items-center gap-2">
            <History className="h-4 w-4" /> Recoverable Approved &amp; Archived Versions
          </h3>
          <div className="space-y-2 max-h-72 overflow-y-auto">
            {recoverableVersions.map((v) => (
              <div key={v.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50/70 p-3">
                <div>
                  <div className="font-bold text-slate-900 flex items-center gap-1.5">
                    <span>v{v.version_number} — {v.name}</span>
                    <StatusBadge status={v.status} />
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-500 font-mono">
                    {v.solver_status} · Conflicts: {v.hard_conflicts_count} · By {v.created_by}
                  </div>
                </div>
                <div className="flex gap-1.5">
                  <button
                    type="button"
                    onClick={() => onVersionSelected(v.id)}
                    className="rounded border border-slate-300 bg-white px-2.5 py-1 font-semibold hover:bg-slate-50"
                  >
                    Open
                  </button>
                  {canEdit && v.status !== "PUBLISHED" && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleRestoreVersion(v.id)}
                      className="inline-flex items-center gap-1 rounded bg-[#1E3A5F] px-2.5 py-1 font-semibold text-white hover:bg-[#152943]"
                    >
                      <RotateCcw className="h-3 w-3" /> Restore
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
