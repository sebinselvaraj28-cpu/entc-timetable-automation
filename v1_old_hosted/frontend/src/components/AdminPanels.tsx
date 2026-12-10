"use client";

import { useState } from "react";
import { Download, FileSpreadsheet, FileText, Lock, Plus, ShieldCheck, SlidersHorizontal, Trash2, Unlock, Upload } from "lucide-react";
import { apiFetch, downloadBinary } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";
import { P7Activity, P7Config, RoomInfo, VersionProjection } from "@/types/timetable";

interface CommonProps {
  canEdit: boolean;
  onNotify: (msg: string) => void;
  onRefresh: () => Promise<void>;
}

export function LoadSheetPanel({
  rawData,
  canEdit,
  onNotify,
  onRefresh,
}: CommonProps & { rawData: any }) {
  const [preview, setPreview] = useState<any | null>(null);
  const [busy, setBusy] = useState(false);

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiFetch("/loadsheet/upload-preview", { method: "POST", body: fd });
      setPreview(res);
      onNotify(`Parsed ${res.row_count || 0} rows from ${res.filename}`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Upload parse failed");
    } finally {
      setBusy(false);
    }
  };

  const handleApplyUpload = async () => {
    if (!preview?.rows?.length) return;
    setBusy(true);
    try {
      await apiFetch("/loadsheet/upload-apply", {
        method: "POST",
        body: JSON.stringify({
          filename: preview.filename,
          rows: preview.rows,
          notes: "Imported via Web Workbench",
        }),
      });
      setPreview(null);
      await onRefresh();
      onNotify("Uploaded load-sheet rows archived immutably.");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to archive upload");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {canEdit && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-base font-bold text-[#1E3A5F]">Upload New Faculty Load Sheet (.xlsx)</h2>
              <p className="mt-0.5 text-xs text-slate-500">
                Preview detected columns, flag shared SE-A&amp;B / external rows, and store immutable raw rows before applying corrections.
              </p>
            </div>
            <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-[#1E3A5F] px-4 py-2 text-xs font-semibold text-white hover:bg-[#152943]">
              <Upload className="h-4 w-4" />
              {busy ? "Parsing..." : "Select Excel (.xlsx)"}
              <input type="file" accept=".xlsx,.xls" onChange={handleFileChange} className="hidden" />
            </label>
          </div>

          {preview && (
            <div className="mt-4 rounded-lg border border-sky-200 bg-sky-50/50 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs font-semibold text-slate-800">
                  Preview: {preview.filename} ({preview.row_count || 0} rows detected)
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setPreview(null)}
                    className="rounded border border-slate-300 bg-white px-3 py-1 text-xs font-medium"
                  >
                    Dismiss
                  </button>
                  <button
                    type="button"
                    disabled={!preview.valid || busy}
                    onClick={handleApplyUpload}
                    className="rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
                  >
                    Archive Immutable Upload
                  </button>
                </div>
              </div>
              {preview.warnings?.length > 0 && (
                <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[11px] text-amber-800">
                  {preview.warnings.slice(0, 6).map((w: string, i: number) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-[#1E3A5F]">Immutable Raw Load-Sheet Entries (Term-II)</h2>
            <p className="text-xs text-slate-500">
              Original faculty workload table ({rawData?.rows?.length || 0} rows, Teaching Load: 273, Proj/Sem: 28, Grand Total: 301). Write-once audit layer.
            </p>
          </div>
          <StatusBadge status="APPROVED" />
        </div>
        <div className="table-wrapper rounded-lg border border-slate-200" tabIndex={0} role="region" aria-label="Immutable raw load sheet">
          <table className="w-full border-separate border-spacing-0 text-left text-xs">
            <thead className="sticky top-0 bg-slate-100 text-slate-700">
              <tr>
                {["#", "Sr", "Faculty", "Code", "Raw Class", "Raw Subject", "TH", "PR", "Row Tot", "Proj/Sem", "Teach Load", "Total"].map((h) => (
                  <th key={h} className="border-b border-slate-200 px-3 py-2 font-semibold">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(rawData?.rows || []).map((r: any) => (
                <tr key={r.id} className="hover:bg-slate-50">
                  <td className="border-b border-slate-100 px-3 py-1.5 font-mono text-slate-400">{r.row_index}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5">{r.sr_no}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5 font-medium">{r.raw_faculty_name}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5 font-mono font-semibold text-[#1E3A5F]">{r.raw_faculty_code}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5">{r.raw_division_text}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5">{r.raw_subject_name}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5">{r.raw_th_hours}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5">{r.raw_pr_hours}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5 font-semibold">{r.raw_total_hours}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5">{r.raw_proj_sem_hours}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5">{r.raw_teaching_load}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5 font-semibold">{r.raw_grand_total}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export function CorrectionsPanel({
  corrections,
  marathiMode,
  canEdit,
  onNotify,
  onRefresh,
}: CommonProps & { corrections: any[]; marathiMode: string }) {
  const [busy, setBusy] = useState(false);

  const handleMarathi = async (mode: string) => {
    setBusy(true);
    try {
      await apiFetch("/loadsheet/marathi-attribution", {
        method: "POST",
        body: JSON.stringify({ mode, notes: "Updated via Corrections Workbench" }),
      });
      await onRefresh();
      onNotify(`SE-A Marathi theory lecture attribution updated (${mode}). Re-generate timetable to apply to schedule.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to update attribution");
    } finally {
      setBusy(false);
    }
  };

  const handleVerify = async (id: number, status: string) => {
    setBusy(true);
    try {
      await apiFetch(`/loadsheet/corrections/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      await onRefresh();
      onNotify(`Correction #${id} marked ${status}`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to update correction");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-purple-200 bg-purple-50/40 p-5 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-bold text-[#1E3A5F]">SE-A Marathi Theory Lecture Attribution (VMJ / PG Resolver)</h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Current setting: <strong className="font-mono text-purple-900">{marathiMode}</strong>. Keeps a single 1h whole-class lecture (never duplicated). Provisional mode blocks both VMJ and PG conservatively.
            </p>
          </div>
          {canEdit && (
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => handleMarathi("PROVISIONAL_BOTH")}
                className="rounded-md border border-purple-300 bg-white px-3 py-1.5 text-xs font-semibold text-purple-900 hover:bg-purple-100"
              >
                Keep Provisional (VMJ / PG)
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => handleMarathi("VMJ_ONLY")}
                className="rounded-md bg-[#1E3A5F] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#152943]"
              >
                Confirm Dr. V. M. Joshi (VMJ)
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => handleMarathi("PG_ONLY")}
                className="rounded-md bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800"
              >
                Confirm Mrs. P. Gajgate (PG)
              </button>
            </div>
          )}
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {corrections.map((c) => (
          <div key={c.id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <div className="flex items-start justify-between gap-2">
              <div>
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">{c.correction_type}</span>
                <h3 className="text-sm font-bold text-slate-900">{c.title}</h3>
              </div>
              <StatusBadge status={c.status} />
            </div>
            <p className="mt-2 text-xs text-slate-600">{c.description}</p>
            <div className="mt-3 space-y-1 rounded-lg bg-slate-50 p-2.5 text-[11px]">
              <div><span className="font-semibold text-slate-500">Raw:</span> {c.raw_summary}</div>
              <div><span className="font-semibold text-[#1E3A5F]">Interpreted:</span> {c.interpreted_summary}</div>
            </div>
            {canEdit && c.status !== "APPROVED" && c.correction_type !== "FACULTY_ATTRIBUTION" && (
              <div className="mt-3 flex justify-end">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => handleVerify(c.id, "APPROVED")}
                  className="inline-flex items-center gap-1 rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-800"
                >
                  <ShieldCheck className="h-3.5 w-3.5" /> Approve Correction
                </button>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export function GroupsPanel({
  groupsData,
  canEdit,
  onNotify,
  onRefresh,
}: CommonProps & { groupsData: any }) {
  const [newName, setNewName] = useState("BE-MC-G2");
  const [subjId, setSubjId] = useState<number>(0);
  const [studentCount, setStudentCount] = useState<string>("");

  const beDiv = (groupsData?.divisions || []).find((d: any) => d.name === "BE");
  const beSubjects = (groupsData?.subjects || []).filter((s: any) => s.year_level === "BE" && !s.name.includes("Project"));

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!beDiv) return;
    const targetSubj = subjId || beSubjects[0]?.id;
    try {
      await apiFetch("/groups", {
        method: "POST",
        body: JSON.stringify({
          division_id: beDiv.id,
          subject_id: targetSubj,
          name: newName.trim(),
          group_type: "OPERATIONAL_GROUP",
          student_count: studentCount ? Number(studentCount) : null,
          is_provisional: true,
          notes: "Added via BE Operational Groups Workbench",
        }),
      });
      await onRefresh();
      onNotify(`Created BE operational group ${newName}. Re-generate timetable to assign slots.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to create BE group");
    }
  };

  const handleDelete = async (id: number, name: string) => {
    try {
      await apiFetch(`/groups/${id}`, { method: "DELETE" });
      await onRefresh();
      onNotify(`Removed operational group ${name}`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Cannot remove group");
    }
  };

  return (
    <div className="space-y-6">
      {canEdit && beDiv && (
        <form onSubmit={handleCreate} className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="text-base font-bold text-[#1E3A5F]">BE Combined Division — Operational Practical Groups (Flexible)</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            BE-A and BE-B are combined into one BE division (114 total students; many in internships). Add, split, or customize per-subject operational groups cleanly here.
          </p>
          <div className="mt-4 grid gap-3 sm:grid-cols-4">
            <select
              value={subjId || beSubjects[0]?.id || 0}
              onChange={(e) => setSubjId(Number(e.target.value))}
              className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
            >
              {beSubjects.map((s: any) => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </select>
            <input
              type="text"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Group name (e.g. BE-MC-G2)"
              className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
              required
            />
            <input
              type="number"
              min={1}
              value={studentCount}
              onChange={(e) => setStudentCount(e.target.value)}
              placeholder="Student count (optional)"
              className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
            />
            <button type="submit" className="inline-flex items-center justify-center gap-1.5 rounded-md bg-[#1E3A5F] px-3 py-2 text-xs font-semibold text-white hover:bg-[#152943]">
              <Plus className="h-3.5 w-3.5" /> Add BE Operational Group
            </button>
          </div>
        </form>
      )}

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <h3 className="mb-3 text-sm font-bold text-[#1E3A5F]">All Practical Batches &amp; BE Operational Groups</h3>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {(groupsData?.groups || []).map((g: any) => (
            <div key={g.id} className="flex items-start justify-between rounded-lg border border-slate-200 bg-slate-50/50 p-3 text-xs">
              <div>
                <div className="flex items-center gap-2 font-bold text-slate-900">
                  <span>{g.division_name} · {g.name}</span>
                  {g.is_provisional && <StatusBadge status="PROVISIONAL" />}
                </div>
                <div className="mt-1 text-slate-600">
                  {g.group_type === "OPERATIONAL_GROUP" ? `Subject: ${g.subject_name}` : "Fixed Division Batch"}
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">
                  Attendance: {g.student_count !== null ? `${g.student_count} students` : "Flexible / Not specified"}
                </div>
              </div>
              {canEdit && g.group_type === "OPERATIONAL_GROUP" && (
                <button
                  type="button"
                  onClick={() => handleDelete(g.id, g.name)}
                  className="rounded p-1 text-rose-600 hover:bg-rose-50"
                  title="Delete BE group"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function RoomsPanel({
  roomsData,
  canEdit,
  onNotify,
  onRefresh,
}: CommonProps & { roomsData: { rooms: RoomInfo[]; preferences: any[] } }) {
  const [restrictRoomId, setRestrictRoomId] = useState<number>(0);
  const [restrictDay, setRestrictDay] = useState<number>(0);
  const [restrictPeriod, setRestrictPeriod] = useState<number>(1);
  const [restrictReason, setRestrictReason] = useState<string>("Configured unavailable");

  const handleAddRestriction = async (e: React.FormEvent) => {
    e.preventDefault();
    const targetRoom = roomsData.rooms.find((r) => r.id === (restrictRoomId || roomsData.rooms[0]?.id));
    if (!targetRoom) return;
    const existing = targetRoom.blocked_slots || [];
    if (existing.some((b) => b.day_of_week === restrictDay && b.period_no === restrictPeriod)) {
      onNotify(`Room ${targetRoom.code} already has that slot restricted.`);
      return;
    }
    try {
      await apiFetch(`/rooms/${targetRoom.id}/availability`, {
        method: "PUT",
        body: JSON.stringify({
          blocked_slots: [
            ...existing,
            { day_of_week: restrictDay, period_no: restrictPeriod, reason: restrictReason || "Configured unavailable" },
          ],
        }),
      });
      await onRefresh();
      onNotify(`Restricted Room ${targetRoom.code} for selected period.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to update room restriction");
    }
  };

  const handleRemoveRestriction = async (room: RoomInfo, day: number, period: number) => {
    const remaining = (room.blocked_slots || []).filter(
      (b) => !(b.day_of_week === day && b.period_no === period),
    );
    try {
      await apiFetch(`/rooms/${room.id}/availability`, {
        method: "PUT",
        body: JSON.stringify({ blocked_slots: remaining }),
      });
      await onRefresh();
      onNotify(`Removed availability restriction for Room ${room.code}.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to remove restriction");
    }
  };

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <h2 className="text-base font-bold text-[#1E3A5F]">Classrooms &amp; Laboratories (Inventory &amp; Availability)</h2>
        <p className="mt-0.5 text-xs text-slate-500">
          Both dedicated laboratories and classrooms are valid practical venues without suitability or capacity restrictions. Configure explicit period unavailability blocks only when a room is physically reserved.
        </p>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {roomsData.rooms.map((r) => (
            <div key={r.id} className="rounded-lg border border-slate-200 p-3 text-xs space-y-2">
              <div className="flex items-center justify-between font-bold text-slate-900">
                <span>Room {r.code}</span>
                <StatusBadge status={r.room_type} />
              </div>
              <div className="text-slate-600">{r.name}</div>
              {(r.blocked_slots || []).length > 0 && (
                <div className="flex flex-wrap gap-1 pt-1">
                  {(r.blocked_slots || []).map((b) => (
                    <span
                      key={`${b.day_of_week}-${b.period_no}`}
                      className="inline-flex items-center gap-1 rounded bg-rose-50 border border-rose-200 px-1.5 py-0.5 text-[10px] font-semibold text-rose-900"
                    >
                      {["MON", "TUE", "WED", "THU", "FRI"][b.day_of_week]} P{b.period_no}
                      {canEdit && (
                        <button
                          type="button"
                          onClick={() => handleRemoveRestriction(r, b.day_of_week, b.period_no)}
                          className="text-rose-700 hover:underline ml-0.5"
                          title="Remove restriction"
                        >
                          ×
                        </button>
                      )}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>

        {canEdit && roomsData.rooms.length > 0 && (
          <form onSubmit={handleAddRestriction} className="mt-4 flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
            <span className="font-bold text-[#1E3A5F]">Add Room Unavailability Restriction:</span>
            <select
              aria-label="Room to restrict"
              value={restrictRoomId || roomsData.rooms[0]?.id || 0}
              onChange={(e) => setRestrictRoomId(Number(e.target.value))}
              className="rounded border border-slate-300 bg-white px-2 py-1"
            >
              {roomsData.rooms.map((rm) => (
                <option key={rm.id} value={rm.id}>
                  Room {rm.code} ({rm.room_type})
                </option>
              ))}
            </select>
            <select
              aria-label="Restricted weekday"
              value={restrictDay}
              onChange={(e) => setRestrictDay(Number(e.target.value))}
              className="rounded border border-slate-300 bg-white px-2 py-1"
            >
              {["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"].map((dn, idx) => (
                <option key={dn} value={idx}>{dn}</option>
              ))}
            </select>
            <select
              aria-label="Restricted period"
              value={restrictPeriod}
              onChange={(e) => setRestrictPeriod(Number(e.target.value))}
              className="rounded border border-slate-300 bg-white px-2 py-1"
            >
              {[1, 2, 3, 4, 5, 6, 7].map((p) => (
                <option key={p} value={p}>P{p}</option>
              ))}
            </select>
            <input
              type="text"
              value={restrictReason}
              onChange={(e) => setRestrictReason(e.target.value)}
              placeholder="Restriction reason"
              className="rounded border border-slate-300 bg-white px-2 py-1"
            />
            <button
              type="submit"
              className="rounded bg-rose-700 px-3 py-1 font-semibold text-white hover:bg-rose-800"
            >
              Restrict Slot
            </button>
          </form>
        )}
      </div>
    </div>
  );
}

export function CommitmentsAndP7Panel({
  facultyList,
  p7List,
  p7Config,
  canEdit,
  onNotify,
  onRefresh,
  onOpenP7Manager,
}: CommonProps & {
  facultyList: any[];
  p7List: P7Activity[];
  p7Config?: P7Config | null;
  onOpenP7Manager?: (act?: P7Activity | null) => void;
}) {
  const [facId, setFacId] = useState<number>(0);
  const [title, setTitle] = useState("");
  const [ctype, setCtype] = useState("BLOCKED_SLOT");
  const [day, setDay] = useState(0);
  const [period, setPeriod] = useState(1);
  const [extHours, setExtHours] = useState(2);

  const handleAddComm = async (e: React.FormEvent) => {
    e.preventDefault();
    const targetFac = facId || facultyList[0]?.id;
    try {
      await apiFetch("/faculty/commitments", {
        method: "POST",
        body: JSON.stringify({
          faculty_id: targetFac,
          title: title || "External Commitment",
          commitment_type: ctype,
          day_of_week: ctype !== "EXTERNAL_HOURS" ? day : null,
          period_no: ctype === "BLOCKED_SLOT" ? period : null,
          weekly_hours: ctype === "EXTERNAL_HOURS" ? extHours : 0,
        }),
      });
      setTitle("");
      await onRefresh();
      onNotify("Added external faculty commitment. Re-generate to apply constraints.");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to add commitment");
    }
  };

  const handleDeleteComm = async (id: number) => {
    await apiFetch(`/faculty/commitments/${id}`, { method: "DELETE" });
    await onRefresh();
    onNotify("Removed commitment");
  };

  const handleP7Save = async (act: P7Activity, newTitle: string) => {
    const actId = act.id || act.activity_id;
    if (!actId) return;
    await apiFetch(`/settings/special-activities/${actId}`, {
      method: "PUT",
      body: JSON.stringify({ title: newTitle, notes: act.notes || "" }),
    });
    await onRefresh();
    onNotify(`Updated P7 activity for ${act.division_name} ${act.day_name}`);
  };

  return (
    <div className="space-y-6">
      {canEdit && (
        <form onSubmit={handleAddComm} className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="text-base font-bold text-[#1E3A5F]">External Faculty Commitments &amp; Blocked Periods</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Configure blocked slots, unavailable days, or weekly capacity reservations without altering E&amp;TC load-sheet totals.
          </p>
          <div className="mt-4 grid gap-3 sm:grid-cols-5">
            <select
              value={facId || facultyList[0]?.id || 0}
              onChange={(e) => setFacId(Number(e.target.value))}
              className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
            >
              {facultyList.map((f) => (
                <option key={f.id} value={f.id}>{f.code} — {f.full_name}</option>
              ))}
            </select>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Commitment title"
              className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
              required
            />
            <select
              value={ctype}
              onChange={(e) => setCtype(e.target.value)}
              className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
            >
              <option value="BLOCKED_SLOT">Blocked Period Slot</option>
              <option value="UNAVAILABLE_DAY">Unavailable Day</option>
              <option value="EXTERNAL_HOURS">Weekly Capacity Reserve</option>
            </select>
            {ctype !== "EXTERNAL_HOURS" ? (
              <div className="flex gap-1.5">
                <select value={day} onChange={(e) => setDay(Number(e.target.value))} className="w-full rounded-md border border-slate-300 px-2 py-2 text-xs">
                  {["MON", "TUE", "WED", "THU", "FRI"].map((d, i) => <option key={d} value={i}>{d}</option>)}
                </select>
                {ctype === "BLOCKED_SLOT" && (
                  <select value={period} onChange={(e) => setPeriod(Number(e.target.value))} className="w-20 rounded-md border border-slate-300 px-2 py-2 text-xs">
                    {[1, 2, 3, 4, 5, 6].map((p) => <option key={p} value={p}>P{p}</option>)}
                  </select>
                )}
              </div>
            ) : (
              <input
                type="number"
                min={1}
                max={20}
                value={extHours}
                onChange={(e) => setExtHours(Number(e.target.value))}
                className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
              />
            )}
            <button type="submit" className="rounded-md bg-[#1E3A5F] px-3 py-2 text-xs font-semibold text-white hover:bg-[#152943]">
              Add Commitment
            </button>
          </div>
        </form>
      )}

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <h3 className="mb-3 text-sm font-bold text-[#1E3A5F]">Active Faculty Commitments</h3>
        <div className="space-y-2 text-xs">
          {facultyList.flatMap((f) =>
            (f.commitments || []).map((c: any) => (
              <div key={c.id} className="flex items-center justify-between rounded-lg border border-slate-200 px-3 py-2">
                <div>
                  <span className="font-bold text-[#1E3A5F]">{f.code}</span> · {c.title}{" "}
                  <span className="text-slate-500">({c.commitment_type})</span>
                </div>
                {canEdit && (
                  <button type="button" onClick={() => handleDeleteComm(c.id)} className="text-rose-600 hover:underline">
                    Remove
                  </button>
                )}
              </div>
            )),
          )}
          {facultyList.every((f) => !f.commitments?.length) && (
            <p className="text-slate-500">No active faculty commitments configured.</p>
          )}
        </div>
      </div>

      <div className="rounded-xl border border-amber-200 bg-amber-50/40 p-5 shadow-xs">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="flex flex-wrap items-center gap-2 text-sm font-bold text-amber-950">
              <span>
                P7 ({p7Config?.time_range_12h || `${p7Config?.start_time || "15:45"}–${p7Config?.end_time || "16:30"}`},{" "}
                {p7Config?.duration_minutes ?? 45}m · {p7Config?.mode || "45m"}) — Centralized Flexible Activities
              </span>
              {p7Config?.entire_p7_locked && (
                <span className="inline-flex items-center gap-1 rounded bg-red-100 px-2 py-0.5 text-[10px] font-bold text-red-800">
                  <Lock className="h-3 w-3" /> Option A Locked
                </span>
              )}
            </h3>
            <p className="mt-0.5 text-xs text-amber-800">
              Edit P7 duration (30m / 45m / Custom), Option A global lock, Option B per-cell locks, or Option C subject/activity replacements.
            </p>
          </div>
          {onOpenP7Manager && (
            <button
              type="button"
              onClick={() => onOpenP7Manager(null)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs font-semibold text-amber-950 hover:bg-amber-100"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              Configure P7 Duration &amp; Option A Lock
            </button>
          )}
        </div>
        <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {p7List.map((act) => {
            const actKey = act.id || act.activity_id || `${act.division_id}-${act.day_of_week}`;
            const rowLocked = Boolean(p7Config?.entire_p7_locked || act.is_locked);
            return (
              <div
                key={actKey}
                className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs ${
                  rowLocked ? "border-amber-300 bg-amber-50/70" : "border-amber-200 bg-white"
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5 font-semibold text-slate-700">
                    <span>{act.division_name} · {act.day_name}</span>
                    {act.is_locked && !p7Config?.entire_p7_locked && (
                      <Lock className="h-3 w-3 text-amber-700" aria-label="P7 block locked" />
                    )}
                    {act.subject_code && (
                      <span className="rounded bg-blue-100 px-1 py-0.5 text-[9px] font-bold text-blue-800">
                        {act.subject_code}
                      </span>
                    )}
                  </div>
                  <div className="mt-1 flex items-center gap-1.5">
                    <input
                      type="text"
                      aria-label={`P7 title for ${act.division_name} ${act.day_name}`}
                      disabled={!canEdit || rowLocked}
                      defaultValue={act.title}
                      onBlur={(e) => {
                        if (e.target.value !== act.title) handleP7Save(act, e.target.value);
                      }}
                      className="w-full min-w-0 rounded border border-slate-300 px-2 py-1 text-xs disabled:bg-slate-100 disabled:text-slate-500"
                    />
                    {onOpenP7Manager && (
                      <button
                        type="button"
                        onClick={() => onOpenP7Manager(act)}
                        title="Open Option B/C P7 Block Manager"
                        className="shrink-0 rounded border border-slate-300 bg-white px-2 py-1 text-[10px] font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        {rowLocked ? <Unlock className="h-3 w-3 inline" /> : "Edit"}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export function ChangeRequestsPanel({
  requirements,
  changeRequests,
  canEdit,
  onNotify,
  onRefresh,
  onPublishedVersion,
}: CommonProps & {
  requirements: any[];
  changeRequests: any[];
  onPublishedVersion?: (versionId: number) => Promise<void>;
}) {
  const [reqId, setReqId] = useState<number>(0);
  const [hours, setHours] = useState<number>(2);
  const [reason, setReason] = useState("Mid-semester syllabus hours adjustment");
  const [mode, setMode] = useState("INCREMENTAL");
  const [busy, setBusy] = useState(false);

  const activeReqs = requirements.filter((r) => !r.is_excluded);
  const selected = activeReqs.find((r) => r.id === (reqId || activeReqs[0]?.id));

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    setBusy(true);
    try {
      const res = await apiFetch(`/timetable/requirements/${selected.id}/hours`, {
        method: "PATCH",
        body: JSON.stringify({ weekly_hours: hours, reason, reschedule_mode: mode }),
      });
      await onRefresh();
      onNotify(`Generated candidate v${res.candidate?.version?.version_number} (${res.diff?.length || 0} slot changes vs baseline). Review and Apply below.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Rescheduling failed");
    } finally {
      setBusy(false);
    }
  };

  const handleDecision = async (crId: number, action: "APPLY" | "REJECT") => {
    setBusy(true);
    try {
      const res = await apiFetch<{ id: number; status: string; published_version_id?: number | null }>(
        `/timetable/change-requests/${crId}/decision`,
        {
          method: "POST",
          body: JSON.stringify({ action }),
        },
      );
      if (action === "APPLY" && res.published_version_id && onPublishedVersion) {
        await onPublishedVersion(res.published_version_id);
      } else {
        await onRefresh();
      }
      onNotify(`Change request #${crId} ${action === "APPLY" ? "applied & published" : "rejected"}.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Decision failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {canEdit && (
        <form onSubmit={handleSubmit} className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="text-base font-bold text-[#1E3A5F]">Mid-Semester Subject Hours Revision &amp; Adaptive Rescheduling</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Increase or decrease TH/PR weekly hours and trigger incremental (minimal perturbation) rescheduling without violating hard constraints.
          </p>
          <div className="mt-4 grid gap-3 sm:grid-cols-4">
            <select
              value={selected?.id || 0}
              onChange={(e) => {
                const nextId = Number(e.target.value);
                setReqId(nextId);
                const r = activeReqs.find((x) => x.id === nextId);
                if (r) setHours(r.weekly_hours);
              }}
              className="sm:col-span-2 rounded-md border border-slate-300 px-2.5 py-2 text-xs"
            >
              {activeReqs.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.division_name} — {r.subject_name} ({r.session_type}, {r.target_group_labels}, {r.display_faculty_code}) [Now: {r.weekly_hours}h]
                </option>
              ))}
            </select>
            <input
              type="number"
              min={0}
              max={10}
              value={hours}
              onChange={(e) => setHours(Number(e.target.value))}
              className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
            />
            <select value={mode} onChange={(e) => setMode(e.target.value)} className="rounded-md border border-slate-300 px-2.5 py-2 text-xs">
              <option value="INCREMENTAL">Incremental (Minimal Perturbation)</option>
              <option value="FULL">Full Re-optimize</option>
            </select>
          </div>
          <div className="mt-3 flex flex-wrap gap-3">
            <input
              type="text"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="flex-1 rounded-md border border-slate-300 px-2.5 py-2 text-xs"
              placeholder="Reason for change"
            />
            <button
              type="submit"
              disabled={busy}
              className="rounded-md bg-[#1E3A5F] px-4 py-2 text-xs font-semibold text-white hover:bg-[#152943] disabled:opacity-50"
            >
              {busy ? "Solving Candidate..." : "Generate Candidate Schedule"}
            </button>
          </div>
        </form>
      )}

      <div className="space-y-3">
        {changeRequests.map((cr) => (
          <div key={cr.id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-bold text-slate-900">
                Change Request #{cr.id} · Requirement #{cr.requirement_id}: {cr.old_value?.weekly_hours}h → {cr.new_value?.weekly_hours}h
              </div>
              <StatusBadge status={cr.status} />
            </div>
            <p className="mt-1 text-slate-600">{cr.reason} · Changed slots: {cr.impact_summary?.moved_or_changed_sessions ?? 0} · Hard conflicts: {cr.impact_summary?.hard_conflicts ?? 0}</p>
            {cr.impact_summary?.diff?.length > 0 && (
              <div className="mt-2 rounded bg-slate-50 p-2 text-[11px]">
                {cr.impact_summary.diff.slice(0, 6).map((d: any, idx: number) => (
                  <div key={idx}>
                    <strong>{d.change_type}</strong> {d.division_name} {d.subject_name}: {d.from_slot || "NEW"} → {d.to_slot || "REMOVED"}
                  </div>
                ))}
              </div>
            )}
            {canEdit && cr.status === "GENERATED" && (
              <div className="mt-3 flex gap-2">
                <button
                  type="button"
                  onClick={() => handleDecision(cr.id, "APPLY")}
                  className="rounded bg-emerald-700 px-3 py-1 font-semibold text-white hover:bg-emerald-800"
                >
                  Apply &amp; Publish Candidate
                </button>
                <button
                  type="button"
                  onClick={() => handleDecision(cr.id, "REJECT")}
                  className="rounded border border-slate-300 px-3 py-1 font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Reject
                </button>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export function ExportsAndAuditPanel({
  projection,
  auditLogs,
  backups,
  canEdit,
  onNotify,
  onRefresh,
}: CommonProps & { projection: VersionProjection | null; auditLogs: any[]; backups: string[] }) {
  const handleBackup = async () => {
    try {
      const res = await apiFetch("/settings/backup", { method: "POST" });
      await onRefresh();
      onNotify(`Created SQLite backup ${res.filename} (${Math.round(res.size_bytes / 1024)} KB)`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Backup failed");
    }
  };

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <h2 className="text-base font-bold text-[#1E3A5F]">Institutional Exports &amp; Database Backup</h2>
        <p className="mt-0.5 text-xs text-slate-500">
          Every Excel sheet and PDF page is generated strictly from the active Master Timetable version ({projection?.version.name || "None"}).
        </p>
        <div className="mt-4 flex flex-wrap gap-3">
          <button
            type="button"
            disabled={!projection}
            onClick={() =>
              projection &&
              downloadBinary(
                `/timetable/versions/${projection.version.id}/export/master`,
                "ENTC_Master_Timetable.xlsx",
              )
            }
            className="inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-40"
          >
            <FileSpreadsheet className="h-4 w-4" /> Download Master Timetable (.xlsx)
          </button>
          <button
            type="button"
            disabled={!projection}
            onClick={() =>
              projection &&
              downloadBinary(
                `/timetable/versions/${projection.version.id}/export/pdf`,
                `ENTC_Term2_Master_v${projection.version.version_number}.pdf`,
              )
            }
            className="inline-flex items-center gap-2 rounded-lg bg-[#1E3A5F] px-4 py-2 text-xs font-semibold text-white hover:bg-[#152943] disabled:opacity-40"
          >
            <FileText className="h-4 w-4" /> Download Landscape PDF (.pdf)
          </button>
          {canEdit && (
            <button
              type="button"
              onClick={handleBackup}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-4 w-4" /> Create SQLite Backup
            </button>
          )}
        </div>
        {backups.length > 0 && (
          <div className="mt-3 text-[11px] text-slate-500">
            Recent backups: {backups.slice(0, 5).join(", ")}
          </div>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <h3 className="mb-3 text-sm font-bold text-[#1E3A5F]">Immutable Audit Trail</h3>
        <div className="table-wrapper rounded-lg border border-slate-200" tabIndex={0} role="region" aria-label="Audit trail">
          <table className="w-full border-separate border-spacing-0 text-left text-xs">
            <thead className="sticky top-0 bg-slate-100">
              <tr>
                <th className="border-b border-slate-200 px-3 py-2">Time</th>
                <th className="border-b border-slate-200 px-3 py-2">Actor</th>
                <th className="border-b border-slate-200 px-3 py-2">Action</th>
                <th className="border-b border-slate-200 px-3 py-2">Entity</th>
                <th className="border-b border-slate-200 px-3 py-2">Details</th>
              </tr>
            </thead>
            <tbody>
              {auditLogs.map((l) => (
                <tr key={l.id} className="hover:bg-slate-50">
                  <td className="border-b border-slate-100 px-3 py-1.5 font-mono text-[11px] text-slate-500">{l.created_at?.slice(0, 19)}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5 font-semibold">{l.actor_username} ({l.actor_role})</td>
                  <td className="border-b border-slate-100 px-3 py-1.5 font-mono text-[#1E3A5F]">{l.action}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5">{l.entity_type} #{l.entity_id}</td>
                  <td className="border-b border-slate-100 px-3 py-1.5 text-slate-500">{JSON.stringify(l.details)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
