"use client";

import { useCallback, useEffect, useState } from "react";
import { CalendarOff, CheckCircle2, Palette, ShieldAlert, UserCheck, Users } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";
import {
  AffectedAbsenceSession,
  FacultyManagementResponse,
  VersionProjection,
} from "@/types/timetable";

interface FacultyManagementPanelProps {
  versionId: number | null;
  days: string[];
  canEdit: boolean;
  onNotify: (msg: string) => void;
  onProjectionUpdated: (projection: VersionProjection, msg: string) => void;
}

export function FacultyManagementPanel({
  versionId,
  days,
  canEdit,
  onNotify,
  onProjectionUpdated,
}: FacultyManagementPanelProps) {
  const [data, setData] = useState<FacultyManagementResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  // Threshold settings state
  const [maxDaily, setMaxDaily] = useState(4);
  const [maxWeekly, setMaxWeekly] = useState(20);
  const [maxConsec, setMaxConsec] = useState(3);
  const [allowYellow, setAllowYellow] = useState(true);

  // Mark absent form state
  const [absFacId, setAbsFacId] = useState<number>(0);
  const [absType, setAbsType] = useState<"ABSENT_DAY" | "ABSENT_SLOTS" | "ABSENT_RANGE">("ABSENT_DAY");
  const [absDay, setAbsDay] = useState<number>(0);
  const [absPeriod, setAbsPeriod] = useState<number>(1);
  const [absStartDate, setAbsStartDate] = useState("");
  const [absEndDate, setAbsEndDate] = useState("");
  const [absReason, setAbsReason] = useState("Medical / Official Leave");

  // Substitution workflow state
  const [selectedAbsenceId, setSelectedAbsenceId] = useState<number | null>(null);
  const [affectedSessions, setAffectedSessions] = useState<AffectedAbsenceSession[]>([]);
  const [selectedReplacements, setSelectedReplacements] = useState<Record<number, number>>({});
  const [activeAbsenceMeta, setActiveAbsenceMeta] = useState<{
    faculty_code: string;
    faculty_name: string;
    day_name: string;
    reason: string;
  } | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const q = versionId ? `?version_id=${versionId}` : "";
      const res = await apiFetch<FacultyManagementResponse>(`/faculty/management${q}`);
      setData(res);
      setMaxDaily(res.thresholds.max_daily_hours);
      setMaxWeekly(res.thresholds.max_weekly_hours);
      setMaxConsec(res.thresholds.max_consecutive_hours);
      setAllowYellow(res.thresholds.allow_yellow_warnings);
      if (res.profiles.length > 0 && absFacId === 0) {
        setAbsFacId(res.profiles[0].id);
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to load faculty management data");
    } finally {
      setLoading(false);
    }
  }, [versionId, absFacId, onNotify]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleColorChange = async (facultyId: number, colorHex: string) => {
    if (!canEdit) return;
    try {
      await apiFetch(`/faculty/${facultyId}`, {
        method: "PATCH",
        body: JSON.stringify({ color_hex: colorHex }),
      });
      await loadData();
      if (versionId) {
        const proj = await apiFetch<VersionProjection>(`/timetable/versions/${versionId}`);
        onProjectionUpdated(proj, "Updated faculty colour palette across timetable views.");
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Color update failed");
    }
  };

  const handleSaveThresholds = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await apiFetch("/settings/workload-thresholds", {
        method: "PUT",
        body: JSON.stringify({
          max_daily_hours: maxDaily,
          max_weekly_hours: maxWeekly,
          max_consecutive_hours: maxConsec,
          allow_yellow_warnings: allowYellow,
        }),
      });
      await loadData();
      if (versionId) {
        const proj = await apiFetch<VersionProjection>(`/timetable/versions/${versionId}`);
        onProjectionUpdated(proj, "Saved department faculty workload thresholds.");
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to save thresholds");
    } finally {
      setBusy(false);
    }
  };

  const handleAnalyzeAbsence = async (absenceId: number) => {
    setBusy(true);
    try {
      const q = versionId ? `?version_id=${versionId}` : "";
      const res = await apiFetch<{
        absence: { id: number; faculty_code: string; faculty_name: string; day_name: string; reason: string };
        affected_sessions: AffectedAbsenceSession[];
      }>(`/faculty/absences/${absenceId}/suggestions${q}`);
      setSelectedAbsenceId(absenceId);
      setActiveAbsenceMeta(res.absence);
      setAffectedSessions(res.affected_sessions);
      const defaults: Record<number, number> = {};
      res.affected_sessions.forEach((item) => {
        if (!item.is_locked && item.candidates.length > 0) {
          defaults[item.session_id] = item.candidates[0].faculty_id;
        }
      });
      setSelectedReplacements(defaults);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to analyze absence");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateAbsence = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!absFacId) return;
    setBusy(true);
    try {
      const created = await apiFetch<{ id: number }>("/faculty/absences", {
        method: "POST",
        body: JSON.stringify({
          faculty_id: absFacId,
          absence_type: absType,
          day_of_week: absType === "ABSENT_RANGE" ? null : absDay,
          period_no: absType === "ABSENT_SLOTS" ? absPeriod : null,
          start_date: absType === "ABSENT_RANGE" ? absStartDate : null,
          end_date: absType === "ABSENT_RANGE" ? absEndDate : null,
          reason: absReason,
        }),
      });
      await loadData();
      await handleAnalyzeAbsence(created.id);
      if (versionId) {
        const proj = await apiFetch<VersionProjection>(`/timetable/versions/${versionId}`);
        onProjectionUpdated(proj, "Recorded faculty absence and calculated eligible replacement suggestions.");
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to mark absence");
    } finally {
      setBusy(false);
    }
  };

  const handleClearAbsence = async (absenceId: number) => {
    setBusy(true);
    try {
      await apiFetch(`/faculty/absences/${absenceId}`, { method: "DELETE" });
      if (selectedAbsenceId === absenceId) {
        setSelectedAbsenceId(null);
        setAffectedSessions([]);
      }
      await loadData();
      if (versionId) {
        const proj = await apiFetch<VersionProjection>(`/timetable/versions/${versionId}`);
        onProjectionUpdated(proj, "Cleared faculty absence.");
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to remove absence");
    } finally {
      setBusy(false);
    }
  };

  const handleApplySubstitutions = async () => {
    if (!versionId) return;
    const assignments = Object.entries(selectedReplacements).map(([sid, rfid]) => ({
      session_id: Number(sid),
      replacement_faculty_id: Number(rfid),
    }));
    if (assignments.length === 0) {
      onNotify("Select at least one unlocked affected session replacement first.");
      return;
    }
    setBusy(true);
    try {
      const res = await apiFetch<{ applied_count: number }>(
        `/faculty/substitutions/apply?version_id=${versionId}`,
        {
          method: "POST",
          body: JSON.stringify({
            absence_id: selectedAbsenceId,
            assignments,
            allow_locked: false,
            notes: activeAbsenceMeta ? `Replacement for ${activeAbsenceMeta.faculty_code} (${activeAbsenceMeta.day_name})` : "",
          }),
        },
      );
      await loadData();
      if (selectedAbsenceId) await handleAnalyzeAbsence(selectedAbsenceId);
      const proj = await apiFetch<VersionProjection>(`/timetable/versions/${versionId}`);
      onProjectionUpdated(proj, `Applied ${res.applied_count} conflict-free faculty substitution(s) across Master, Division & Faculty views.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Substitution conflict check failed");
    } finally {
      setBusy(false);
    }
  };

  if (loading && !data) {
    return <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">Loading Faculty Workload &amp; Absence Intelligence...</div>;
  }

  if (!data) return null;

  return (
    <div className="space-y-6">
      {/* 1. Workload Threshold Configuration + Absence Creator */}
      <div className="grid gap-6 lg:grid-cols-2">
        <form onSubmit={handleSaveThresholds} className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-[#1E3A5F] flex items-center gap-2">
              <Users className="h-4 w-4" /> Configurable Workload Thresholds
            </h2>
            {canEdit && (
              <button
                type="submit"
                disabled={busy}
                className="rounded-lg bg-[#1E3A5F] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#152943] disabled:opacity-50"
              >
                Save Thresholds
              </button>
            )}
          </div>
          <div className="grid grid-cols-3 gap-3 text-xs">
            <label className="block">
              <span className="font-semibold text-slate-700">Max Daily Hrs</span>
              <input
                type="number"
                min={1}
                max={6}
                disabled={!canEdit}
                value={maxDaily}
                onChange={(e) => setMaxDaily(Number(e.target.value))}
                className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
              />
            </label>
            <label className="block">
              <span className="font-semibold text-slate-700">Max Weekly Hrs</span>
              <input
                type="number"
                min={4}
                max={30}
                disabled={!canEdit}
                value={maxWeekly}
                onChange={(e) => setMaxWeekly(Number(e.target.value))}
                className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
              />
            </label>
            <label className="block">
              <span className="font-semibold text-slate-700">Max Consecutive</span>
              <input
                type="number"
                min={1}
                max={6}
                disabled={!canEdit}
                value={maxConsec}
                onChange={(e) => setMaxConsec(Number(e.target.value))}
                className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
              />
            </label>
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              disabled={!canEdit}
              checked={allowYellow}
              onChange={(e) => setAllowYellow(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-[#1E3A5F]"
            />
            Show soft YELLOW workload threshold alerts when exceeded during drag-and-drop &amp; validation
          </label>
        </form>

        {/* Mark Faculty Absent Workflow */}
        <form onSubmit={handleCreateAbsence} className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-[#1E3A5F] flex items-center gap-2">
              <CalendarOff className="h-4 w-4 text-rose-600" /> Mark Faculty Unavailable / Absent
            </h2>
            {canEdit && (
              <button
                type="submit"
                disabled={busy}
                className="rounded-lg bg-rose-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-800 disabled:opacity-50"
              >
                Mark Absent &amp; Analyze
              </button>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <label className="block">
              <span className="font-semibold text-slate-700">Faculty Member</span>
              <select
                disabled={!canEdit}
                value={absFacId}
                onChange={(e) => setAbsFacId(Number(e.target.value))}
                className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
              >
                {data.profiles.map((p) => (
                  <option key={p.id} value={p.id}>{p.code} — {p.full_name}</option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="font-semibold text-slate-700">Absence Mode</span>
              <select
                disabled={!canEdit}
                value={absType}
                onChange={(e) => setAbsType(e.target.value as any)}
                className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
              >
                <option value="ABSENT_DAY">Full Day Absent</option>
                <option value="ABSENT_SLOTS">Specific Period Unavailable</option>
                <option value="ABSENT_RANGE">Date Range Unavailable</option>
              </select>
            </label>

            {absType !== "ABSENT_RANGE" ? (
              <label className="block">
                <span className="font-semibold text-slate-700">Weekday</span>
                <select
                  disabled={!canEdit}
                  value={absDay}
                  onChange={(e) => setAbsDay(Number(e.target.value))}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
                >
                  {days.map((d, i) => (
                    <option key={d} value={i}>{d}</option>
                  ))}
                </select>
              </label>
            ) : (
              <label className="block">
                <span className="font-semibold text-slate-700">Start Date</span>
                <input
                  type="date"
                  value={absStartDate}
                  onChange={(e) => setAbsStartDate(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
                />
              </label>
            )}

            {absType === "ABSENT_SLOTS" ? (
              <label className="block">
                <span className="font-semibold text-slate-700">Period (P1–P6)</span>
                <select
                  disabled={!canEdit}
                  value={absPeriod}
                  onChange={(e) => setAbsPeriod(Number(e.target.value))}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
                >
                  {[1, 2, 3, 4, 5, 6].map((p) => (
                    <option key={p} value={p}>P{p}</option>
                  ))}
                </select>
              </label>
            ) : absType === "ABSENT_RANGE" ? (
              <label className="block">
                <span className="font-semibold text-slate-700">End Date</span>
                <input
                  type="date"
                  value={absEndDate}
                  onChange={(e) => setAbsEndDate(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
                />
              </label>
            ) : (
              <label className="block">
                <span className="font-semibold text-slate-700">Reason</span>
                <input
                  type="text"
                  value={absReason}
                  onChange={(e) => setAbsReason(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
                />
              </label>
            )}
          </div>
        </form>
      </div>

      {/* 2. Affected Sessions & Ranked Conflict-Free Replacements */}
      {selectedAbsenceId && activeAbsenceMeta && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-5 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-bold text-[#1E3A5F] flex items-center gap-2">
                <UserCheck className="h-4 w-4 text-indigo-700" />
                Affected Sessions &amp; Eligible Replacements — {activeAbsenceMeta.faculty_code} ({activeAbsenceMeta.faculty_name}) on {activeAbsenceMeta.day_name}
              </h2>
              <p className="text-xs text-slate-600">
                Only non-conflicting replacement faculty are shown. Locked sessions require manual unlock before substitution.
              </p>
            </div>
            {canEdit && affectedSessions.some((a) => !a.is_locked && a.candidates.length > 0) && (
              <button
                type="button"
                disabled={busy}
                onClick={handleApplySubstitutions}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
              >
                <CheckCircle2 className="h-4 w-4" /> Apply Selected Replacements
              </button>
            )}
          </div>

          {affectedSessions.length === 0 ? (
            <div className="rounded-lg border border-emerald-200 bg-white p-4 text-xs font-medium text-emerald-700">
              No scheduled classes are impacted by this absence!
            </div>
          ) : (
            <div className="space-y-2.5">
              {affectedSessions.map((item) => (
                <div
                  key={item.session_id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white p-3 text-xs"
                >
                  <div>
                    <div className="font-bold text-slate-900">
                      {item.division_name} {item.practical_group_name ? `(${item.practical_group_name})` : ""} — {item.subject_name} ({item.session_type})
                    </div>
                    <div className="mt-0.5 font-mono text-[11px] text-slate-500">
                      {item.day_name} P{item.start_period}
                      {item.duration_periods === 2 ? `–P${item.start_period + 1}` : ""} · Room {item.room_code}
                    </div>
                  </div>
                  {item.is_locked ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-3 py-1 font-semibold text-amber-900">
                      <ShieldAlert className="h-3.5 w-3.5" /> Locked Session (Protected)
                    </span>
                  ) : item.candidates.length === 0 ? (
                    <span className="rounded-full bg-rose-100 px-3 py-1 font-semibold text-rose-800">
                      No conflict-free faculty free at P{item.start_period}
                    </span>
                  ) : (
                    <select
                      aria-label={`Select replacement for ${item.subject_short_name}`}
                      value={selectedReplacements[item.session_id] || ""}
                      onChange={(e) =>
                        setSelectedReplacements((prev) => ({
                          ...prev,
                          [item.session_id]: Number(e.target.value),
                        }))
                      }
                      className="min-w-72 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium"
                    >
                      {item.candidates.map((cand) => (
                        <option key={cand.faculty_id} value={cand.faculty_id}>
                          {cand.code} — {cand.full_name} [{cand.eligibility_label}, {cand.current_weekly_hours}h wk, {cand.validation_status}]
                        </option>
                      ))}
                    </select>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 3. Comprehensive Faculty Workload & Availability Dashboard */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-[#1E3A5F] flex items-center gap-2">
              <Palette className="h-4 w-4" /> Faculty Colour-Coded Workload &amp; Availability Matrix
            </h2>
            <p className="text-xs text-slate-500">
              Weekly teaching load, daily P1–P6 distribution, labs assigned, open slots, and active absences.
            </p>
          </div>
        </div>

        <div className="table-wrapper rounded-lg border border-slate-200" tabIndex={0} role="region" aria-label="Faculty workload table">
          <table className="w-full min-w-[980px] border-separate border-spacing-0 text-left text-xs">
            <thead className="sticky top-0 bg-slate-100">
              <tr>
                {["Color", "Faculty", "Weekly", "Lec / PR", "Daily (M-T-W-T-F)", "Classes & Labs", "Free Slots", "Flags & Absences"].map((h) => (
                  <th key={h} className="border-b border-slate-200 px-3 py-2 font-semibold">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.profiles.map((p) => (
                <tr key={p.id} className="hover:bg-slate-50/60">
                  <td className="border-b border-slate-100 px-3 py-2">
                    <input
                      type="color"
                      aria-label={`Color for ${p.code}`}
                      disabled={!canEdit}
                      value={p.color_hex}
                      onChange={(e) => handleColorChange(p.id, e.target.value)}
                      className="h-6 w-8 cursor-pointer rounded border border-slate-300 bg-white p-0.5"
                    />
                  </td>
                  <td className="border-b border-slate-100 px-3 py-2">
                    <div className="flex items-center gap-1.5">
                      <span
                        className="rounded px-1.5 py-0.5 font-mono font-bold text-white"
                        style={{ backgroundColor: p.color_hex }}
                      >
                        {p.code}
                      </span>
                      <span className="font-medium text-slate-900">{p.full_name}</span>
                    </div>
                  </td>
                  <td className="border-b border-slate-100 px-3 py-2 font-mono font-bold">
                    {p.weekly_teaching_hours}h
                    <span className="block text-[10px] font-normal text-slate-500">
                      Distinct: {p.distinct_slot_hours}h · Max consec: {p.max_consecutive_hours}h
                    </span>
                  </td>
                  <td className="border-b border-slate-100 px-3 py-2 font-mono">
                    {p.lecture_count}L / {p.practical_count}P
                  </td>
                  <td className="border-b border-slate-100 px-3 py-2 font-mono">
                    <div className="flex gap-1">
                      {["MON", "TUE", "WED", "THU", "FRI"].map((dn) => {
                        const val = p.daily_hours[dn] || 0;
                        const over = val > p.thresholds.daily;
                        return (
                          <span
                            key={dn}
                            title={`${dn}: ${val}h`}
                            className={`inline-flex h-6 w-6 items-center justify-center rounded text-[10px] font-bold ${
                              over ? "bg-amber-100 text-amber-900 border border-amber-300" : "bg-slate-100 text-slate-700"
                            }`}
                          >
                            {val}
                          </span>
                        );
                      })}
                    </div>
                  </td>
                  <td className="border-b border-slate-100 px-3 py-2 text-[11px]">
                    <div className="font-medium text-slate-800">{p.assigned_classes.join(", ") || "—"}</div>
                    {p.assigned_labs.length > 0 && (
                      <div className="text-indigo-700 font-mono">Labs: {p.assigned_labs.join(", ")}</div>
                    )}
                  </td>
                  <td className="border-b border-slate-100 px-3 py-2">
                    <span className="font-mono font-semibold text-emerald-700">{p.available_periods_count}</span> / 30 free
                  </td>
                  <td className="border-b border-slate-100 px-3 py-2 space-y-1">
                    <div className="flex flex-wrap gap-1">
                      {p.workload_flags.map((fl) => (
                        <StatusBadge key={fl} status={fl} />
                      ))}
                    </div>
                    {p.absences.map((ab) => (
                      <div key={ab.id} className="flex items-center justify-between gap-2 rounded bg-rose-50 px-2 py-1 text-[10px] text-rose-800 border border-rose-200">
                        <span>
                          <strong>ABSENT ({ab.day_name})</strong>: {ab.reason}
                        </span>
                        <div className="flex gap-1.5">
                          <button
                            type="button"
                            onClick={() => handleAnalyzeAbsence(ab.id)}
                            className="font-bold text-indigo-700 underline"
                          >
                            Suggest
                          </button>
                          {canEdit && (
                            <button
                              type="button"
                              onClick={() => handleClearAbsence(ab.id)}
                              className="font-bold text-rose-700 underline"
                            >
                              Clear
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* 4. Faculty Substitution Audit Report */}
      {data.substitutions.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-3">
          <h2 className="text-sm font-bold text-[#1E3A5F]">Faculty Substitution Report</h2>
          <div className="table-wrapper rounded-lg border border-slate-200" tabIndex={0} role="region" aria-label="Substitution audit report">
            <table className="w-full border-separate border-spacing-0 text-left text-xs">
              <thead className="sticky top-0 bg-slate-100">
                <tr>
                  <th className="border-b border-slate-200 px-3 py-2">Original Faculty</th>
                  <th className="border-b border-slate-200 px-3 py-2">Replacement</th>
                  <th className="border-b border-slate-200 px-3 py-2">Slot</th>
                  <th className="border-b border-slate-200 px-3 py-2">Status</th>
                  <th className="border-b border-slate-200 px-3 py-2">Notes</th>
                </tr>
              </thead>
              <tbody>
                {data.substitutions.map((sb) => (
                  <tr key={sb.id} className="hover:bg-slate-50">
                    <td className="border-b border-slate-100 px-3 py-1.5 font-medium">{sb.original_code} — {sb.original_faculty}</td>
                    <td className="border-b border-slate-100 px-3 py-1.5 font-semibold text-emerald-700">{sb.replacement_code} — {sb.replacement_faculty}</td>
                    <td className="border-b border-slate-100 px-3 py-1.5 font-mono">{sb.day_name} P{sb.start_period}</td>
                    <td className="border-b border-slate-100 px-3 py-1.5"><StatusBadge status={sb.status} /></td>
                    <td className="border-b border-slate-100 px-3 py-1.5 text-slate-600">{sb.notes}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
