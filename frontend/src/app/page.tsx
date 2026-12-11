"use client";

import { useCallback, useEffect, useState } from "react";
import { Plus, Search } from "lucide-react";
import { apiRequest } from "@/lib/api";
import type {
  AcademicLoadItem,
  BatchGroupSummary,
  DivisionSummary,
  FacultySummary,
  RoomSummary,
  SubjectSummary,
} from "@/types/timetable";

type SetupTab = "faculty" | "subjects" | "classes" | "rooms" | "loads";

export default function SetupPage() {
  const [tab, setTab] = useState<SetupTab>("faculty");
  const [search, setSearch] = useState("");
  const [termId, setTermId] = useState<number>(1);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  const [faculty, setFaculty] = useState<FacultySummary[]>([]);
  const [subjects, setSubjects] = useState<SubjectSummary[]>([]);
  const [divisions, setDivisions] = useState<DivisionSummary[]>([]);
  const [batches, setBatches] = useState<BatchGroupSummary[]>([]);
  const [rooms, setRooms] = useState<RoomSummary[]>([]);
  const [loads, setLoads] = useState<AcademicLoadItem[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const [newFacCode, setNewFacCode] = useState("");
  const [newFacName, setNewFacName] = useState("");
  const [newSubjCode, setNewSubjCode] = useState("");
  const [newSubjName, setNewSubjName] = useState("");
  const [newSubjShort, setNewSubjShort] = useState("");
  const [newRoomCode, setNewRoomCode] = useState("");
  const [newRoomName, setNewRoomName] = useState("");
  const [newRoomType, setNewRoomType] = useState<"CLASSROOM" | "LAB">("CLASSROOM");

  const notify = (msg: string, isError = false) => {
    if (isError) {
      setError(msg);
      setMessage("");
    } else {
      setMessage(msg);
      setError("");
    }
  };

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const terms = await apiRequest<Array<{ id: number; is_active: boolean }>>("/setup/terms");
      const activeTerm = terms.find((t) => t.is_active) ?? terms[0];
      const tid = activeTerm?.id ?? 1;
      setTermId(tid);

      const [facs, subjs, divs, bts, rms, lds] = await Promise.all([
        apiRequest<FacultySummary[]>("/setup/faculty?include_external=true"),
        apiRequest<SubjectSummary[]>("/setup/subjects"),
        apiRequest<DivisionSummary[]>(`/setup/divisions?term_id=${tid}`),
        apiRequest<BatchGroupSummary[]>("/setup/batches"),
        apiRequest<RoomSummary[]>("/setup/rooms"),
        apiRequest<AcademicLoadItem[]>(`/setup/loads?term_id=${tid}`),
      ]);

      setFaculty(facs);
      setSubjects(subjs);
      setDivisions(divs);
      setBatches(bts);
      setRooms(rms);
      setLoads(lds);
      setError("");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to load setup data", true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const query = search.trim().toLowerCase();

  const handleAddFaculty = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const created = await apiRequest<FacultySummary>("/setup/faculty", {
        method: "POST",
        body: JSON.stringify({ code: newFacCode.trim(), full_name: newFacName.trim() }),
      });
      setFaculty((prev) => [...prev, created]);
      setNewFacCode("");
      setNewFacName("");
      notify("Faculty added.");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to add faculty", true);
    } finally {
      setSubmitting(false);
    }
  };

  const handleAddSubject = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const created = await apiRequest<SubjectSummary>("/setup/subjects", {
        method: "POST",
        body: JSON.stringify({
          code: newSubjCode.trim(),
          name: newSubjName.trim(),
          short_name: newSubjShort.trim(),
        }),
      });
      setSubjects((prev) => [...prev, created]);
      setNewSubjCode("");
      setNewSubjName("");
      setNewSubjShort("");
      notify("Subject added.");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to add subject", true);
    } finally {
      setSubmitting(false);
    }
  };

  const handleAddRoom = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const created = await apiRequest<RoomSummary>("/setup/rooms", {
        method: "POST",
        body: JSON.stringify({
          code: newRoomCode.trim(),
          name: newRoomName.trim(),
          room_type: newRoomType,
        }),
      });
      setRooms((prev) => [...prev, created]);
      setNewRoomCode("");
      setNewRoomName("");
      notify("Room added.");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to add room", true);
    } finally {
      setSubmitting(false);
    }
  };

  const toggleFaculty = async (fac: FacultySummary) => {
    try {
      const updated = await apiRequest<FacultySummary>(`/setup/faculty/${fac.id}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !fac.active }),
      });
      setFaculty((prev) => prev.map((item) => (item.id === fac.id ? { ...item, ...updated, active: updated.active ?? !fac.active } : item)));
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to update faculty status", true);
    }
  };

  const toggleRoom = async (room: RoomSummary) => {
    try {
      const updated = await apiRequest<RoomSummary>(`/setup/rooms/${room.id}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !room.active }),
      });
      setRooms((prev) => prev.map((item) => (item.id === room.id ? { ...item, ...updated, active: updated.active ?? !room.active } : item)));
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to update room status", true);
    }
  };

  return (
    <section className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Academic Setup</h1>
          <p className="text-sm text-slate-600">
            Manage faculty, subjects, classes, rooms, and academic loads (Term #{termId}).
          </p>
        </div>

        <div className="relative w-full sm:w-64">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="search"
            placeholder="Search..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full rounded-lg border border-slate-300 bg-white py-1.5 pl-9 pr-3 text-sm focus:border-blue-500 focus:outline-none"
          />
        </div>
      </div>

      <div className="flex flex-wrap gap-1 rounded-xl border border-slate-200 bg-white p-1.5">
        {(
          [
            ["faculty", "Faculty"],
            ["subjects", "Subjects"],
            ["classes", "Classes & Batches"],
            ["rooms", "Rooms & Labs"],
            ["loads", "Academic Loads"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
              tab === key ? "bg-blue-700 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">{error}</div>
      )}
      {message && (
        <div className="rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-800">{message}</div>
      )}

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-500">Loading setup data...</div>
      ) : null}

      {!loading && tab === "faculty" && (
        <div className="space-y-4">
          <form onSubmit={handleAddFaculty} className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-white p-3">
            <input
              placeholder="Initials (e.g. RSK)"
              value={newFacCode}
              onChange={(e) => setNewFacCode(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              required
            />
            <input
              placeholder="Full Name"
              value={newFacName}
              onChange={(e) => setNewFacName(e.target.value)}
              className="min-w-[220px] flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              required
            />
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-1 rounded-lg bg-blue-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-800 disabled:opacity-50"
            >
              <Plus className="h-4 w-4" /> Add Faculty
            </button>
          </form>

          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
                <tr>
                  <th className="px-4 py-2.5">Initials</th>
                  <th className="px-4 py-2.5">Name</th>
                  <th className="px-4 py-2.5">Type</th>
                  <th className="px-4 py-2.5">Weekly Load</th>
                  <th className="px-4 py-2.5">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {faculty
                  .filter((f) => `${f.code} ${f.full_name}`.toLowerCase().includes(query))
                  .map((f) => (
                    <tr key={f.id}>
                      <td className="px-4 py-2.5 font-semibold">{f.code}</td>
                      <td className="px-4 py-2.5">{f.full_name}</td>
                      <td className="px-4 py-2.5 text-xs text-slate-500">
                        {f.is_external ? "External" : "Department"}
                      </td>
                      <td className="px-4 py-2.5 text-xs">
                        {f.is_external ? "Excluded" : `${f.assigned_weekly_hours ?? 0}h / ${f.max_weekly_hours ?? 20}h`}
                      </td>
                      <td className="px-4 py-2.5">
                        <button
                          type="button"
                          onClick={() => void toggleFaculty(f)}
                          className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                            f.active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"
                          }`}
                        >
                          {f.active ? "Active" : "Disabled"}
                        </button>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {!loading && tab === "subjects" && (
        <div className="space-y-4">
          <form onSubmit={handleAddSubject} className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-white p-3">
            <input
              placeholder="Code (e.g. PCC-305)"
              value={newSubjCode}
              onChange={(e) => setNewSubjCode(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              required
            />
            <input
              placeholder="Subject Name"
              value={newSubjName}
              onChange={(e) => setNewSubjName(e.target.value)}
              className="min-w-[200px] flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              required
            />
            <input
              placeholder="Short (e.g. CN)"
              value={newSubjShort}
              onChange={(e) => setNewSubjShort(e.target.value)}
              className="w-28 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              required
            />
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-1 rounded-lg bg-blue-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-800 disabled:opacity-50"
            >
              <Plus className="h-4 w-4" /> Add Subject
            </button>
          </form>

          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
                <tr>
                  <th className="px-4 py-2.5">Code</th>
                  <th className="px-4 py-2.5">Short</th>
                  <th className="px-4 py-2.5">Name</th>
                  <th className="px-4 py-2.5">Kind</th>
                  <th className="px-4 py-2.5">Batch Mode</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {subjects
                  .filter((s) => `${s.code} ${s.short_name} ${s.name}`.toLowerCase().includes(query))
                  .map((s) => (
                    <tr key={s.id}>
                      <td className="px-4 py-2.5 font-mono text-xs">{s.code}</td>
                      <td className="px-4 py-2.5 font-semibold">{s.short_name}</td>
                      <td className="px-4 py-2.5">{s.name}</td>
                      <td className="px-4 py-2.5 text-xs text-slate-600">{s.subject_kind}</td>
                      <td className="px-4 py-2.5 text-xs text-slate-600">{s.batch_scheduling_mode}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {!loading && tab === "classes" && (
        <div className="grid gap-4 md:grid-cols-2">
          {divisions
            .filter((d) => d.name.toLowerCase().includes(query))
            .map((div) => (
              <div key={div.id} className="rounded-xl border border-slate-200 bg-white p-4">
                <div className="flex items-center justify-between">
                  <h2 className="font-semibold text-slate-900">{div.name}</h2>
                  <span className="text-xs text-slate-500">Home Room: {div.home_room_code || "—"}</span>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {batches
                    .filter((b) => b.division_id === div.id)
                    .map((b) => (
                      <span key={b.id} className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                        {b.name}
                      </span>
                    ))}
                </div>
              </div>
            ))}
        </div>
      )}

      {!loading && tab === "rooms" && (
        <div className="space-y-4">
          <form onSubmit={handleAddRoom} className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-white p-3">
            <input
              placeholder="Code (e.g. 335)"
              value={newRoomCode}
              onChange={(e) => setNewRoomCode(e.target.value)}
              className="w-32 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              required
            />
            <input
              placeholder="Room Name"
              value={newRoomName}
              onChange={(e) => setNewRoomName(e.target.value)}
              className="min-w-[200px] flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              required
            />
            <select
              value={newRoomType}
              onChange={(e) => setNewRoomType(e.target.value as "CLASSROOM" | "LAB")}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            >
              <option value="CLASSROOM">CLASSROOM</option>
              <option value="LAB">LAB</option>
            </select>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-1 rounded-lg bg-blue-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-800 disabled:opacity-50"
            >
              <Plus className="h-4 w-4" /> Add Room
            </button>
          </form>

          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
                <tr>
                  <th className="px-4 py-2.5">Code</th>
                  <th className="px-4 py-2.5">Name</th>
                  <th className="px-4 py-2.5">Type</th>
                  <th className="px-4 py-2.5">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rooms
                  .filter((r) => `${r.code} ${r.name} ${r.room_type}`.toLowerCase().includes(query))
                  .map((r) => (
                    <tr key={r.id}>
                      <td className="px-4 py-2.5 font-semibold">{r.code}</td>
                      <td className="px-4 py-2.5">{r.name}</td>
                      <td className="px-4 py-2.5 text-xs">{r.room_type}</td>
                      <td className="px-4 py-2.5">
                        <button
                          type="button"
                          onClick={() => void toggleRoom(r)}
                          className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                            r.active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"
                          }`}
                        >
                          {r.active ? "Active" : "Inactive"}
                        </button>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {!loading && tab === "loads" && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
              <tr>
                <th className="px-4 py-2.5">Class</th>
                <th className="px-4 py-2.5">Subject</th>
                <th className="px-4 py-2.5">Type</th>
                <th className="px-4 py-2.5">Faculty</th>
                <th className="px-4 py-2.5">Weekly Hours</th>
                <th className="px-4 py-2.5">Batches</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loads
                .filter((l) => `${l.division_name} ${l.subject_short_name} ${l.faculty_code}`.toLowerCase().includes(query))
                .map((l) => (
                  <tr key={l.id}>
                    <td className="px-4 py-2.5 font-medium">{l.division_name}</td>
                    <td className="px-4 py-2.5">{l.subject_short_name}</td>
                    <td className="px-4 py-2.5 text-xs">{l.session_type}</td>
                    <td className="px-4 py-2.5 text-xs font-medium">{l.faculty_code}</td>
                    <td className="px-4 py-2.5 text-xs">{l.weekly_hours}h (block {l.block_size}h)</td>
                    <td className="px-4 py-2.5 text-xs text-slate-500">
                      {l.group_names.length > 0 ? l.group_names.join(", ") : "Whole Class"}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}