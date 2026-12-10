"use client";

import { useState } from "react";
import { Lock, Split, Trash2, Unlock, X } from "lucide-react";
import type { FacultySummary, PeriodSlotConfig, RoomSummary, ScheduledSessionItem } from "@/types/timetable";

interface SessionEditModalProps {
  session: ScheduledSessionItem;
  days: string[];
  periods: PeriodSlotConfig[];
  faculty: FacultySummary[];
  rooms: RoomSummary[];
  editable: boolean;
  onClose: () => void;
  onSave: (
    sessionId: number,
    updates: {
      day_of_week: number;
      start_period: number;
      faculty_id: number | null;
      room_id: number | null;
      is_locked: boolean;
    }
  ) => Promise<void>;
  onSplit: (sessionId: number) => Promise<void>;
  onDelete: (sessionId: number) => Promise<void>;
}

export function SessionEditModal({
  session,
  days,
  periods,
  faculty,
  rooms,
  editable,
  onClose,
  onSave,
  onSplit,
  onDelete,
}: SessionEditModalProps) {
  const [dayOfWeek, setDayOfWeek] = useState(session.day_of_week);
  const [startPeriod, setStartPeriod] = useState(session.start_period);
  const [facultyId, setFacultyId] = useState<number | null>(session.faculty_id);
  const [roomId, setRoomId] = useState<number | null>(session.room_id);
  const [isLocked, setIsLocked] = useState(session.is_locked);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setSaving(true);
    try {
      await onSave(session.id, {
        day_of_week: dayOfWeek,
        start_period: startPeriod,
        faculty_id: facultyId,
        room_id: roomId,
        is_locked: isLocked,
      });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update session");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-xs">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-5 shadow-lg">
        <div className="mb-4 flex items-start justify-between">
          <div>
            <h3 className="text-base font-semibold text-slate-900">
              {session.custom_label || session.subject_short_name} ({session.division_name})
            </h3>
            <p className="text-xs text-slate-500">
              {session.session_type}
              {session.practical_group_name ? ` · Batch ${session.practical_group_name}` : ""}
              {` · ${session.duration_periods}h`}
            </p>
          </div>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700">
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSave} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Day</label>
              <select
                value={dayOfWeek}
                disabled={!editable || isLocked}
                onChange={(e) => setDayOfWeek(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-sm disabled:bg-slate-100"
              >
                {days.map((d, idx) => (
                  <option key={d} value={idx}>
                    {d}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Start Period</label>
              <select
                value={startPeriod}
                disabled={!editable || isLocked}
                onChange={(e) => setStartPeriod(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-sm disabled:bg-slate-100"
              >
                {periods.map((p) => (
                  <option key={p.period_no} value={p.period_no}>
                    {p.label} ({p.start_time})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Faculty</label>
            <select
              value={facultyId ?? ""}
              disabled={!editable || isLocked}
              onChange={(e) => setFacultyId(e.target.value ? Number(e.target.value) : null)}
              className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-sm disabled:bg-slate-100"
            >
              <option value="">Unassigned</option>
              {faculty.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.code} — {f.full_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Room / Laboratory</label>
            <select
              value={roomId ?? ""}
              disabled={!editable || isLocked}
              onChange={(e) => setRoomId(e.target.value ? Number(e.target.value) : null)}
              className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-sm disabled:bg-slate-100"
            >
              <option value="">Unassigned</option>
              {rooms.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.code} ({r.room_type})
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
            <span className="text-xs font-medium text-slate-700">Lock Session</span>
            <button
              type="button"
              disabled={!editable}
              onClick={() => setIsLocked((prev) => !prev)}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ${
                isLocked ? "bg-amber-100 text-amber-800" : "bg-white text-slate-700 border border-slate-300"
              }`}
            >
              {isLocked ? <Lock className="h-3.5 w-3.5" /> : <Unlock className="h-3.5 w-3.5" />}
              {isLocked ? "Locked" : "Unlocked"}
            </button>
          </div>

          {error && <p className="rounded-md bg-red-50 px-3 py-2 text-xs text-red-700">{error}</p>}

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
            <div className="flex items-center gap-2">
              {editable && !isLocked && session.duration_periods >= 2 && (
                <button
                  type="button"
                  onClick={async () => {
                    await onSplit(session.id);
                    onClose();
                  }}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  <Split className="h-3.5 w-3.5" />
                  Split 1+1
                </button>
              )}
              {editable && !isLocked && (
                <button
                  type="button"
                  onClick={async () => {
                    await onDelete(session.id);
                    onClose();
                  }}
                  className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-2.5 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Delete
                </button>
              )}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                Cancel
              </button>
              {editable && (
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-lg bg-blue-700 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-blue-800 disabled:opacity-60"
                >
                  {saving ? "Saving..." : "Save"}
                </button>
              )}
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
