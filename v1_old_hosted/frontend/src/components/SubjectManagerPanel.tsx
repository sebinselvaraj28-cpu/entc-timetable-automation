"use client";

import { useState } from "react";
import { AlertTriangle, Archive, BookPlus, CheckCircle2, RotateCcw } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { CapacityImpact, DivisionInfo, FacultyInfo, RoomInfo, SubjectManagerItem } from "@/types/timetable";

interface SubjectManagerPanelProps {
  subjects: SubjectManagerItem[];
  capacityImpact: CapacityImpact | null;
  divisions: DivisionInfo[];
  faculty: FacultyInfo[];
  rooms: RoomInfo[];
  canEdit: boolean;
  onNotify: (msg: string) => void;
  onRefresh: () => Promise<void>;
}

interface AssignmentDraft {
  enabled: boolean;
  division_id: number;
  faculty_id: number | "";
  lec_hours: number;
  pr_hours: number;
  tut_hours: number;
  pr_block_size: number;
  preferred_periods: number[];
}

export function SubjectManagerPanel({
  subjects,
  capacityImpact,
  divisions,
  faculty,
  rooms,
  canEdit,
  onNotify,
  onRefresh,
}: SubjectManagerPanelProps) {
  const [showArchived, setShowArchived] = useState(false);
  const [busy, setBusy] = useState(false);
  const [editingSubjectId, setEditingSubjectId] = useState<number | null>(null);

  // Add / Edit Subject Form State
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [shortName, setShortName] = useState("");
  const [yearLevel, setYearLevel] = useState("SE");
  const [subjectKind, setSubjectKind] = useState("TRAINING");
  const [isCompulsory, setIsCompulsory] = useState(false);
  const [notes, setNotes] = useState("");
  const [eligibleRooms, setEligibleRooms] = useState<number[]>([]);
  const [prefPeriods, setPrefPeriods] = useState<number[]>([]);
  const [assignments, setAssignments] = useState<Record<number, AssignmentDraft>>({});

  const labRooms = rooms.filter((r) => r.room_type === "LAB");

  const initBlankAssignments = () => {
    const map: Record<number, AssignmentDraft> = {};
    divisions.forEach((d) => {
      map[d.id] = {
        enabled: false,
        division_id: d.id,
        faculty_id: "",
        lec_hours: 1,
        pr_hours: 0,
        tut_hours: 0,
        pr_block_size: 2,
        preferred_periods: [],
      };
    });
    return map;
  };

  const resetForm = () => {
    setEditingSubjectId(null);
    setCode("");
    setName("");
    setShortName("");
    setYearLevel("SE");
    setSubjectKind("TRAINING");
    setIsCompulsory(false);
    setNotes("");
    setEligibleRooms([]);
    setPrefPeriods([]);
    setAssignments(initBlankAssignments());
  };

  const loadForEdit = (s: SubjectManagerItem) => {
    setEditingSubjectId(s.id);
    setCode(s.code);
    setName(s.name);
    setShortName(s.short_name);
    setYearLevel(s.year_level);
    setSubjectKind(s.subject_kind || "REGULAR");
    setIsCompulsory(s.is_compulsory);
    setNotes(s.notes || "");
    setEligibleRooms(s.eligible_labs.map((l) => l.room_id));
    setPrefPeriods(s.preferred_periods || []);
    const map = initBlankAssignments();
    s.requirements.forEach((r) => {
      if (!r.division_id || !r.active) return;
      const prev = map[r.division_id] || {
        enabled: true,
        division_id: r.division_id,
        faculty_id: r.faculty_id || "",
        lec_hours: 0,
        pr_hours: 0,
        tut_hours: 0,
        pr_block_size: 2,
        preferred_periods: [],
      };
      prev.enabled = true;
      if (r.faculty_id) prev.faculty_id = r.faculty_id;
      if (r.session_type === "PRACTICAL") {
        prev.pr_hours = r.weekly_hours;
        prev.pr_block_size = r.block_size || 2;
      } else if (r.session_type === "TUTORIAL") {
        prev.tut_hours = r.weekly_hours;
      } else {
        prev.lec_hours = r.weekly_hours;
      }
      map[r.division_id] = prev;
    });
    setAssignments(map);
  };

  const handleSaveSubject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!code.trim() || !name.trim() || !shortName.trim()) {
      onNotify("Please provide subject code, full name, and abbreviation.");
      return;
    }
    setBusy(true);
    try {
      const enabledAssignments = Object.values(assignments)
        .filter((a) => a.enabled)
        .map((a) => ({
          division_id: a.division_id,
          faculty_id: a.faculty_id === "" ? null : Number(a.faculty_id),
          display_faculty_code:
            a.faculty_id === ""
              ? "NONE"
              : faculty.find((f) => f.id === Number(a.faculty_id))?.code || "NONE",
          lec_hours: a.lec_hours,
          pr_hours: a.pr_hours,
          tut_hours: a.tut_hours,
          pr_block_size: a.pr_block_size,
          preferred_periods: a.preferred_periods.length ? a.preferred_periods : prefPeriods,
        }));

      const endpoint = editingSubjectId
        ? `/curriculum/subjects/${editingSubjectId}`
        : "/curriculum/subjects";
      const method = editingSubjectId ? "PATCH" : "POST";

      const res = await apiFetch<{ capacity_impact: CapacityImpact }>(endpoint, {
        method,
        body: JSON.stringify({
          code,
          name,
          short_name: shortName,
          year_level: yearLevel,
          subject_kind: subjectKind,
          category: subjectKind === "TRAINING" ? "TRAINING" : isCompulsory ? "COMPULSORY" : "ACTIVITY",
          is_compulsory: isCompulsory,
          preferred_periods: prefPeriods,
          eligible_room_ids: eligibleRooms,
          notes,
          assignments: enabledAssignments,
        }),
      });
      await onRefresh();
      resetForm();
      const overflowMsg = res.capacity_impact?.overflow_warnings?.length
        ? ` Warning: ${res.capacity_impact.overflow_warnings[0]}`
        : "";
      onNotify(`Saved subject '${shortName}' and updated builder block palette.${overflowMsg}`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to save subject");
    } finally {
      setBusy(false);
    }
  };

  const handleArchiveToggle = async (s: SubjectManagerItem) => {
    setBusy(true);
    try {
      await apiFetch(`/curriculum/subjects/${s.id}/${s.is_archived ? "unarchive" : "archive"}`, {
        method: "POST",
      });
      await onRefresh();
      onNotify(`${s.is_archived ? "Restored" : "Archived"} '${s.short_name}' cleanly (historical schedules preserved).`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to update subject status");
    } finally {
      setBusy(false);
    }
  };

  const activeDivAssigns = divisions.map(
    (d) =>
      assignments[d.id] || {
        enabled: false,
        division_id: d.id,
        faculty_id: "",
        lec_hours: 1,
        pr_hours: 0,
        tut_hours: 0,
        pr_block_size: 2,
        preferred_periods: [],
      },
  );

  // Preview local capacity delta before saving
  const projectedOverflows = (capacityImpact?.divisions || []).filter((d) => {
    const asgn = assignments[d.division_id];
    const extra = asgn?.enabled ? asgn.lec_hours + asgn.tut_hours + (asgn.pr_hours > 0 ? asgn.pr_hours : 0) : 0;
    return !editingSubjectId && d.total_class_hours + extra > 30;
  });

  const visibleSubjects = subjects.filter((s) => showArchived || !s.is_archived);

  return (
    <div className="space-y-5">
      {/* Live Capacity Impact Warning Banner */}
      {capacityImpact && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-bold text-[#1E3A5F]">Subject &amp; Curriculum Manager</h2>
              <p className="text-xs text-slate-500">
                Add Aptitude Training, Soft Skills, Guest Lectures, Tutorials, or Syllabus Courses dynamically across multiple classes. Saved items immediately update the Manual Builder Palette.
              </p>
            </div>
            <div className="text-xs font-semibold text-slate-700">
              Total Teaching Hours: <span className="font-mono text-[#1E3A5F]">{capacityImpact.total_teaching_hours}h</span> · Lab Demand:{" "}
              <span className="font-mono text-[#1E3A5F]">
                {capacityImpact.total_lab_batch_hours}/{capacityImpact.total_lab_capacity_hours}h
              </span>
            </div>
          </div>

          {capacityImpact.has_capacity_overflow && (
            <div className="mt-3 flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-700" />
              <div>
                <strong>Capacity Overflow Advisory:</strong> {capacityImpact.overflow_warnings.join(" | ")}
              </div>
            </div>
          )}

          <div className="mt-3 grid gap-2.5 sm:grid-cols-5">
            {capacityImpact.divisions.map((d) => (
              <div key={d.division_id} className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs">
                <div className="flex items-center justify-between font-bold text-[#1E3A5F]">
                  <span>{d.division_name}</span>
                  <span className={d.exceeds_capacity ? "text-amber-700" : "text-emerald-700"}>
                    {d.total_class_hours}/30h
                  </span>
                </div>
                <div className="mt-0.5 text-[10px] text-slate-600">
                  Lec: {d.lecture_hours}h · Lab slots: {d.practical_class_hours}h
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Add / Edit Form */}
      {canEdit && (
        <form onSubmit={handleSaveSubject} className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-4 text-xs">
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <h3 className="text-sm font-bold text-[#1E3A5F] flex items-center gap-1.5">
              <BookPlus className="h-4 w-4" />
              {editingSubjectId ? "Edit Subject / Curriculum Requirement" : "Add New Subject, Training or Activity"}
            </h3>
            {editingSubjectId && (
              <button type="button" onClick={resetForm} className="rounded border border-slate-300 px-2.5 py-1 font-semibold hover:bg-slate-50">
                Cancel Edit / Create New
              </button>
            )}
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <div>
              <label htmlFor="subj-code" className="block font-semibold text-slate-700">Subject Code *</label>
              <input
                id="subj-code"
                required
                disabled={Boolean(editingSubjectId)}
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="e.g. APT-TRAIN"
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 disabled:bg-slate-100"
              />
            </div>
            <div className="lg:col-span-2">
              <label htmlFor="subj-name" className="block font-semibold text-slate-700">Full Subject / Activity Name *</label>
              <input
                id="subj-name"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Aptitude Training"
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label htmlFor="subj-short" className="block font-semibold text-slate-700">Abbreviation *</label>
              <input
                id="subj-short"
                required
                value={shortName}
                onChange={(e) => setShortName(e.target.value)}
                placeholder="e.g. APT"
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label htmlFor="subj-year" className="block font-semibold text-slate-700">Year Level</label>
              <select
                id="subj-year"
                value={yearLevel}
                onChange={(e) => setYearLevel(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                {["SE", "TE", "BE", "ALL"].map((y) => (
                  <option key={y} value={y}>{y}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="subj-kind" className="block font-semibold text-slate-700">Category</label>
              <select
                id="subj-kind"
                value={subjectKind}
                onChange={(e) => setSubjectKind(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                {["THEORY", "PRACTICAL", "TUTORIAL", "TRAINING", "ACTIVITY", "SPECIAL"].map((k) => (
                  <option key={k} value={k}>{k}</option>
                ))}
              </select>
            </div>
          </div>

          {/* Applicable Classes & Per-Section Faculty + Hours */}
          <fieldset className="rounded-lg border border-slate-200 p-3">
            <legend className="px-1 font-bold text-slate-700">Section Assignments, Weekly Hours &amp; Faculty</legend>
            <div className="space-y-2 mt-1">
              {activeDivAssigns.map((asgn) => {
                const divObj = divisions.find((d) => d.id === asgn.division_id);
                if (!divObj) return null;
                return (
                  <div
                    key={divObj.id}
                    className={`flex flex-wrap items-center gap-3 rounded-lg border p-2 ${
                      asgn.enabled ? "border-indigo-200 bg-indigo-50/40" : "border-slate-100 bg-slate-50/60"
                    }`}
                  >
                    <label className="flex w-24 items-center gap-2 font-bold text-[#1E3A5F]">
                      <input
                        type="checkbox"
                        checked={asgn.enabled}
                        onChange={(e) =>
                          setAssignments((prev) => ({
                            ...prev,
                            [divObj.id]: { ...asgn, enabled: e.target.checked },
                          }))
                        }
                        className="h-4 w-4 accent-[#1E3A5F]"
                      />
                      {divObj.name}
                    </label>
                    {asgn.enabled && (
                      <>
                        <label className="flex items-center gap-1.5">
                          <span className="text-slate-600">Faculty:</span>
                          <select
                            value={asgn.faculty_id}
                            onChange={(e) =>
                              setAssignments((prev) => ({
                                ...prev,
                                [divObj.id]: { ...asgn, faculty_id: e.target.value === "" ? "" : Number(e.target.value) },
                              }))
                            }
                            className="rounded border border-slate-300 bg-white px-2 py-1"
                          >
                            <option value="">NONE — External / Non-Department Faculty</option>
                            {faculty.map((f) => (
                              <option key={f.id} value={f.id}>
                                {f.code} — {f.full_name}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="flex items-center gap-1">
                          <span className="text-slate-600">Lec/wk:</span>
                          <input
                            type="number"
                            min={0}
                            max={15}
                            value={asgn.lec_hours}
                            onChange={(e) =>
                              setAssignments((prev) => ({
                                ...prev,
                                [divObj.id]: { ...asgn, lec_hours: Number(e.target.value) },
                              }))
                            }
                            className="w-14 rounded border border-slate-300 bg-white px-1.5 py-1 font-mono"
                          />
                        </label>
                        <label className="flex items-center gap-1">
                          <span className="text-slate-600">PR/wk:</span>
                          <input
                            type="number"
                            min={0}
                            max={10}
                            value={asgn.pr_hours}
                            onChange={(e) =>
                              setAssignments((prev) => ({
                                ...prev,
                                [divObj.id]: { ...asgn, pr_hours: Number(e.target.value) },
                              }))
                            }
                            className="w-14 rounded border border-slate-300 bg-white px-1.5 py-1 font-mono"
                          />
                        </label>
                        <label className="flex items-center gap-1">
                          <span className="text-slate-600">Tut/wk:</span>
                          <input
                            type="number"
                            min={0}
                            max={6}
                            value={asgn.tut_hours}
                            onChange={(e) =>
                              setAssignments((prev) => ({
                                ...prev,
                                [divObj.id]: { ...asgn, tut_hours: Number(e.target.value) },
                              }))
                            }
                            className="w-14 rounded border border-slate-300 bg-white px-1.5 py-1 font-mono"
                          />
                        </label>
                      </>
                    )}
                  </div>
                );
              })}
            </div>
          </fieldset>

          {/* Preferred Periods & Eligible Labs */}
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <span className="font-semibold text-slate-700">Preferred Periods</span>
              <div className="mt-1 flex flex-wrap gap-1.5">
                {[1, 2, 3, 4, 5, 6].map((p) => {
                  const sel = prefPeriods.includes(p);
                  return (
                    <button
                      key={p}
                      type="button"
                      onClick={() =>
                        setPrefPeriods((prev) => (sel ? prev.filter((x) => x !== p) : [...prev, p]))
                      }
                      className={`rounded-md border px-2.5 py-1 font-mono font-semibold ${
                        sel ? "border-[#1E3A5F] bg-[#1E3A5F] text-white" : "border-slate-300 bg-white text-slate-700"
                      }`}
                    >
                      P{p}
                    </button>
                  );
                })}
              </div>
            </div>
            <div>
              <span className="font-semibold text-slate-700">Eligible Laboratories (for Practical Components)</span>
              <div className="mt-1 flex flex-wrap gap-1.5">
                {labRooms.map((r) => {
                  const sel = eligibleRooms.includes(r.id);
                  return (
                    <button
                      key={r.id}
                      type="button"
                      onClick={() =>
                        setEligibleRooms((prev) => (sel ? prev.filter((x) => x !== r.id) : [...prev, r.id]))
                      }
                      className={`rounded-md border px-2.5 py-1 font-mono font-semibold ${
                        sel ? "border-emerald-700 bg-emerald-700 text-white" : "border-slate-300 bg-white text-slate-700"
                      }`}
                    >
                      {r.code}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-4">
              <label className="flex items-center gap-2 font-semibold text-slate-700">
                <input
                  type="checkbox"
                  checked={isCompulsory}
                  onChange={(e) => setIsCompulsory(e.target.checked)}
                  className="h-4 w-4 accent-[#1E3A5F]"
                />
                Compulsory Syllabus Subject
              </label>
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Additional notes (e.g. external aptitude trainer)"
                className="w-64 rounded-lg border border-slate-300 px-2.5 py-1"
              />
            </div>

            <div className="flex items-center gap-2">
              {projectedOverflows.length > 0 && (
                <span className="font-semibold text-amber-700">
                  Warning: will exceed 30h capacity on {projectedOverflows.map((d) => d.division_name).join(", ")}
                </span>
              )}
              <button
                type="submit"
                disabled={busy}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E3A5F] px-4 py-2 font-semibold text-white hover:bg-[#152943] disabled:opacity-50"
              >
                <CheckCircle2 className="h-4 w-4" /> {editingSubjectId ? "Update Subject" : "Save Subject & Update Palette"}
              </button>
            </div>
          </div>
        </form>
      )}

      {/* Existing Catalog */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-bold text-[#1E3A5F]">Active &amp; Custom Subjects ({visibleSubjects.length})</h3>
          <label className="flex items-center gap-2 text-xs font-medium text-slate-600">
            <input
              type="checkbox"
              checked={showArchived}
              onChange={(e) => setShowArchived(e.target.checked)}
              className="h-4 w-4 accent-[#1E3A5F]"
            />
            Show Archived Subjects
          </label>
        </div>

        <div className="table-wrapper rounded-lg border border-slate-200" tabIndex={0} role="region" aria-label="Subjects catalog table">
          <table className="w-full border-separate border-spacing-0 text-left text-xs">
            <thead className="sticky top-0 bg-slate-100">
              <tr>
                {["Code / Abbr", "Name", "Year / Kind", "Section Allocations", "Labs", "Actions"].map((h) => (
                  <th key={h} scope="col" className="border-b border-slate-200 px-3 py-2 font-semibold">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visibleSubjects.map((s) => (
                <tr key={s.id} className={`hover:bg-slate-50 ${s.is_archived ? "opacity-60 bg-slate-50" : ""}`}>
                  <th scope="row" className="border-b border-slate-100 px-3 py-2 font-mono font-bold text-[#1E3A5F]">
                    <div>{s.short_name}</div>
                    <div className="text-[10px] font-normal text-slate-500">{s.code}</div>
                  </th>
                  <td className="border-b border-slate-100 px-3 py-2">
                    <div className="font-semibold text-slate-900">{s.name}</div>
                    {s.notes && <div className="text-[10px] text-slate-500 max-w-xs truncate">{s.notes}</div>}
                  </td>
                  <td className="border-b border-slate-100 px-3 py-2">
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 font-semibold text-slate-700">{s.year_level}</span>{" "}
                    <span className="rounded bg-indigo-50 px-1.5 py-0.5 font-semibold text-indigo-800">{s.subject_kind}</span>
                  </td>
                  <td className="border-b border-slate-100 px-3 py-2">
                    {s.requirements.length === 0 ? (
                      <span className="text-slate-400">No active division load</span>
                    ) : (
                      <div className="flex flex-wrap gap-1">
                        {s.requirements.map((r) => (
                          <span
                            key={r.id}
                            className={`rounded border px-1.5 py-0.5 text-[10px] ${
                              r.active ? "border-slate-200 bg-white text-slate-800" : "border-slate-200 bg-slate-100 text-slate-400"
                            }`}
                          >
                            {r.division_name} · {r.session_type.slice(0, 2)} {r.weekly_hours}h ({r.faculty_code})
                          </span>
                        ))}
                      </div>
                    )}
                  </td>
                  <td className="border-b border-slate-100 px-3 py-2 font-mono text-[11px] text-slate-600">
                    {s.eligible_labs.map((l) => l.room_code).join(", ") || "-"}
                  </td>
                  <td className="border-b border-slate-100 px-3 py-2 whitespace-nowrap">
                    {canEdit && (
                      <div className="flex gap-1">
                        <button
                          type="button"
                          onClick={() => loadForEdit(s)}
                          className="rounded border border-slate-300 bg-white px-2 py-1 text-[10px] font-semibold hover:bg-slate-50"
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleArchiveToggle(s)}
                          className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-1 text-[10px] font-semibold text-slate-700 hover:bg-slate-100"
                        >
                          {s.is_archived ? <RotateCcw className="h-3 w-3" /> : <Archive className="h-3 w-3" />}
                          {s.is_archived ? "Restore" : "Archive"}
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
