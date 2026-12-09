"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Clock, Lock, RefreshCw, ShieldAlert, Unlock, X } from "lucide-react";
import { apiFetch } from "@/lib/api";
import {
  FacultyInfo,
  P7Activity,
  P7Config,
  RoomInfo,
  SubjectHoursReportRow,
  SubjectManagerItem,
  VersionProjection,
} from "@/types/timetable";

interface P7ManagementModalProps {
  open: boolean;
  versionId: number | null;
  p7Config: P7Config;
  targetBlock: P7Activity | null;
  faculty: FacultyInfo[];
  rooms: RoomInfo[];
  subjects: SubjectManagerItem[];
  subjectHoursReport: SubjectHoursReportRow[];
  canEdit: boolean;
  onClose: () => void;
  onUpdated: (projection?: VersionProjection, message?: string) => Promise<void>;
}

const PRESET_ACTIVITIES = [
  "CULTURAL ACTIVITY",
  "SPORTS ACTIVITY",
  "PRACTICE TEST",
  "TG MEET",
  "ZERO PERIOD",
  "Aptitude Training",
  "Soft Skills Workshop",
];

function computeEndTime(startHHMM: string, durationMins: number): string {
  const parts = startHHMM.split(":");
  if (parts.length !== 2) return "";
  const h = Number(parts[0]);
  const m = Number(parts[1]);
  if (Number.isNaN(h) || Number.isNaN(m)) return "";
  const total = h * 60 + m + durationMins;
  if (total < 0 || total >= 24 * 60) return "";
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

export function P7ManagementModal({
  open,
  versionId,
  p7Config,
  targetBlock,
  faculty,
  rooms,
  subjects,
  subjectHoursReport,
  canEdit,
  onClose,
  onUpdated,
}: P7ManagementModalProps) {
  const dlgRef = useRef<HTMLDialogElement | null>(null);
  const titleId = useId();
  const [activeTab, setActiveTab] = useState<"REPLACE" | "TIMING">(targetBlock ? "REPLACE" : "TIMING");

  // Timing state (Centralized P7 config)
  const [mode, setMode] = useState<"30m" | "45m" | "CUSTOM">("45m");
  const [startTime, setStartTime] = useState("15:45");
  const [customDur, setCustomDur] = useState(45);
  const [autoResolve, setAutoResolve] = useState(true);
  const [timingPreview, setTimingPreview] = useState<{
    allowed: boolean;
    conflicts: string[];
    auto_rescheduled: { session_id: number; from: string; to: string }[];
  } | null>(null);

  // Replacement state (Option C)
  const [replaceKind, setReplaceKind] = useState<"ACTIVITY" | "SUBJECT">("ACTIVITY");
  const [activityTitle, setActivityTitle] = useState("CULTURAL ACTIVITY");
  const [subjectId, setSubjectId] = useState<number>(0);
  const [facultyId, setFacultyId] = useState<number | "">("");
  const [roomId, setRoomId] = useState<number | "">("");
  const [sessionType, setSessionType] = useState("THEORY");
  const [blockDurationMins, setBlockDurationMins] = useState(45);
  const [lockAfterReplace, setLockAfterReplace] = useState(false);
  const [replacePreview, setReplacePreview] = useState<{
    allowed: boolean;
    hard_conflicts: string[];
    warnings: string[];
    summary_message: string;
  } | null>(null);

  const [errorMsg, setErrorMsg] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const dlg = dlgRef.current;
    if (!dlg) return;
    if (open) {
      const m = (p7Config.mode || "45m").toUpperCase();
      setMode(m === "30M" ? "30m" : m === "45M" ? "45m" : "CUSTOM");
      setStartTime(p7Config.start_time || "15:45");
      setCustomDur(p7Config.duration_minutes || 45);
      setActiveTab(targetBlock ? "REPLACE" : "TIMING");
      setBlockDurationMins(targetBlock?.duration_minutes || p7Config.duration_minutes || 45);
      setActivityTitle(targetBlock?.title || "CULTURAL ACTIVITY");
      setSubjectId(targetBlock?.subject_id || subjects[0]?.id || 0);
      setFacultyId(targetBlock?.faculty_id || "");
      setRoomId(targetBlock?.room_id || "");
      setReplaceKind(targetBlock?.subject_id ? "SUBJECT" : "ACTIVITY");
      setTimingPreview(null);
      setReplacePreview(null);
      setErrorMsg("");
      if (!dlg.open) dlg.showModal();
    } else if (dlg.open) {
      dlg.close();
    }
  }, [open, p7Config, targetBlock, subjects]);

  useEffect(() => {
    const dlg = dlgRef.current;
    if (!dlg || "closedBy" in HTMLDialogElement.prototype) return;
    let pressedOutside = false;
    const isOut = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    const down = (e: PointerEvent) => {
      pressedOutside = isOut(e);
    };
    const up = (e: PointerEvent) => {
      if (pressedOutside && isOut(e)) onClose();
      pressedOutside = false;
    };
    dlg.addEventListener("pointerdown", down);
    dlg.addEventListener("pointerup", up);
    return () => {
      dlg.removeEventListener("pointerdown", down);
      dlg.removeEventListener("pointerup", up);
    };
  }, [onClose]);

  const effectiveDuration = mode === "30m" ? 30 : mode === "45m" ? 45 : customDur;
  const computedEnd = computeEndTime(startTime, effectiveDuration);
  const blockLocked = Boolean(p7Config.entire_p7_locked || targetBlock?.is_locked);

  const divSubjectsReport = useMemo(() => {
    if (!targetBlock) return [];
    return subjectHoursReport.filter((r) => r.division_name === targetBlock.division_name);
  }, [subjectHoursReport, targetBlock]);

  const handleToggleEntireP7 = async () => {
    setBusy(true);
    setErrorMsg("");
    try {
      await apiFetch("/settings/p7/lock-slot", {
        method: "POST",
        body: JSON.stringify({
          locked: !p7Config.entire_p7_locked,
          version_id: versionId,
          sync_sessions: true,
        }),
      });
      await onUpdated(
        undefined,
        p7Config.entire_p7_locked ? "Unlocked Entire P7 Period (individual locks retained)." : "Locked Entire P7 Period (timing & all P7 allocations frozen).",
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to toggle Entire P7 Lock");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleIndividualBlockLock = async () => {
    if (!versionId || !targetBlock) return;
    setBusy(true);
    setErrorMsg("");
    try {
      const nextLocked = !targetBlock.individual_locked;
      const res = await apiFetch<{ projection: VersionProjection }>(`/timetable/versions/${versionId}/p7/lock-block`, {
        method: "POST",
        body: JSON.stringify({
          division_id: targetBlock.division_id,
          day_of_week: targetBlock.day_of_week,
          locked: nextLocked,
        }),
      });
      await onUpdated(
        res.projection,
        `${nextLocked ? "Locked" : "Unlocked"} ${targetBlock.division_name} ${targetBlock.day_name} P7 block.`,
      );
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to update P7 block lock");
    } finally {
      setBusy(false);
    }
  };

  const handleTimingAction = async (dryRun: boolean) => {
    setBusy(true);
    setErrorMsg("");
    try {
      const res = await apiFetch<{
        allowed: boolean;
        conflicts: string[];
        auto_rescheduled: { session_id: number; from: string; to: string }[];
      }>("/settings/p7/config", {
        method: "POST",
        body: JSON.stringify({
          mode,
          start_time: startTime,
          duration_minutes: effectiveDuration,
          end_time: computedEnd || null,
          auto_resolve_unlocked: autoResolve,
          version_id: versionId,
          dry_run: dryRun,
        }),
      });
      setTimingPreview(res);
      if (!dryRun && res.allowed) {
        await onUpdated(undefined, `Updated P7 period to ${effectiveDuration}m (${startTime}–${computedEnd}).`);
        onClose();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to update P7 configuration");
    } finally {
      setBusy(false);
    }
  };

  const handleReplaceAction = async (dryRun: boolean) => {
    if (!versionId || !targetBlock) return;
    setBusy(true);
    setErrorMsg("");
    try {
      const res = await apiFetch<{
        allowed: boolean;
        hard_conflicts: string[];
        warnings: string[];
        summary_message: string;
        projection?: VersionProjection;
      }>(`/timetable/versions/${versionId}/p7/replace`, {
        method: "POST",
        body: JSON.stringify({
          division_id: targetBlock.division_id,
          day_of_week: targetBlock.day_of_week,
          replacement_kind: replaceKind,
          subject_id: replaceKind === "SUBJECT" ? subjectId || null : null,
          activity_title: replaceKind === "ACTIVITY" ? activityTitle : null,
          faculty_id: facultyId === "" ? null : Number(facultyId),
          room_id: roomId === "" ? null : Number(roomId),
          session_type: replaceKind === "SUBJECT" ? sessionType : "TRAINING",
          duration_minutes: blockDurationMins,
          lock_after_replace: lockAfterReplace,
          dry_run: dryRun,
        }),
      });
      setReplacePreview(res);
      if (!dryRun && res.allowed) {
        await onUpdated(
          res.projection,
          `Updated ${targetBlock.division_name} ${targetBlock.day_name} P7 block (${blockDurationMins}m).`,
        );
        onClose();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "P7 block replacement failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <dialog
      ref={dlgRef}
      aria-labelledby={titleId}
      onClose={onClose}
      className="m-auto w-full max-w-2xl rounded-2xl border border-slate-200 bg-white p-0 shadow-2xl backdrop:bg-slate-900/50"
    >
      <div className="flex flex-col">
        <div className="flex items-start justify-between border-b border-slate-200 bg-[#1E3A5F] px-5 py-4 text-white rounded-t-2xl">
          <div>
            <h2 id={titleId} className="text-base font-bold flex items-center gap-2">
              <Clock className="h-4 w-4 text-amber-300" />
              {targetBlock
                ? `P7 Management — ${targetBlock.division_name} · ${targetBlock.day_name}`
                : "Centralized P7 Duration & Lock Controls"}
            </h2>
            <p className="mt-0.5 text-xs text-slate-200">
              Current Config: {p7Config.mode} ({p7Config.time_range_12h || `${p7Config.start_time}–${p7Config.end_time}`}, {p7Config.duration_minutes}m)
              {p7Config.entire_p7_locked ? " · ENTIRE P7 LOCKED" : ""}
            </p>
          </div>
          <button
            type="button"
            aria-label="Close P7 panel"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-200 hover:bg-white/10 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Option A & Option B Top Lock Ribbon */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-5 py-3 text-xs">
          <button
            type="button"
            disabled={!canEdit || busy}
            onClick={handleToggleEntireP7}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 font-semibold transition ${
              p7Config.entire_p7_locked
                ? "border-amber-400 bg-amber-100 text-amber-950 hover:bg-amber-200"
                : "border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
            }`}
          >
            {p7Config.entire_p7_locked ? <Lock className="h-3.5 w-3.5" /> : <Unlock className="h-3.5 w-3.5" />}
            Option A: {p7Config.entire_p7_locked ? "Unlock Entire P7 Period" : "Lock Entire P7 Period"}
          </button>

          {targetBlock && versionId && (
            <button
              type="button"
              disabled={!canEdit || busy || p7Config.entire_p7_locked}
              onClick={handleToggleIndividualBlockLock}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 font-semibold transition disabled:opacity-45 ${
                targetBlock.individual_locked
                  ? "border-amber-400 bg-amber-100 text-amber-950 hover:bg-amber-200"
                  : "border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
              }`}
            >
              {targetBlock.individual_locked ? <Lock className="h-3.5 w-3.5" /> : <Unlock className="h-3.5 w-3.5" />}
              Option B: {targetBlock.individual_locked ? "Unlock This P7 Block" : "Lock This P7 Block Only"}
            </button>
          )}
        </div>

        {targetBlock && (
          <div className="flex gap-1 border-b border-slate-200 px-5 pt-2.5 text-xs">
            <button
              type="button"
              onClick={() => setActiveTab("REPLACE")}
              className={`rounded-t-lg px-3.5 py-2 font-semibold ${
                activeTab === "REPLACE"
                  ? "border-b-2 border-[#1E3A5F] bg-white text-[#1E3A5F]"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Option C: Replace / Edit This P7 Block
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("TIMING")}
              className={`rounded-t-lg px-3.5 py-2 font-semibold ${
                activeTab === "TIMING"
                  ? "border-b-2 border-[#1E3A5F] bg-white text-[#1E3A5F]"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Global P7 Duration &amp; Start Timing
            </button>
          </div>
        )}

        <div className="max-h-[70vh] overflow-y-auto p-5 space-y-4 text-xs">
          {errorMsg && (
            <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2.5 text-rose-900">
              <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5 text-rose-700" />
              <span>{errorMsg}</span>
            </div>
          )}

          {/* TAB 1: OPTION C BLOCK REPLACEMENT */}
          {activeTab === "REPLACE" && targetBlock && (
            <div className="space-y-4">
              {blockLocked && (
                <div className="flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 font-medium text-amber-950">
                  <Lock className="h-4 w-4 shrink-0" />
                  <span>This P7 block is protected by {p7Config.entire_p7_locked ? "Entire P7 Lock (Option A)" : "Individual P7 Block Lock (Option B)"}. Unlock it above before replacing.</span>
                </div>
              )}

              <div className="flex gap-2">
                {(["ACTIVITY", "SUBJECT"] as const).map((k) => (
                  <button
                    key={k}
                    type="button"
                    disabled={blockLocked}
                    onClick={() => {
                      setReplaceKind(k);
                      setReplacePreview(null);
                    }}
                    className={`rounded-lg px-3 py-1.5 font-semibold border transition ${
                      replaceKind === k
                        ? "border-[#1E3A5F] bg-[#1E3A5F] text-white"
                        : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                    }`}
                  >
                    {k === "ACTIVITY" ? "Institutional / Custom Activity" : "Subject / Academic Allocation"}
                  </button>
                ))}
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                {replaceKind === "ACTIVITY" ? (
                  <div className="sm:col-span-2 space-y-2">
                    <label htmlFor="p7-act-title" className="block font-semibold text-slate-700">
                      Activity Title / Label
                    </label>
                    <input
                      id="p7-act-title"
                      type="text"
                      disabled={blockLocked}
                      value={activityTitle}
                      onChange={(e) => setActivityTitle(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2"
                    />
                    <div className="flex flex-wrap gap-1.5">
                      {PRESET_ACTIVITIES.map((preset) => (
                        <button
                          key={preset}
                          type="button"
                          disabled={blockLocked}
                          onClick={() => setActivityTitle(preset)}
                          className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
                        >
                          {preset}
                        </button>
                      ))}
                    </div>
                  </div>
                ) : (
                  <>
                    <div>
                      <label htmlFor="p7-subj-sel" className="block font-semibold text-slate-700">Subject</label>
                      <select
                        id="p7-subj-sel"
                        disabled={blockLocked}
                        value={subjectId}
                        onChange={(e) => setSubjectId(Number(e.target.value))}
                        className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2"
                      >
                        {subjects.filter((s) => !s.is_archived).map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.short_name} — {s.name} ({s.year_level})
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label htmlFor="p7-sess-type" className="block font-semibold text-slate-700">Session Type</label>
                      <select
                        id="p7-sess-type"
                        disabled={blockLocked}
                        value={sessionType}
                        onChange={(e) => setSessionType(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2"
                      >
                        <option value="THEORY">THEORY (Lecture)</option>
                        <option value="TUTORIAL">TUTORIAL</option>
                        <option value="TRAINING">TRAINING</option>
                        <option value="PRACTICAL">PRACTICAL</option>
                      </select>
                    </div>
                  </>
                )}

                <div>
                  <label htmlFor="p7-fac-sel" className="block font-semibold text-slate-700">Assigned Faculty (Optional)</label>
                  <select
                    id="p7-fac-sel"
                    disabled={blockLocked}
                    value={facultyId}
                    onChange={(e) => setFacultyId(e.target.value === "" ? "" : Number(e.target.value))}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2"
                  >
                    <option value="">NONE (No specific faculty required)</option>
                    {faculty.map((f) => (
                      <option key={f.id} value={f.id}>
                        {f.code} — {f.full_name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label htmlFor="p7-room-sel" className="block font-semibold text-slate-700">Room / Lab (Optional)</label>
                  <select
                    id="p7-room-sel"
                    disabled={blockLocked}
                    value={roomId}
                    onChange={(e) => setRoomId(e.target.value === "" ? "" : Number(e.target.value))}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2"
                  >
                    <option value="">Home Classroom ({targetBlock.division_name})</option>
                    {rooms.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.code} ({r.room_type})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label htmlFor="p7-blk-dur" className="block font-semibold text-slate-700">
                    Block Duration (max {p7Config.duration_minutes}m)
                  </label>
                  <input
                    id="p7-blk-dur"
                    type="number"
                    min={10}
                    max={p7Config.duration_minutes}
                    disabled={blockLocked}
                    value={blockDurationMins}
                    onChange={(e) => setBlockDurationMins(Number(e.target.value))}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2"
                  />
                </div>

                <label className="flex items-center gap-2 self-end pb-2 font-medium text-slate-700">
                  <input
                    type="checkbox"
                    disabled={blockLocked}
                    checked={lockAfterReplace}
                    onChange={(e) => setLockAfterReplace(e.target.checked)}
                    className="h-4 w-4 rounded"
                  />
                  Lock this individual P7 block after replacing
                </label>
              </div>

              {divSubjectsReport.length > 0 && replaceKind === "SUBJECT" && (
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-[11px] text-slate-700">
                  <span className="font-bold">Academic Hours Reference ({targetBlock.division_name}):</span>{" "}
                  {divSubjectsReport.slice(0, 6).map((r) => `${r.subject_code}: ${r.scheduled_hours}/${r.approved_load_hours}h`).join(" · ")}
                </div>
              )}

              {replacePreview && (
                <div
                  className={`rounded-lg border p-3 ${
                    replacePreview.allowed
                      ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                      : "border-rose-200 bg-rose-50 text-rose-900"
                  }`}
                >
                  <div className="font-bold flex items-center gap-1.5">
                    {replacePreview.allowed ? <CheckCircle2 className="h-4 w-4" /> : <AlertTriangle className="h-4 w-4" />}
                    <span>{replacePreview.summary_message || (replacePreview.allowed ? "Valid P7 placement (Zero Hard Clashes)" : "Conflict Detected")}</span>
                  </div>
                  {replacePreview.warnings?.map((w, i) => (
                    <div key={i} className="mt-1 text-[11px] text-amber-800">{w}</div>
                  ))}
                  {replacePreview.hard_conflicts?.map((hc, i) => (
                    <div key={i} className="mt-1 text-[11px] text-rose-800">{hc}</div>
                  ))}
                </div>
              )}

              <div className="flex justify-end gap-2 border-t border-slate-100 pt-3">
                <button
                  type="button"
                  disabled={busy || blockLocked || !canEdit}
                  onClick={() => handleReplaceAction(true)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-45"
                >
                  Validate Constraints
                </button>
                <button
                  type="button"
                  disabled={busy || blockLocked || !canEdit}
                  onClick={() => handleReplaceAction(false)}
                  className="rounded-lg bg-[#1E3A5F] px-4 py-1.5 font-semibold text-white hover:bg-[#152943] disabled:opacity-45"
                >
                  {busy ? "Saving..." : "Apply P7 Replacement"}
                </button>
              </div>
            </div>
          )}

          {/* TAB 2: GLOBAL FLEXIBLE P7 TIMING */}
          {activeTab === "TIMING" && (
            <div className="space-y-4">
              {p7Config.entire_p7_locked && (
                <div className="flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 font-medium text-amber-950">
                  <Lock className="h-4 w-4 shrink-0" />
                  <span>Entire P7 is LOCKED. Unlock Option A above to edit global P7 timing or duration.</span>
                </div>
              )}

              <div className="space-y-2">
                <div className="font-semibold text-slate-700">Duration Preset</div>
                <div className="flex flex-wrap gap-2">
                  {(["30m", "45m", "CUSTOM"] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      disabled={p7Config.entire_p7_locked}
                      onClick={() => {
                        setMode(m);
                        if (m === "30m") setCustomDur(30);
                        if (m === "45m") setCustomDur(45);
                        setTimingPreview(null);
                      }}
                      className={`rounded-lg border px-4 py-2 font-semibold transition ${
                        mode === m
                          ? "border-[#1E3A5F] bg-[#1E3A5F] text-white"
                          : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      {m === "30m" ? "30 min" : m === "45m" ? "45 min (Standard)" : "Custom Duration"}
                    </button>
                  ))}
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <div>
                  <label htmlFor="p7-start-time" className="block font-semibold text-slate-700">Start Time (24h HH:MM)</label>
                  <input
                    id="p7-start-time"
                    type="time"
                    disabled={p7Config.entire_p7_locked}
                    value={startTime}
                    onChange={(e) => {
                      setStartTime(e.target.value);
                      setTimingPreview(null);
                    }}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2"
                  />
                </div>
                <div>
                  <label htmlFor="p7-dur-mins" className="block font-semibold text-slate-700">Duration (minutes)</label>
                  <input
                    id="p7-dur-mins"
                    type="number"
                    min={10}
                    max={120}
                    disabled={p7Config.entire_p7_locked || mode !== "CUSTOM"}
                    value={effectiveDuration}
                    onChange={(e) => {
                      setCustomDur(Number(e.target.value));
                      setTimingPreview(null);
                    }}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2 disabled:bg-slate-100"
                  />
                </div>
                <div>
                  <div className="font-semibold text-slate-700">Auto-Calculated End Time</div>
                  <div className="mt-1 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-mono font-bold text-[#1E3A5F]">
                    {computedEnd || "Invalid"}
                  </div>
                </div>
              </div>

              <label className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-medium text-slate-700">
                <input
                  type="checkbox"
                  disabled={p7Config.entire_p7_locked}
                  checked={autoResolve}
                  onChange={(e) => setAutoResolve(e.target.checked)}
                  className="h-4 w-4 rounded"
                />
                Automatically reschedule unlocked conflicting P6 sessions if start time moves earlier than P6 end
              </label>

              {timingPreview && (
                <div
                  className={`rounded-lg border p-3 ${
                    timingPreview.allowed ? "border-emerald-200 bg-emerald-50 text-emerald-900" : "border-rose-200 bg-rose-50 text-rose-900"
                  }`}
                >
                  <div className="font-bold">
                    {timingPreview.allowed
                      ? `Timing valid (${effectiveDuration}m · ${startTime}–${computedEnd})`
                      : "Overlap / Lock Conflict Detected"}
                  </div>
                  {timingPreview.conflicts.map((c, i) => (
                    <div key={i} className="mt-1 text-[11px]">{c}</div>
                  ))}
                  {timingPreview.auto_rescheduled.length > 0 && (
                    <div className="mt-1 text-[11px] font-mono">
                      Auto-rescheduled unlocked P6 slots: {timingPreview.auto_rescheduled.length}
                    </div>
                  )}
                </div>
              )}

              <div className="flex justify-end gap-2 border-t border-slate-100 pt-3">
                <button
                  type="button"
                  disabled={busy || p7Config.entire_p7_locked || !canEdit}
                  onClick={() => handleTimingAction(true)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-45"
                >
                  <RefreshCw className="h-3.5 w-3.5" /> Preview Overlaps
                </button>
                <button
                  type="button"
                  disabled={busy || p7Config.entire_p7_locked || !canEdit}
                  onClick={() => handleTimingAction(false)}
                  className="rounded-lg bg-[#1E3A5F] px-4 py-1.5 font-semibold text-white hover:bg-[#152943] disabled:opacity-45"
                >
                  {busy ? "Updating..." : "Apply Centralized P7 Timing"}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </dialog>
  );
}
