"use client";

import { useEffect, useRef } from "react";
import { AlertTriangle, ArrowRight, CheckCircle2, Lock, Sparkles } from "lucide-react";
import { CascadeAlternative, MoveValidationResult, ScheduledSessionItem } from "@/types/timetable";

interface CascadePreviewModalProps {
  open: boolean;
  dragSession: ScheduledSessionItem | null;
  targetDay: number;
  targetPeriod: number;
  days: string[];
  validation: MoveValidationResult | null;
  busy: boolean;
  resolveTitle?: string;
  onApplyCascade: () => Promise<void>;
  onSelectAlternative: (alt: CascadeAlternative) => Promise<void>;
  onCancel: () => void;
}

export function CascadePreviewModal({
  open,
  dragSession,
  targetDay,
  targetPeriod,
  days,
  validation,
  busy,
  resolveTitle,
  onApplyCascade,
  onSelectAlternative,
  onCancel,
}: CascadePreviewModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (open && validation) {
      if (!dlg.open) dlg.showModal();
    } else if (dlg.open) {
      dlg.close();
    }
  }, [open, validation]);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg || "closedBy" in HTMLDialogElement.prototype) return;
    let outside = false;
    const check = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    const onDown = (e: PointerEvent) => {
      outside = check(e);
    };
    const onUp = (e: PointerEvent) => {
      if (outside && check(e)) onCancel();
    };
    dlg.addEventListener("pointerdown", onDown);
    dlg.addEventListener("pointerup", onUp);
    return () => {
      dlg.removeEventListener("pointerdown", onDown);
      dlg.removeEventListener("pointerup", onUp);
    };
  }, [onCancel]);

  const isCascadeReady = validation?.category === "CASCADE_REQUIRED";
  const diffs = validation?.cascade_diff || [];
  const alternatives = validation?.alternatives || [];

  return (
    <dialog
      ref={dialogRef}
      {...({ closedby: "any" } as any)}
      aria-labelledby="cascade-dialog-title"
      onCancel={(e) => {
        e.preventDefault();
        onCancel();
      }}
      className="m-auto w-full max-w-2xl rounded-2xl border border-slate-200 bg-white p-0 text-slate-900 shadow-2xl"
    >
      {validation && (dragSession || resolveTitle) && (
        <div className="p-6 space-y-4">
          <div className="flex items-start justify-between border-b border-slate-100 pb-4">
            <div>
              <div
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider ${
                  isCascadeReady ? "bg-indigo-50 text-indigo-800" : "bg-rose-50 text-rose-800"
                }`}
              >
                {isCascadeReady ? (
                  <>
                    <Sparkles className="h-3 w-3" /> Dependency-Aware Cascading Rescheduling
                  </>
                ) : (
                  <>
                    <AlertTriangle className="h-3 w-3" /> Move Blocked by Constraints / Locks
                  </>
                )}
              </div>
              <h1 id="cascade-dialog-title" className="mt-1 text-lg font-bold text-[#1E3A5F]">
                {isCascadeReady
                  ? "Automatic Conflict Resolution Ready"
                  : "Cannot Apply Rearrangement"}
              </h1>
              {resolveTitle ? (
                <p className="mt-0.5 text-xs text-slate-600">{resolveTitle}</p>
              ) : (
                dragSession && (
                  <p className="mt-0.5 text-xs text-slate-600">
                    Requested move: <strong>{dragSession.division_name}</strong>{" "}
                    {dragSession.practical_group_name ? `(${dragSession.practical_group_name})` : ""} —{" "}
                    <strong>{dragSession.subject_short_name}</strong> →{" "}
                    <span className="font-mono font-bold text-[#1E3A5F]">
                      {days[targetDay] || `Day ${targetDay}`} P{targetPeriod}
                    </span>
                  </p>
                )
              )}
            </div>
            <button
              type="button"
              onClick={onCancel}
              className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-100"
            >
              Close
            </button>
          </div>

          {isCascadeReady ? (
            <div className="space-y-3 text-xs">
              <div className="flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-emerald-900">
                <span className="flex items-center gap-2 font-semibold">
                  <CheckCircle2 className="h-4 w-4 text-emerald-700" />
                  {validation.summary_message} Locked blocks remain protected &amp; unrelated allocations preserved.
                </span>
                <span className="inline-flex items-center gap-1 rounded bg-white px-2 py-0.5 font-mono text-[10px] font-bold text-amber-800 border border-amber-200">
                  <Lock className="h-3 w-3" /> Locks Unchanged
                </span>
              </div>

              {validation.resolved_conflicts && validation.resolved_conflicts.length > 0 && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 px-3 py-2 text-[11px] text-emerald-900 space-y-0.5">
                  <div className="font-bold">Resolved Conflicts:</div>
                  {validation.resolved_conflicts.map((rc, idx) => (
                    <div key={`res-${idx}`}>✓ {rc.explanation}</div>
                  ))}
                </div>
              )}

              {validation.pre_existing_conflicts && validation.pre_existing_conflicts.length > 0 && (
                <div className="rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2 text-[11px] text-amber-900 space-y-0.5">
                  <div className="font-bold">Remaining Unrelated Pre-Existing Conflicts:</div>
                  {validation.pre_existing_conflicts.map((pe, idx) => (
                    <div key={`pre-${idx}`}>• {pe.explanation}</div>
                  ))}
                </div>
              )}

              <div className="table-wrapper max-h-60 rounded-lg border border-slate-200" tabIndex={0} role="region" aria-label="Cascaded timetable adjustments">
                <table className="w-full border-separate border-spacing-0 text-left text-[11px]">
                  <thead className="sticky top-0 bg-slate-100 font-semibold">
                    <tr>
                      <th className="border-b border-slate-200 px-3 py-2">Class</th>
                      <th className="border-b border-slate-200 px-3 py-2">Subject</th>
                      <th className="border-b border-slate-200 px-3 py-2">Faculty</th>
                      <th className="border-b border-slate-200 px-3 py-2">Previous Slot</th>
                      <th className="border-b border-slate-200 px-3 py-2">New Slot</th>
                    </tr>
                  </thead>
                  <tbody>
                    {diffs.map((d, idx) => (
                      <tr key={idx} className="hover:bg-slate-50">
                        <td className="border-b border-slate-100 px-3 py-1.5 font-semibold">
                          {d.division_name} {d.practical_group_name ? `(${d.practical_group_name})` : ""}
                        </td>
                        <td className="border-b border-slate-100 px-3 py-1.5">{d.subject_name}</td>
                        <td className="border-b border-slate-100 px-3 py-1.5 font-mono">{d.faculty_display}</td>
                        <td className="border-b border-slate-100 px-3 py-1.5 font-mono text-slate-500">{d.from_slot}</td>
                        <td className="border-b border-slate-100 px-3 py-1.5 font-mono font-bold text-[#1E3A5F]">
                          {d.to_slot}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-rose-900">
                <div className="font-bold">Conflict Explanation:</div>
                <p className="mt-1">{validation.summary_message}</p>
                {validation.hard_errors.length > 0 && (
                  <ul className="mt-1.5 list-disc pl-5 space-y-0.5 text-[11px]">
                    {validation.hard_errors.map((he, i) => (
                      <li key={i}>{he.explanation}</li>
                    ))}
                  </ul>
                )}
              </div>

              {alternatives.length > 0 && (
                <div className="rounded-lg border border-indigo-200 bg-indigo-50/50 p-3 space-y-2">
                  <div className="font-bold text-[#1E3A5F]">
                    TRY ANOTHER ARRANGEMENT — Closest Feasible Slots:
                  </div>
                  <div className="grid gap-2 sm:grid-cols-3">
                    {alternatives.map((alt, idx) => (
                      <button
                        key={idx}
                        type="button"
                        disabled={busy}
                        onClick={() => onSelectAlternative(alt)}
                        className="flex flex-col justify-between rounded-lg border border-indigo-200 bg-white p-2.5 text-left hover:border-[#1E3A5F] hover:shadow-xs disabled:opacity-50"
                      >
                        <div className="font-mono font-bold text-[#1E3A5F] flex items-center justify-between">
                          <span>{alt.day_name} P{alt.start_period}</span>
                          <ArrowRight className="h-3.5 w-3.5" />
                        </div>
                        <div className="mt-1 text-[10px] text-slate-600">
                          {alt.mode === "DIRECT" ? "Direct Valid Move" : `Cascade (${alt.moved_count} moved)`}
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Modal Action Footer */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-4 text-xs">
            <button
              type="button"
              disabled={busy}
              onClick={onCancel}
              className="rounded-lg border border-slate-300 px-4 py-2 font-semibold text-slate-700 hover:bg-slate-50"
            >
              CANCEL
            </button>

            <div className="flex items-center gap-2">
              {isCascadeReady && alternatives.length > 0 && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onSelectAlternative(alternatives[0])}
                  className="rounded-lg border border-indigo-300 bg-indigo-50 px-3.5 py-2 font-semibold text-indigo-800 hover:bg-indigo-100"
                >
                  TRY ANOTHER ARRANGEMENT
                </button>
              )}
              {isCascadeReady && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={onApplyCascade}
                  className="rounded-lg bg-emerald-700 px-4 py-2 font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
                >
                  {busy ? "Applying Rearrangement..." : "APPLY CHANGES"}
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </dialog>
  );
}
