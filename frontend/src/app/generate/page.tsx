"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, FilePlus2, RotateCcw, Sparkles } from "lucide-react";
import { apiRequest } from "@/lib/api";
import type {
  BatchGroupSummary,
  DivisionSummary,
  FacultySummary,
  RoomSummary,
  SubjectSummary,
  TimetableVersionSummary,
} from "@/types/timetable";

export default function GeneratePage() {
  const [termId, setTermId] = useState<number>(1);
  const [versions, setVersions] = useState<TimetableVersionSummary[]>([]);
  const [divisions, setDivisions] = useState<DivisionSummary[]>([]);
  const [subjects, setSubjects] = useState<SubjectSummary[]>([]);
  const [faculty, setFaculty] = useState<FacultySummary[]>([]);
  const [rooms, setRooms] = useState<RoomSummary[]>([]);
  const [batches, setBatches] = useState<BatchGroupSummary[]>([]);

  const [autoName, setAutoName] = useState("Auto Timetable Draft");
  const [blankName, setBlankName] = useState("Manual Blank Timetable");
  const [generating, setGenerating] = useState(false);
  const [genSummary, setGenSummary] = useState<string>("");
  const [activeBlankId, setActiveBlankId] = useState<number | null>(null);

  // Manual blank session builder form
  const [mDivId, setMDivId] = useState<number>(0);
  const [mSubjId, setMSubjId] = useState<number>(0);
  const [mFacId, setMFacId] = useState<number>(0);
  const [mRoomId, setMRoomId] = useState<number>(0);
  const [mBatchId, setMBatchId] = useState<string>("");
  const [mDay, setMDay] = useState<number>(0);
  const [mPeriod, setMPeriod] = useState<number>(1);
  const [mDuration, setMDuration] = useState<number>(1);
  const [mType, setMType] = useState<"THEORY" | "PRACTICAL">("THEORY");

  const loadAll = useCallback(async () => {
    const terms = await apiRequest<Array<{ id: number; is_active: boolean }>>("/setup/terms");
    const tid = (terms.find((t) => t.is_active) ?? terms[0])?.id ?? 1;
    setTermId(tid);

    const [vers, divs, subjs, facs, rms, bts] = await Promise.all([
      apiRequest<TimetableVersionSummary[]>(`/timetable/versions?term_id=${tid}`),
      apiRequest<DivisionSummary[]>(`/setup/divisions?term_id=${tid}`),
      apiRequest<SubjectSummary[]>("/setup/subjects"),
      apiRequest<FacultySummary[]>("/setup/faculty?include_external=true"),
      apiRequest<RoomSummary[]>("/setup/rooms"),
      apiRequest<BatchGroupSummary[]>("/setup/batches"),
    ]);
    setVersions(vers);
    setDivisions(divs);
    setSubjects(subjs);
    setFaculty(facs);
    setRooms(rms.filter((r) => r.active));
    setBatches(bts);
    if (divs[0] && mDivId === 0) setMDivId(divs[0].id);
    if (subjs[0] && mSubjId === 0) setMSubjId(subjs[0].id);
    if (facs[0] && mFacId === 0) setMFacId(facs[0].id);
    if (rms[0] && mRoomId === 0) setMRoomId(rms[0].id);
  }, [mDivId, mFacId, mRoomId, mSubjId]);

  useEffect(() => {
    loadAll().catch((err) => setGenSummary(err instanceof Error ? err.message : "Failed to load data"));
  }, [loadAll]);

  const handleAutoGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    setGenerating(true);
    setGenSummary("");
    try {
      const res = await apiRequest<{
        version: TimetableVersionSummary;
        stats: { feasible: boolean; status_label: string; solve_time_ms: number; scheduled_count: number; unscheduled_count: number };
      }>("/timetable/generate", {
        method: "POST",
        body: JSON.stringify({ term_id: termId, name: autoName, max_time_seconds: 20 }),
      });
      setGenSummary(
        `Created "${res.version.name}" (${res.stats.status_label}) in ${res.stats.solve_time_ms}ms — ${res.stats.scheduled_count} sessions scheduled, ${res.stats.unscheduled_count} unscheduled.`
      );
      await loadAll();
    } catch (err) {
      setGenSummary(err instanceof Error ? err.message : "Generation failed");
    } finally {
      setGenerating(false);
    }
  };

  const handleCreateBlank = async (e: React.FormEvent) => {
    e.preventDefault();
    const ver = await apiRequest<TimetableVersionSummary>("/timetable/versions/blank", {
      method: "POST",
      body: JSON.stringify({ term_id: termId, name: blankName }),
    });
    setActiveBlankId(ver.id);
    setGenSummary(`Created blank timetable "${ver.name}" with 0 sessions.`);
    await loadAll();
  };

  const handleAddManualSession = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeBlankId) return;
    await apiRequest(`/timetable/versions/${activeBlankId}/sessions`, {
      method: "POST",
      body: JSON.stringify({
        division_id: mDivId,
        subject_id: mSubjId,
        faculty_id: mFacId || null,
        room_id: mRoomId || null,
        practical_group_id: mBatchId ? Number(mBatchId) : null,
        day_of_week: mDay,
        start_period: mPeriod,
        duration_periods: mDuration,
        session_type: mType,
      }),
    });
    setGenSummary(`Added manual session to version #${activeBlankId}.`);
    await loadAll();
  };

  const handleStatusChange = async (vid: number, status: string) => {
    const confirmPublish = status === "PUBLISHED" ? window.confirm("Publish this timetable version? Previous published version will be archived.") : false;
    if (status === "PUBLISHED" && !confirmPublish) return;
    await apiRequest(`/timetable/versions/${vid}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status, confirm_publish: confirmPublish }),
    });
    await loadAll();
  };

  const handleRestore = async (vid: number) => {
    const restored = await apiRequest<TimetableVersionSummary>(`/timetable/versions/${vid}/restore`, { method: "POST" });
    setGenSummary(`Restored as new Draft "${restored.name}".`);
    await loadAll();
  };

  return (
    <section className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Generate &amp; Version Lifecycle</h1>
        <p className="text-sm text-slate-600">
          Run the CP-SAT solver, build a timetable from scratch, and manage Draft / Review / Published versions.
        </p>
      </div>

      {genSummary && (
        <div className="flex items-center gap-2 rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-900">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-blue-700" />
          <span>{genSummary}</span>
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        {/* Auto Generation */}
        <form onSubmit={handleAutoGenerate} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex items-center gap-2 font-semibold text-slate-900">
            <Sparkles className="h-4 w-4 text-blue-700" />
            <h2>Automatic Generation (CP-SAT)</h2>
          </div>
          <p className="text-xs text-slate-500">
            Enforces max 2 practicals/day, min 3 lecture-only mornings, zero clashes, and external NONE faculty exclusion.
          </p>
          <input
            value={autoName}
            onChange={(e) => setAutoName(e.target.value)}
            placeholder="Draft version name"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            required
          />
          <button
            type="submit"
            disabled={generating}
            className="w-full rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800 disabled:opacity-60"
          >
            {generating ? "Solving Timetable..." : "Generate Draft Timetable"}
          </button>
        </form>

        {/* Blank Manual Builder */}
        <form onSubmit={handleCreateBlank} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex items-center gap-2 font-semibold text-slate-900">
            <FilePlus2 className="h-4 w-4 text-indigo-700" />
            <h2>Build from Scratch (Blank)</h2>
          </div>
          <p className="text-xs text-slate-500">
            Starts with an entirely blank timetable (0 sessions) so you can place each session manually.
          </p>
          <input
            value={blankName}
            onChange={(e) => setBlankName(e.target.value)}
            placeholder="Blank version name"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            required
          />
          <button
            type="submit"
            className="w-full rounded-lg border border-indigo-200 bg-indigo-50 px-4 py-2 text-sm font-medium text-indigo-800 hover:bg-indigo-100"
          >
            Create Blank Timetable
          </button>
        </form>
      </div>

      {activeBlankId && (
        <form onSubmit={handleAddManualSession} className="space-y-3 rounded-xl border border-indigo-200 bg-white p-5 shadow-xs">
          <h3 className="text-sm font-semibold text-slate-900">Manual Session Placement (Version #{activeBlankId})</h3>
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4">
            <select value={mDivId} onChange={(e) => setMDivId(Number(e.target.value))} className="rounded-lg border border-slate-300 px-2.5 py-2 text-sm">
              {divisions.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </select>
            <select value={mSubjId} onChange={(e) => setMSubjId(Number(e.target.value))} className="rounded-lg border border-slate-300 px-2.5 py-2 text-sm">
              {subjects.map((s) => <option key={s.id} value={s.id}>{s.short_name} — {s.name}</option>)}
            </select>
            <select value={mFacId} onChange={(e) => setMFacId(Number(e.target.value))} className="rounded-lg border border-slate-300 px-2.5 py-2 text-sm">
              {faculty.map((f) => <option key={f.id} value={f.id}>{f.code} — {f.full_name}</option>)}
            </select>
            <select value={mRoomId} onChange={(e) => setMRoomId(Number(e.target.value))} className="rounded-lg border border-slate-300 px-2.5 py-2 text-sm">
              {rooms.map((r) => <option key={r.id} value={r.id}>{r.code} ({r.room_type})</option>)}
            </select>
            <select value={mDay} onChange={(e) => setMDay(Number(e.target.value))} className="rounded-lg border border-slate-300 px-2.5 py-2 text-sm">
              {["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"].map((d, i) => <option key={d} value={i}>{d}</option>)}
            </select>
            <select value={mPeriod} onChange={(e) => setMPeriod(Number(e.target.value))} className="rounded-lg border border-slate-300 px-2.5 py-2 text-sm">
              {[1, 2, 3, 4, 5, 6, 7].map((p) => <option key={p} value={p}>Period P{p}</option>)}
            </select>
            <select value={mType} onChange={(e) => setMType(e.target.value as "THEORY" | "PRACTICAL")} className="rounded-lg border border-slate-300 px-2.5 py-2 text-sm">
              <option value="THEORY">THEORY</option>
              <option value="PRACTICAL">PRACTICAL</option>
            </select>
            <select value={mBatchId} onChange={(e) => setMBatchId(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-2 text-sm">
              <option value="">Whole Class</option>
              {batches.filter((b) => b.division_id === mDivId).map((b) => <option key={b.id} value={b.id}>Batch {b.name}</option>)}
            </select>
            <select value={mDuration} onChange={(e) => setMDuration(Number(e.target.value))} className="rounded-lg border border-slate-300 px-2.5 py-2 text-sm">
              <option value={1}>1 Hour</option>
              <option value={2}>2 Hours</option>
            </select>
            <button type="submit" className="rounded-lg bg-indigo-700 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-800">
              Save Session
            </button>
          </div>
        </form>
      )}

      {/* Version Lifecycle Table */}
      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-xs">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
            <tr>
              <th className="px-4 py-2.5">Version</th>
              <th className="px-4 py-2.5">Status</th>
              <th className="px-4 py-2.5">Sessions</th>
              <th className="px-4 py-2.5">Created</th>
              <th className="px-4 py-2.5">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {versions.map((v) => (
              <tr key={v.id}>
                <td className="px-4 py-2.5 font-medium text-slate-900">
                  {v.name} {v.is_blank && <span className="ml-1 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">BLANK</span>}
                </td>
                <td className="px-4 py-2.5">
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                      v.status === "PUBLISHED"
                        ? "bg-emerald-50 text-emerald-700"
                        : v.status === "READY_FOR_REVIEW"
                        ? "bg-amber-50 text-amber-800"
                        : v.status === "ARCHIVED"
                        ? "bg-slate-100 text-slate-600"
                        : "bg-blue-50 text-blue-700"
                    }`}
                  >
                    {v.status}
                  </span>
                </td>
                <td className="px-4 py-2.5 text-xs text-slate-600">{v.session_count}</td>
                <td className="px-4 py-2.5 text-xs text-slate-500">{new Date(v.created_at).toLocaleDateString()}</td>
                <td className="px-4 py-2.5">
                  <div className="flex flex-wrap gap-1.5">
                    {v.status === "DRAFT" && (
                      <button
                        onClick={() => handleStatusChange(v.id, "READY_FOR_REVIEW")}
                        className="rounded-md border border-slate-300 px-2 py-1 text-xs font-medium hover:bg-slate-50"
                      >
                        Mark Ready
                      </button>
                    )}
                    {(v.status === "DRAFT" || v.status === "READY_FOR_REVIEW") && (
                      <button
                        onClick={() => handleStatusChange(v.id, "PUBLISHED")}
                        className="rounded-md bg-emerald-700 px-2 py-1 text-xs font-medium text-white hover:bg-emerald-800"
                      >
                        Publish
                      </button>
                    )}
                    {v.status === "ARCHIVED" && (
                      <button
                        onClick={() => handleRestore(v.id)}
                        className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium hover:bg-slate-50"
                      >
                        <RotateCcw className="h-3 w-3" /> Restore Draft
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
