"use client";

import { useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Link2, Lock, Scissors, ShieldAlert, Unlock } from "lucide-react";
import { apiFetch } from "@/lib/api";
import {
  FacultyInfo,
  MoveValidationResult,
  RoomAvailabilityItem,
  RoomAvailabilityResponse,
  RoomInfo,
  ScheduledSessionItem,
  VersionProjection,
} from "@/types/timetable";

interface SessionModalProps {
  versionId: number | null;
  session: ScheduledSessionItem | null;
  rooms: RoomInfo[];
  faculty: FacultyInfo[];
  days: string[];
  allSessions?: ScheduledSessionItem[];
  onClose: () => void;
  onProjectionUpdated: (projection: VersionProjection, message: string) => void;
  onDelete: (sessionId: number) => Promise<void>;
  onAutoResolveConflict?: (session: ScheduledSessionItem) => Promise<void>;
}

type ModalMode = "EDIT" | "SPLIT" | "MERGE";

export function SessionModal({
  versionId,
  session,
  rooms,
  faculty,
  days,
  allSessions = [],
  onClose,
  onProjectionUpdated,
  onDelete,
  onAutoResolveConflict,
}: SessionModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const [mode, setMode] = useState<ModalMode>("EDIT");
  const [dayOfWeek, setDayOfWeek] = useState(0);
  const [startPeriod, setStartPeriod] = useState(1);
  const [roomId, setRoomId] = useState(0);
  const [facultyValue, setFacultyValue] = useState<string>("NONE");
  const [coordinated, setCoordinated] = useState(true);
  const [allowCascade, setAllowCascade] = useState(true);

  // Split 1+1 fields
  const [part1Day, setPart1Day] = useState(0);
  const [part1Period, setPart1Period] = useState(2);
  const [part2Day, setPart2Day] = useState(0);
  const [part2Period, setPart2Period] = useState(3);
  const [part1RoomId, setPart1RoomId] = useState(0);
  const [part2RoomId, setPart2RoomId] = useState(0);

  // Merge fields
  const [mergeDay, setMergeDay] = useState(0);
  const [mergeStartPeriod, setMergeStartPeriod] = useState(3);

  const [previewResult, setPreviewResult] = useState<MoveValidationResult | null>(null);
  const [slotRoomAvailability, setSlotRoomAvailability] = useState<RoomAvailabilityItem[] | null>(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (session) {
      setMode("EDIT");
      setDayOfWeek(session.day_of_week);
      setStartPeriod(session.start_period);
      setRoomId(session.room_id);
      setFacultyValue(session.faculty_id ? String(session.faculty_id) : "NONE");
      setCoordinated(session.session_type === "PRACTICAL");
      setPart1Day(session.day_of_week);
      setPart1Period(session.start_period === 1 ? 2 : session.start_period);
      setPart2Day(session.day_of_week);
      setPart2Period(session.start_period === 1 ? 3 : Math.min(6, session.start_period + 1));
      setPart1RoomId(session.room_id);
      setPart2RoomId(session.room_id);
      setMergeDay(session.day_of_week);
      setMergeStartPeriod(session.start_period <= 2 ? 1 : session.start_period <= 4 ? 3 : 5);
      setPreviewResult(null);
      setErrorMsg("");
      if (!dlg.open) dlg.showModal();
    } else if (dlg.open) {
      dlg.close();
    }
  }, [session]);

  // Fallback light-dismiss for browsers without native closedby support
  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg || "closedBy" in HTMLDialogElement.prototype) return;
    let pressedOutside = false;
    const isOutside = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    const onDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e)) onClose();
    };
    dlg.addEventListener("pointerdown", onDown);
    dlg.addEventListener("pointerup", onUp);
    return () => {
      dlg.removeEventListener("pointerdown", onDown);
      dlg.removeEventListener("pointerup", onUp);
    };
  }, [onClose]);

  useEffect(() => {
    if (!session || !versionId) {
      setSlotRoomAvailability(null);
      return;
    }
    let cancelled = false;
    apiFetch<RoomAvailabilityResponse>(
      `/timetable/versions/${versionId}/room-availability?day_of_week=${dayOfWeek}&period_no=${startPeriod}&duration_periods=${session.duration_periods}&exclude_session_id=${session.id}`,
    )
      .then((res) => {
        if (!cancelled) setSlotRoomAvailability(res.rooms);
      })
      .catch(() => {
        if (!cancelled) setSlotRoomAvailability(null);
      });
    return () => {
      cancelled = true;
    };
  }, [versionId, session, dayOfWeek, startPeriod]);

  const effectiveRoomAvailability: RoomAvailabilityItem[] = (() => {
    if (!session) return [];
    if (slotRoomAvailability && slotRoomAvailability.length > 0) return slotRoomAvailability;
    const targetPeriods = Array.from({ length: Math.max(1, session.duration_periods) }, (_, idx) => startPeriod + idx);
    return rooms.map((r) => {
      const clashes = allSessions.filter(
        (s) =>
          s.id !== session.id &&
          s.room_id === r.id &&
          s.day_of_week === dayOfWeek &&
          !(s.subject_id === null && s.faculty_id === null && s.session_type === "ACTIVITY") &&
          Array.from({ length: Math.max(1, s.duration_periods) }, (_, off) => s.start_period + off).some((p) =>
            targetPeriods.includes(p),
          ),
      );
      return {
        room_id: r.id,
        room_code: r.code,
        room_name: r.name,
        room_type: r.room_type,
        capacity: r.capacity,
        home_division_name: r.home_division_name || "",
        available: clashes.length === 0 && r.active !== false,
        status: clashes.length > 0 ? "OCCUPIED" : r.active === false ? "RESTRICTED" : "FREE",
        is_locked: clashes.some((c) => c.is_locked),
        existing_allocations: clashes.map((c) => ({
          session_id: c.id,
          division_name: c.division_name,
          subject_name: c.subject_name,
          subject_short_name: c.subject_short_name,
          faculty_code: c.display_faculty_code,
          faculty_name: c.display_faculty_code,
          session_type: c.session_type,
          practical_group_name: c.practical_group_name || "",
          is_locked: c.is_locked,
        })),
      };
    });
  })();

  const availByRoomId = new Map(effectiveRoomAvailability.map((a) => [a.room_id, a]));
  const primaryRooms = session
    ? rooms.filter((r) => (session.session_type === "PRACTICAL" ? r.room_type === "LAB" : r.room_type === "CLASSROOM"))
    : rooms;
  const fallbackRooms = session ? rooms.filter((r) => !primaryRooms.some((pr) => pr.id === r.id)) : [];

  const eligiblePeriods =
    session?.duration_periods === 2
      ? [1, 3, 5]
      : session?.start_period === 7
        ? [1, 2, 3, 4, 5, 6, 7]
        : [1, 2, 3, 4, 5, 6];
  const canSplit = Boolean(session && session.session_type === "PRACTICAL" && session.duration_periods === 2 && !session.split_group_id);
  const canMerge = Boolean(session && session.split_group_id);

  const handleToggleLockImmediate = async () => {
    if (!session || !versionId) return;
    setBusy(true);
    setErrorMsg("");
    try {
      const res = await apiFetch<{ updated_ids: number[]; locked: boolean; projection: VersionProjection }>(
        `/timetable/versions/${versionId}/lock`,
        {
          method: "POST",
          body: JSON.stringify({
            session_ids: [session.id],
            locked: !session.is_locked,
            include_coordinated: coordinated,
          }),
        },
      );
      onProjectionUpdated(
        res.projection,
        `${res.locked ? "Locked" : "Unlocked"} ${res.updated_ids.length} session block(s).`,
      );
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to toggle lock");
    } finally {
      setBusy(false);
    }
  };

  const handleDryRunEdit = async () => {
    if (!session || !versionId) return;
    setBusy(true);
    setErrorMsg("");
    try {
      const origFacVal = session.faculty_id ? String(session.faculty_id) : "NONE";
      const facChanged = facultyValue !== origFacVal;
      const facPayload = facChanged
        ? facultyValue === "NONE"
          ? { faculty_id: null, display_faculty_code: "NONE" }
          : { faculty_id: Number(facultyValue) }
        : {};
      const roomPayload = roomId !== session.room_id ? { room_id: roomId } : {};

      const res = await apiFetch<{ validation: MoveValidationResult }>(
        `/timetable/versions/${versionId}/move`,
        {
          method: "POST",
          body: JSON.stringify({
            session_id: session.id,
            day_of_week: dayOfWeek,
            start_period: startPeriod,
            ...roomPayload,
            ...facPayload,
            move_coordinated: coordinated,
            allow_cascade: allowCascade,
            dry_run: true,
          }),
        },
      );
      setPreviewResult(res.validation);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Preview validation failed");
    } finally {
      setBusy(false);
    }
  };

  const handleApplyEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!session || !versionId) return;
    setBusy(true);
    setErrorMsg("");
    try {
      const origFacVal = session.faculty_id ? String(session.faculty_id) : "NONE";
      const facChanged = facultyValue !== origFacVal;
      const facPayload = facChanged
        ? facultyValue === "NONE"
          ? { faculty_id: null, display_faculty_code: "NONE" }
          : { faculty_id: Number(facultyValue) }
        : {};
      const roomPayload = roomId !== session.room_id ? { room_id: roomId } : {};

      const res = await apiFetch<{ validation: MoveValidationResult; coordinated_count: number; projection: VersionProjection }>(
        `/timetable/versions/${versionId}/move`,
        {
          method: "POST",
          body: JSON.stringify({
            session_id: session.id,
            day_of_week: dayOfWeek,
            start_period: startPeriod,
            ...roomPayload,
            ...facPayload,
            move_coordinated: coordinated,
            allow_cascade: allowCascade,
            dry_run: false,
          }),
        },
      );
      onProjectionUpdated(
        res.projection,
        `Updated ${res.coordinated_count} block(s) across Master, Division, Faculty, and Lab views.`,
      );
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to update session");
    } finally {
      setBusy(false);
    }
  };

  const handleSplitSubmit = async (dryRun: boolean) => {
    if (!session || !versionId) return;
    setBusy(true);
    setErrorMsg("");
    try {
      const res = await apiFetch<{ validation: MoveValidationResult; split_count: number; projection?: VersionProjection }>(
        `/timetable/versions/${versionId}/split-practical`,
        {
          method: "POST",
          body: JSON.stringify({
            session_id: session.id,
            part1_day: part1Day,
            part1_period: part1Period,
            part2_day: part2Day,
            part2_period: part2Period,
            part1_room_id: coordinated && part1RoomId === session.room_id ? undefined : part1RoomId,
            part2_room_id: coordinated && part2RoomId === session.room_id ? undefined : part2RoomId,
            split_coordinated: coordinated,
            dry_run: dryRun,
          }),
        },
      );
      if (dryRun) {
        setPreviewResult(res.validation);
      } else if (res.projection) {
        onProjectionUpdated(
          res.projection,
          `Split 2h practical into linked 1+1 segments (${res.split_count} block(s) updated, zero extra hours).`,
        );
        onClose();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Split validation failed");
    } finally {
      setBusy(false);
    }
  };

  const handleMergeSubmit = async (dryRun: boolean) => {
    if (!session || !versionId || !session.split_group_id) return;
    setBusy(true);
    setErrorMsg("");
    try {
      const res = await apiFetch<{ validation: MoveValidationResult; projection?: VersionProjection }>(
        `/timetable/versions/${versionId}/merge-practical`,
        {
          method: "POST",
          body: JSON.stringify({
            split_group_id: session.split_group_id,
            target_day: mergeDay,
            target_start_period: mergeStartPeriod,
            merge_coordinated: coordinated,
            dry_run: dryRun,
          }),
        },
      );
      if (dryRun) {
        setPreviewResult(res.validation);
      } else if (res.projection) {
        onProjectionUpdated(res.projection, "Merged 1+1 practical parts back into continuous 2h lab block.");
        onClose();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Merge validation failed");
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async () => {
    if (!session) return;
    setBusy(true);
    setErrorMsg("");
    try {
      await onDelete(session.id);
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to delete session");
    } finally {
      setBusy(false);
    }
  };

  return (
    <dialog
      ref={dialogRef}
      {...({ closedby: "any" } as any)}
      aria-labelledby="session-dialog-title"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      className="m-auto mr-0 ml-auto h-full max-h-screen w-full max-w-xl rounded-l-2xl border-l border-slate-200 bg-white p-0 text-slate-900 shadow-2xl"
    >
      {session && (
        <div className="flex h-full flex-col overflow-y-auto p-6">
          {/* Header */}
          <div className="flex items-start justify-between border-b border-slate-100 pb-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <span
                  className="h-3 w-3 rounded-full"
                  style={{ backgroundColor: session.faculty_color_hex || "#1E3A5F" }}
                />
                <h1 id="session-dialog-title" className="text-lg font-bold text-[#1E3A5F]">
                  Block Inspector &amp; Editor
                </h1>
                {session.is_locked && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-900">
                    <Lock className="h-3 w-3" /> LOCKED
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-600">
                <strong>{session.division_name}</strong>
                {session.practical_group_name ? ` (${session.practical_group_name})` : ""} — {session.subject_name} ·{" "}
                <span className="font-mono font-semibold">{session.display_faculty_code}</span> · {session.duration_periods}h
              </p>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-100"
            >
              Close
            </button>
          </div>

          {/* Lock Protection Banner */}
          <div className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs">
            <div className="flex items-center gap-2">
              {session.is_locked ? (
                <>
                  <Lock className="h-4 w-4 text-amber-700 shrink-0" />
                  <span className="text-amber-900 font-medium">
                    Locked against drag, edit, substitution &amp; regeneration.
                  </span>
                </>
              ) : (
                <>
                  <Unlock className="h-4 w-4 text-slate-500 shrink-0" />
                  <span className="text-slate-600">Block is unlocked and can be moved or split.</span>
                </>
              )}
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={handleToggleLockImmediate}
              className={`rounded-lg px-3 py-1.5 font-semibold shrink-0 ${
                session.is_locked
                  ? "bg-amber-600 text-white hover:bg-amber-700"
                  : "border border-slate-300 bg-white text-slate-800 hover:bg-slate-100"
              }`}
            >
              {session.is_locked ? "Unlock Block" : "Lock Block"}
            </button>
          </div>

          {/* Action Mode Switcher (Edit / Split 1+1 / Merge 2h) */}
          {(canSplit || canMerge) && (
            <div className="mt-4 flex flex-wrap gap-2 border-b border-slate-100 pb-3 text-xs">
              <button
                type="button"
                onClick={() => {
                  setMode("EDIT");
                  setPreviewResult(null);
                  setErrorMsg("");
                }}
                className={`rounded-lg px-3 py-1.5 font-semibold ${
                  mode === "EDIT" ? "bg-[#1E3A5F] text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                Move / Edit Slot
              </button>
              {canSplit && (
                <button
                  type="button"
                  onClick={() => {
                    setMode("SPLIT");
                    setPreviewResult(null);
                    setErrorMsg("");
                  }}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold ${
                    mode === "SPLIT" ? "bg-teal-700 text-white" : "bg-teal-50 text-teal-800 hover:bg-teal-100"
                  }`}
                >
                  <Scissors className="h-3.5 w-3.5" /> Split Practical 1+1
                </button>
              )}
              {canMerge && (
                <button
                  type="button"
                  onClick={() => {
                    setMode("MERGE");
                    setPreviewResult(null);
                    setErrorMsg("");
                  }}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold ${
                    mode === "MERGE" ? "bg-indigo-700 text-white" : "bg-indigo-50 text-indigo-800 hover:bg-indigo-100"
                  }`}
                >
                  <Link2 className="h-3.5 w-3.5" /> Merge Back into 2h
                </button>
              )}
            </div>
          )}

          {session.session_type === "PRACTICAL" && (
            <label className="mt-3 flex items-center gap-2 rounded-lg border border-indigo-200 bg-indigo-50/60 px-3 py-2 text-xs text-indigo-950">
              <input
                type="checkbox"
                checked={coordinated}
                onChange={(e) => setCoordinated(e.target.checked)}
                className="h-4 w-4 rounded border-indigo-300 text-indigo-700"
              />
              <span>
                <strong>Coordinated Practical Mode:</strong> Keep parallel batches (e.g. Batch 1/2/3) synchronized together while preserving each batch&apos;s distinct lab room.
              </span>
            </label>
          )}

          {errorMsg && (
            <div className="mt-3 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs font-medium text-rose-800">
              <div className="flex items-center gap-1.5 font-bold">
                <ShieldAlert className="h-4 w-4" /> Validation Rejected / Error
              </div>
              <p className="mt-1">{errorMsg}</p>
            </div>
          )}

          {previewResult && (
            <div
              className={`mt-3 rounded-lg border p-3 text-xs ${
                previewResult.status === "RED"
                  ? "border-rose-200 bg-rose-50 text-rose-900"
                  : previewResult.status === "YELLOW"
                    ? "border-amber-200 bg-amber-50 text-amber-900"
                    : "border-emerald-200 bg-emerald-50 text-emerald-900"
              }`}
            >
              <div className="flex items-center gap-1.5 font-bold">
                {previewResult.status === "GREEN" ? (
                  <CheckCircle2 className="h-4 w-4 text-emerald-700" />
                ) : (
                  <AlertTriangle className="h-4 w-4" />
                )}
                <span>Live Validation Preview: {previewResult.status} — {previewResult.summary_message}</span>
              </div>
              {previewResult.resolved_conflicts && previewResult.resolved_conflicts.length > 0 && (
                <div className="mt-1 space-y-0.5 text-[11px] text-emerald-800">
                  {previewResult.resolved_conflicts.map((rc, i) => (
                    <div key={`rc-${i}`}>
                      <strong>[RESOLVED] {rc.title}:</strong> {rc.explanation}
                    </div>
                  ))}
                </div>
              )}
              {(previewResult.newly_introduced_conflicts?.length ? previewResult.newly_introduced_conflicts : previewResult.hard_errors).map((he, i) => (
                <div key={`he-${i}`} className="mt-1 text-[11px] text-rose-900">
                  <strong>[NEW CONFLICT] {he.title}:</strong> {he.explanation}
                </div>
              ))}
              {previewResult.pre_existing_conflicts && previewResult.pre_existing_conflicts.length > 0 && (
                <div className="mt-1.5 rounded border border-amber-200 bg-amber-50/80 p-1.5 text-[11px] text-amber-900">
                  {previewResult.pre_existing_conflicts.map((pe, i) => (
                    <div key={`pe-${i}`}>
                      <strong>[PRE-EXISTING] {pe.title}:</strong> {pe.explanation}
                    </div>
                  ))}
                </div>
              )}
              {previewResult.warnings.map((w, i) => (
                <div key={i} className="mt-1 text-[11px]">
                  <strong>[WARN] {w.title}:</strong> {w.explanation}
                </div>
              ))}
              {previewResult.category === "CASCADE_REQUIRED" && previewResult.cascade_diff && previewResult.cascade_diff.length > 0 && (
                <div className="mt-2 rounded border border-indigo-200 bg-white p-2 text-[11px] text-slate-800 space-y-1">
                  <div className="font-bold text-indigo-800">
                    Cascading Adjustments ({previewResult.cascade_moved_count} blocks):
                  </div>
                  {previewResult.cascade_diff.map((d, idx) => (
                    <div key={idx} className="font-mono">
                      • {d.division_name} {d.practical_group_name || ""} {d.subject_name}: {d.from_slot} → <strong>{d.to_slot}</strong>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* MODE: EDIT */}
          {mode === "EDIT" && (
            <form onSubmit={handleApplyEdit} className="mt-4 flex flex-1 flex-col justify-between space-y-4">
              <div className="grid grid-cols-2 gap-3 text-xs">
                <label className="block">
                  <span className="font-semibold text-slate-700">Day</span>
                  <select
                    autoFocus
                    disabled={session.is_locked}
                    value={dayOfWeek}
                    onChange={(e) => {
                      setDayOfWeek(Number(e.target.value));
                      setPreviewResult(null);
                    }}
                    className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-2 disabled:bg-slate-100"
                  >
                    {days.map((d, idx) => (
                      <option key={d} value={idx}>
                        {d}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="block">
                  <span className="font-semibold text-slate-700">Start Period (P1–P6)</span>
                  <select
                    disabled={session.is_locked}
                    value={startPeriod}
                    onChange={(e) => {
                      setStartPeriod(Number(e.target.value));
                      setPreviewResult(null);
                    }}
                    className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-2 disabled:bg-slate-100"
                  >
                    {eligiblePeriods.map((p) => (
                      <option key={p} value={p}>
                        {session.duration_periods === 2 ? `P${p}–P${p + 1} (2h Lab)` : `P${p} (1h)`}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="block">
                  <span className="font-semibold text-slate-700">
                    Room ({session.session_type === "PRACTICAL" ? "Labs & Valid Classrooms" : "Classrooms & Rooms"})
                  </span>
                  <select
                    disabled={session.is_locked}
                    value={roomId}
                    onChange={(e) => {
                      setRoomId(Number(e.target.value));
                      setPreviewResult(null);
                    }}
                    className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-2 disabled:bg-slate-100"
                  >
                    {primaryRooms.map((r) => {
                      const av = availByRoomId.get(r.id);
                      const statusSuffix =
                        av && !av.available
                          ? av.status === "RESTRICTED"
                            ? " [RESTRICTED]"
                            : ` [Busy: ${av.existing_allocations.map((a) => `${a.division_name} ${a.subject_short_name}`).join(", ")}]`
                          : " [Free]";
                      return (
                        <option key={r.id} value={r.id}>
                          {r.code} — {r.name}{statusSuffix}
                        </option>
                      );
                    })}
                    {fallbackRooms.length > 0 && (
                      <optgroup
                        label={
                          session.session_type === "PRACTICAL"
                            ? "Classrooms & Alternate Venues (Valid for Practicals)"
                            : "Other Configured Rooms"
                        }
                      >
                        {fallbackRooms.map((r) => {
                          const av = availByRoomId.get(r.id);
                          const statusSuffix =
                            av && !av.available
                              ? av.status === "RESTRICTED"
                                ? " [RESTRICTED]"
                                : ` [Busy: ${av.existing_allocations.map((a) => `${a.division_name} ${a.subject_short_name}`).join(", ")}]`
                              : " [Free]";
                          return (
                            <option key={r.id} value={r.id}>
                              {r.code} — {r.name} ({r.room_type}){statusSuffix}
                            </option>
                          );
                        })}
                      </optgroup>
                    )}
                  </select>
                </label>

                <label className="block">
                  <span className="font-semibold text-slate-700">Faculty</span>
                  <select
                    disabled={session.is_locked}
                    value={facultyValue}
                    onChange={(e) => {
                      setFacultyValue(e.target.value);
                      setPreviewResult(null);
                    }}
                    className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-2 disabled:bg-slate-100"
                  >
                    <option value="NONE">NONE — External / Non-Department Faculty</option>
                    {faculty.map((f) => (
                      <option key={f.id} value={String(f.id)}>
                        {f.code} — {f.full_name}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {/* Live Room Availability Picker for Selected Target Day & Period */}
              {effectiveRoomAvailability.length > 0 && (
                <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 text-[11px] space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-bold text-[#1E3A5F]">
                      Available Venues on {days[dayOfWeek] || `Day ${dayOfWeek + 1}`} P{startPeriod}:
                    </span>
                    <span className="text-[10px] text-slate-500">
                      {effectiveRoomAvailability.filter((a) => a.available).length} free ·{" "}
                      {effectiveRoomAvailability.filter((a) => !a.available).length} busy/restricted
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {effectiveRoomAvailability
                      .filter((a) => a.available)
                      .map((a) => (
                        <button
                          key={a.room_id}
                          type="button"
                          disabled={session.is_locked}
                          onClick={() => {
                            setRoomId(a.room_id);
                            setPreviewResult(null);
                          }}
                          className={`rounded-md border px-2 py-1 font-mono text-[10px] font-bold transition ${
                            roomId === a.room_id
                              ? "border-[#1E3A5F] bg-[#1E3A5F] text-white"
                              : a.room_type === "CLASSROOM"
                                ? "border-emerald-300 bg-emerald-50 text-emerald-900 hover:bg-emerald-100"
                                : "border-sky-300 bg-sky-50 text-[#1E3A5F] hover:bg-sky-100"
                          }`}
                        >
                          {a.room_code} ({a.room_type === "CLASSROOM" ? "Cls" : a.room_type === "LAB" ? "Lab" : a.room_type})
                        </button>
                      ))}
                  </div>
                  {(() => {
                    const chosenStatus = availByRoomId.get(roomId);
                    if (!chosenStatus || chosenStatus.available) return null;
                    return (
                      <div className="rounded border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[10px] text-rose-900">
                        <strong>Current Allocation in Room {chosenStatus.room_code}:</strong>{" "}
                        {chosenStatus.status === "RESTRICTED"
                          ? "Room is explicitly restricted for this period."
                          : chosenStatus.existing_allocations
                              .map(
                                (al) =>
                                  `${al.division_name} ${al.practical_group_name ? `(${al.practical_group_name}) ` : ""}${al.subject_short_name} · ${al.faculty_code}${al.is_locked ? " [LOCKED]" : ""}`,
                              )
                              .join(" | ")}
                      </div>
                    );
                  })()}
                </div>
              )}

              <label className="flex items-center gap-2 rounded-lg border border-indigo-200 bg-indigo-50/40 px-3 py-2 text-xs text-indigo-950">
                <input
                  type="checkbox"
                  checked={allowCascade}
                  onChange={(e) => setAllowCascade(e.target.checked)}
                  className="h-4 w-4 rounded border-indigo-300 text-indigo-700"
                />
                <span>
                  <strong>Auto-Resolve Conflicts (Cascade):</strong> Automatically shift conflicting unlocked sessions when target slot is occupied (locked blocks preserved).
                </span>
              </label>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-4">
                <button
                  type="button"
                  disabled={busy || session.is_locked}
                  onClick={handleDelete}
                  className="rounded-lg border border-rose-200 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-40"
                >
                  Delete Session
                </button>
                <div className="flex flex-wrap gap-2">
                  {onAutoResolveConflict && !session.is_locked && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        onClose();
                        void onAutoResolveConflict(session);
                      }}
                      className="rounded-lg border border-indigo-300 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-800 hover:bg-indigo-100"
                    >
                      Auto-Resolve Room/Slot
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleDryRunEdit}
                    className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Dry-Run Validate
                  </button>
                  <button
                    type="submit"
                    disabled={busy || session.is_locked}
                    className="rounded-lg bg-[#1E3A5F] px-4 py-1.5 text-xs font-semibold text-white hover:bg-[#152943] disabled:opacity-40"
                  >
                    {busy ? "Applying..." : "Apply Move"}
                  </button>
                </div>
              </div>
            </form>
          )}

          {/* MODE: SPLIT 1+1 */}
          {mode === "SPLIT" && (
            <div className="mt-4 flex flex-1 flex-col justify-between space-y-4 text-xs">
              <div className="rounded-lg bg-teal-50/70 border border-teal-200 p-3 text-teal-950">
                Split this 2-hour practical into two linked 1-hour blocks (supports across-break splits like <strong>P2 + P3</strong> or <strong>P4 + P5</strong>). Total load-sheet hours remain unchanged.
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-2 rounded-lg border border-slate-200 p-3">
                  <div className="font-bold text-[#1E3A5F]">Part 1 (1h)</div>
                  <label className="block">
                    <span className="font-medium">Day</span>
                    <select
                      value={part1Day}
                      onChange={(e) => setPart1Day(Number(e.target.value))}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
                    >
                      {days.map((d, i) => (
                        <option key={d} value={i}>{d}</option>
                      ))}
                    </select>
                  </label>
                  <label className="block">
                    <span className="font-medium">Period (P1–P6)</span>
                    <select
                      value={part1Period}
                      onChange={(e) => setPart1Period(Number(e.target.value))}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
                    >
                      {[1, 2, 3, 4, 5, 6].map((p) => (
                        <option key={p} value={p}>P{p}</option>
                      ))}
                    </select>
                  </label>
                  <label className="block">
                    <span className="font-medium">Venue (Lab or Classroom)</span>
                    <select
                      value={part1RoomId}
                      onChange={(e) => setPart1RoomId(Number(e.target.value))}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
                    >
                      {primaryRooms.map((r) => (
                        <option key={r.id} value={r.id}>{r.code} ({r.room_type})</option>
                      ))}
                      {fallbackRooms.map((r) => (
                        <option key={r.id} value={r.id}>{r.code} ({r.room_type})</option>
                      ))}
                    </select>
                  </label>
                </div>

                <div className="space-y-2 rounded-lg border border-slate-200 p-3">
                  <div className="font-bold text-[#1E3A5F]">Part 2 (1h)</div>
                  <label className="block">
                    <span className="font-medium">Day</span>
                    <select
                      value={part2Day}
                      onChange={(e) => setPart2Day(Number(e.target.value))}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
                    >
                      {days.map((d, i) => (
                        <option key={d} value={i}>{d}</option>
                      ))}
                    </select>
                  </label>
                  <label className="block">
                    <span className="font-medium">Period (P1–P6)</span>
                    <select
                      value={part2Period}
                      onChange={(e) => setPart2Period(Number(e.target.value))}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
                    >
                      {[1, 2, 3, 4, 5, 6].map((p) => (
                        <option key={p} value={p}>P{p}</option>
                      ))}
                    </select>
                  </label>
                  <label className="block">
                    <span className="font-medium">Venue (Lab or Classroom)</span>
                    <select
                      value={part2RoomId}
                      onChange={(e) => setPart2RoomId(Number(e.target.value))}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
                    >
                      {primaryRooms.map((r) => (
                        <option key={r.id} value={r.id}>{r.code} ({r.room_type})</option>
                      ))}
                      {fallbackRooms.map((r) => (
                        <option key={r.id} value={r.id}>{r.code} ({r.room_type})</option>
                      ))}
                    </select>
                  </label>
                </div>
              </div>

              <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
                <button
                  type="button"
                  disabled={busy || session.is_locked}
                  onClick={() => handleSplitSubmit(true)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Check Split Validity
                </button>
                <button
                  type="button"
                  disabled={busy || session.is_locked}
                  onClick={() => handleSplitSubmit(false)}
                  className="rounded-lg bg-teal-700 px-4 py-1.5 font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
                >
                  {busy ? "Splitting..." : "Apply Split 1+1"}
                </button>
              </div>
            </div>
          )}

          {/* MODE: MERGE BACK TO 2H */}
          {mode === "MERGE" && (
            <div className="mt-4 flex flex-1 flex-col justify-between space-y-4 text-xs">
              <div className="rounded-lg border border-indigo-200 bg-indigo-50/70 p-3 text-indigo-950">
                Recombine linked 1+1 split parts back into a single 2-hour consecutive laboratory session (<strong>P1–P2</strong>, <strong>P3–P4</strong>, or <strong>P5–P6</strong>).
              </div>
              <div className="grid grid-cols-2 gap-3">
                <label className="block">
                  <span className="font-semibold text-slate-700">Target Day</span>
                  <select
                    value={mergeDay}
                    onChange={(e) => setMergeDay(Number(e.target.value))}
                    className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-2"
                  >
                    {days.map((d, idx) => (
                      <option key={d} value={idx}>{d}</option>
                    ))}
                  </select>
                </label>
                <label className="block">
                  <span className="font-semibold text-slate-700">2h Continuous Window</span>
                  <select
                    value={mergeStartPeriod}
                    onChange={(e) => setMergeStartPeriod(Number(e.target.value))}
                    className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-2"
                  >
                    {[1, 3, 5].map((p) => (
                      <option key={p} value={p}>P{p}–P{p + 1}</option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
                <button
                  type="button"
                  disabled={busy || session.is_locked}
                  onClick={() => handleMergeSubmit(true)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Check Merge Validity
                </button>
                <button
                  type="button"
                  disabled={busy || session.is_locked}
                  onClick={() => handleMergeSubmit(false)}
                  className="rounded-lg bg-indigo-700 px-4 py-1.5 font-semibold text-white hover:bg-indigo-800 disabled:opacity-40"
                >
                  {busy ? "Merging..." : "Merge into 2h Lab"}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </dialog>
  );
}
