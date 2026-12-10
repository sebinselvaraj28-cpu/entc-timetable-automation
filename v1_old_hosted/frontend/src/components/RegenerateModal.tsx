"use client";

import { useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Lock, RefreshCw, Sparkles } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";
import {
  DivisionInfo,
  FacultyInfo,
  RoomInfo,
  ScopedRegeneratePreview,
  VersionProjection,
} from "@/types/timetable";

interface RegenerateModalProps {
  open: boolean;
  baseVersionId: number | null;
  divisions: DivisionInfo[];
  faculty: FacultyInfo[];
  rooms: RoomInfo[];
  days: string[];
  onClose: () => void;
  onPublished: (newProjection: VersionProjection, msg: string) => void;
}

export function RegenerateModal({
  open,
  baseVersionId,
  divisions,
  faculty,
  rooms,
  days,
  onClose,
  onPublished,
}: RegenerateModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const [scope, setScope] = useState<"CLASS" | "AREA" | "GLOBAL">("CLASS");
  const [targetDivisionId, setTargetDivisionId] = useState<number>(0);
  const [areaDay, setAreaDay] = useState<string>("");
  const [areaFacultyId, setAreaFacultyId] = useState<string>("");
  const [areaRoomId, setAreaRoomId] = useState<string>("");
  const [allowCrossClass, setAllowCrossClass] = useState(true);
  const [customName, setCustomName] = useState("");

  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [preview, setPreview] = useState<ScopedRegeneratePreview | null>(null);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (open) {
      if (divisions.length > 0 && targetDivisionId === 0) {
        setTargetDivisionId(divisions[0].id);
      }
      setPreview(null);
      setErrorMsg("");
      if (!dlg.open) dlg.showModal();
    } else if (dlg.open) {
      dlg.close();
    }
  }, [open, divisions, targetDivisionId]);

  const handleRunPreview = async () => {
    if (!baseVersionId) return;
    setBusy(true);
    setErrorMsg("");
    setPreview(null);
    try {
      const payload: Record<string, unknown> = {
        scope,
        name: customName.trim(),
        allow_cross_class_resolution: allowCrossClass,
      };
      if (scope === "CLASS") {
        payload.target_division_id = targetDivisionId || divisions[0]?.id;
      } else if (scope === "AREA") {
        if (targetDivisionId) payload.filter_division_id = targetDivisionId;
        if (areaDay !== "") payload.filter_day_of_week = Number(areaDay);
        if (areaFacultyId !== "") payload.filter_faculty_id = Number(areaFacultyId);
        if (areaRoomId !== "") payload.filter_room_id = Number(areaRoomId);
      }
      const res = await apiFetch<ScopedRegeneratePreview>(
        `/timetable/versions/${baseVersionId}/regenerate-preview`,
        {
          method: "POST",
          body: JSON.stringify(payload),
        },
      );
      setPreview(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to run regeneration preview");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmPublish = async () => {
    if (!preview?.candidate_version_id) return;
    setBusy(true);
    setErrorMsg("");
    try {
      await apiFetch(`/timetable/versions/${preview.candidate_version_id}/publish`, {
        method: "POST",
      });
      const proj = await apiFetch<VersionProjection>(
        `/timetable/versions/${preview.candidate_version_id}`,
      );
      onPublished(
        proj,
        `Published ${scope} regeneration v${proj.version.version_number} (${preview.locked_unchanged_count} locked blocks preserved).`,
      );
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Publish failed");
    } finally {
      setBusy(false);
    }
  };

  const changedDiff = (preview?.diff_from_baseline || []).filter((d) => d.change_type !== "UNCHANGED");

  return (
    <dialog
      ref={dialogRef}
      {...({ closedby: "any" } as any)}
      aria-labelledby="regen-dialog-title"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      className="m-auto w-full max-w-3xl rounded-2xl border border-slate-200 bg-white p-0 text-slate-900 shadow-2xl"
    >
      <div className="p-6">
        <div className="flex items-start justify-between border-b border-slate-100 pb-4">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full bg-indigo-50 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-indigo-800">
              <Sparkles className="h-3 w-3" /> Global Optimization Mode (Preview Required)
            </div>
            <h1 id="regen-dialog-title" className="mt-1 text-lg font-bold text-[#1E3A5F]">
              Scoped Regeneration &amp; Optimization Preview
            </h1>
            <p className="text-xs text-slate-500">
              Locked sessions are strictly untouched. Inspect proposed changes before committing to Master Timetable.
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

        {/* Scope Selection */}
        <div className="mt-4 grid gap-3 sm:grid-cols-3 text-xs">
          {[
            {
              key: "CLASS" as const,
              title: "Regenerate Selected Class",
              desc: "Preserves all other classes (or uses minimal cross-class relaxation only if required).",
            },
            {
              key: "AREA" as const,
              title: "Optimize Selected Area",
              desc: "Target only specific class/day/faculty/lab slice while keeping surrounding timetable steady.",
            },
            {
              key: "GLOBAL" as const,
              title: "Regenerate Entire Department",
              desc: "Full optimization across SE-A, SE-B, TE-A, TE-B & BE while respecting all locked blocks.",
            },
          ].map((opt) => (
            <button
              key={opt.key}
              type="button"
              onClick={() => {
                setScope(opt.key);
                setPreview(null);
              }}
              className={`rounded-xl border p-3 text-left transition ${
                scope === opt.key
                  ? "border-[#1E3A5F] bg-[#1E3A5F]/5 ring-2 ring-[#1E3A5F]"
                  : "border-slate-200 hover:bg-slate-50"
              }`}
            >
              <div className="font-bold text-[#1E3A5F]">{opt.title}</div>
              <div className="mt-1 text-[11px] text-slate-600">{opt.desc}</div>
            </button>
          ))}
        </div>

        {/* Scope Parameters */}
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
          {(scope === "CLASS" || scope === "AREA") && (
            <label className="block">
              <span className="font-semibold text-slate-700">
                {scope === "CLASS" ? "Target Division" : "Filter Division"}
              </span>
              <select
                value={targetDivisionId}
                onChange={(e) => setTargetDivisionId(Number(e.target.value))}
                className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
              >
                {scope === "AREA" && <option value={0}>Any Division</option>}
                {divisions.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </label>
          )}

          {scope === "AREA" && (
            <>
              <label className="block">
                <span className="font-semibold text-slate-700">Filter Day</span>
                <select
                  value={areaDay}
                  onChange={(e) => setAreaDay(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
                >
                  <option value="">All Days</option>
                  {days.map((d, idx) => (
                    <option key={d} value={idx}>{d}</option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="font-semibold text-slate-700">Filter Faculty</span>
                <select
                  value={areaFacultyId}
                  onChange={(e) => setAreaFacultyId(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
                >
                  <option value="">Any Faculty</option>
                  {faculty.map((f) => (
                    <option key={f.id} value={f.id}>{f.code} — {f.full_name}</option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="font-semibold text-slate-700">Filter Room</span>
                <select
                  value={areaRoomId}
                  onChange={(e) => setAreaRoomId(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
                >
                  <option value="">Any Room</option>
                  {rooms.map((r) => (
                    <option key={r.id} value={r.id}>{r.code}</option>
                  ))}
                </select>
              </label>
            </>
          )}

          <label className="block sm:col-span-2">
            <span className="font-semibold text-slate-700">Version Label (Optional)</span>
            <input
              type="text"
              placeholder={`${scope} Optimization Candidate`}
              value={customName}
              onChange={(e) => setCustomName(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
            />
          </label>
        </div>

        {scope !== "GLOBAL" && (
          <label className="mt-3 flex items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={allowCrossClass}
              onChange={(e) => setAllowCrossClass(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-[#1E3A5F]"
            />
            Allow minimal cross-class unlocked session adjustments only if shared faculty/labs prevent local resolution
          </label>
        )}

        {errorMsg && (
          <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
            {errorMsg}
          </div>
        )}

        {/* Preview Summary & Diff Table */}
        {preview && (
          <div className="mt-4 space-y-3 rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                {preview.feasible ? (
                  <CheckCircle2 className="h-5 w-5 text-emerald-600" />
                ) : (
                  <AlertTriangle className="h-5 w-5 text-rose-600" />
                )}
                <span className="font-bold text-slate-900">
                  {preview.feasible
                    ? `Candidate v${preview.candidate_version_number} Ready (${preview.solver_status}, ${preview.solve_time_ms}ms)`
                    : "Infeasible with Current Locked Blocks"}
                </span>
                {preview.feasible && <StatusBadge status={preview.solver_status || "FEASIBLE"} />}
              </div>
              <div className="flex items-center gap-2 font-mono text-[11px]">
                <span className="inline-flex items-center gap-1 rounded bg-amber-100 px-2 py-0.5 font-semibold text-amber-900">
                  <Lock className="h-3 w-3" /> {preview.locked_unchanged_count} Locked Unchanged
                </span>
                <span className="rounded bg-white px-2 py-0.5 border border-slate-200 font-semibold">
                  {changedDiff.length} Changed Slots
                </span>
              </div>
            </div>

            {preview.used_cross_class_relaxation && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-[11px] text-amber-900">
                Cross-class resource contention required adjusting {preview.cross_class_changes.length} unlocked block(s) outside the target class. Review below before publishing.
              </div>
            )}

            {!preview.feasible && preview.conflicts && (
              <ul className="list-disc pl-5 text-rose-700 space-y-1">
                {preview.conflicts.map((c, idx) => (
                  <li key={idx}>{c}</li>
                ))}
              </ul>
            )}

            {preview.feasible && (
              <div className="max-h-56 overflow-y-auto rounded-lg border border-slate-200 bg-white">
                <table className="w-full text-left text-[11px]">
                  <thead className="sticky top-0 bg-slate-100 font-semibold">
                    <tr>
                      <th className="px-2.5 py-1.5">Change</th>
                      <th className="px-2.5 py-1.5">Class</th>
                      <th className="px-2.5 py-1.5">Subject</th>
                      <th className="px-2.5 py-1.5">Faculty</th>
                      <th className="px-2.5 py-1.5">From Slot</th>
                      <th className="px-2.5 py-1.5">To Slot</th>
                    </tr>
                  </thead>
                  <tbody>
                    {changedDiff.length === 0 ? (
                      <tr>
                        <td colSpan={6} className="px-3 py-4 text-center text-slate-500">
                          All slots identical to baseline (no changes needed).
                        </td>
                      </tr>
                    ) : (
                      changedDiff.slice(0, 60).map((d, idx) => (
                        <tr key={idx} className="border-t border-slate-100 hover:bg-slate-50">
                          <td className="px-2.5 py-1.5">
                            <StatusBadge status={d.change_type === "MOVED" ? "WARNINGS" : d.change_type === "ADDED" ? "COMPLETE" : "INVALID"} />
                          </td>
                          <td className="px-2.5 py-1.5 font-semibold">{d.division_name} {d.practical_group_name ? `(${d.practical_group_name})` : ""}</td>
                          <td className="px-2.5 py-1.5">{d.subject_name}</td>
                          <td className="px-2.5 py-1.5 font-mono">{d.faculty_display}</td>
                          <td className="px-2.5 py-1.5 font-mono text-slate-500">{d.from_slot || "—"}</td>
                          <td className="px-2.5 py-1.5 font-mono font-semibold text-[#1E3A5F]">{d.to_slot || "—"}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* Footer Actions */}
        <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-4 text-xs">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-300 px-3.5 py-2 font-semibold text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </button>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={handleRunPreview}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#1E3A5F] bg-white px-4 py-2 font-semibold text-[#1E3A5F] hover:bg-slate-50 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
              {busy ? "Solving Preview..." : "Generate Diff Preview"}
            </button>
            {preview?.feasible && preview.candidate_version_id && (
              <button
                type="button"
                disabled={busy}
                onClick={handleConfirmPublish}
                className="rounded-lg bg-emerald-700 px-4 py-2 font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
              >
                Confirm &amp; Publish v{preview.candidate_version_number}
              </button>
            )}
          </div>
        </div>
      </div>
    </dialog>
  );
}
