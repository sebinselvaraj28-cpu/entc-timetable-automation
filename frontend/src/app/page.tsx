"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, RefreshCw } from "lucide-react";
import { apiRequest } from "@/lib/api";
import { TimetableGrid } from "@/components/timetable/TimetableGrid";
import { SessionEditModal } from "@/components/modals/SessionEditModal";
import { UtilizationHeatmap, type RoomHeatmapItem } from "@/components/heatmaps/UtilizationHeatmap";
import type {
  BreakBandConfig,
  DivisionSummary,
  FacultySummary,
  PeriodSlotConfig,
  RoomSummary,
  ScheduledSessionItem,
  TimetableVersionSummary,
} from "@/types/timetable";

type ViewMode = "master" | "class" | "faculty" | "classroom" | "lab";

interface SettingsData {
  days: string[];
  periods: PeriodSlotConfig[];
  breaks: BreakBandConfig[];
  lab_target_utilization_pct: number;
}

interface ValidationData {
  hard_conflicts: Array<{ code: string; message: string }>;
  soft_warnings: Array<{ code: string; message: string }>;
  is_valid: boolean;
}

export default function TimetablePage() {
  const [versions, setVersions] = useState<TimetableVersionSummary[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState<number | null>(null);
  const [viewMode, setViewMode] = useState<ViewMode>("master");
  const [divisions, setDivisions] = useState<DivisionSummary[]>([]);
  const [selectedDivisionId, setSelectedDivisionId] = useState<number | null>(null);
  const [faculty, setFaculty] = useState<FacultySummary[]>([]);
  const [selectedFacultyId, setSelectedFacultyId] = useState<number | null>(null);
  const [rooms, setRooms] = useState<RoomSummary[]>([]);
  const [sessions, setSessions] = useState<ScheduledSessionItem[]>([]);
  const [validation, setValidation] = useState<ValidationData | null>(null);
  const [classroomHeatmap, setClassroomHeatmap] = useState<RoomHeatmapItem[]>([]);
  const [labHeatmap, setLabHeatmap] = useState<RoomHeatmapItem[]>([]);
  const [settings, setSettings] = useState<SettingsData>({
    days: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
    periods: [],
    breaks: [],
    lab_target_utilization_pct: 50,
  });
  const [editingSession, setEditingSession] = useState<ScheduledSessionItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<string>("");

  const loadMetadata = useCallback(async () => {
    const [vers, divs, facs, rms, cfg] = await Promise.all([
      apiRequest<TimetableVersionSummary[]>("/timetable/versions"),
      apiRequest<DivisionSummary[]>("/setup/divisions"),
      apiRequest<FacultySummary[]>("/setup/faculty?include_external=true"),
      apiRequest<RoomSummary[]>("/setup/rooms"),
      apiRequest<SettingsData>("/setup/settings"),
    ]);
    setVersions(vers);
    setDivisions(divs);
    setFaculty(facs);
    setRooms(rms);
    setSettings(cfg);
    if (divs.length > 0 && selectedDivisionId === null) setSelectedDivisionId(divs[0].id);
    const deptFaculty = facs.filter((f) => !f.is_external);
    if (deptFaculty.length > 0 && selectedFacultyId === null) setSelectedFacultyId(deptFaculty[0].id);
    if (vers.length > 0 && selectedVersionId === null) {
      const pub = vers.find((v) => v.status === "PUBLISHED");
      setSelectedVersionId((pub ?? vers[0]).id);
    }
  }, [selectedDivisionId, selectedFacultyId, selectedVersionId]);

  const loadVersionData = useCallback(async (vid: number) => {
    const [sess, val] = await Promise.all([
      apiRequest<ScheduledSessionItem[]>(`/timetable/versions/${vid}/sessions`),
      apiRequest<ValidationData>(`/timetable/versions/${vid}/validate`),
    ]);
    setSessions(sess);
    setValidation(val);
    setClassroomHeatmap([]);
    setLabHeatmap([]);
  }, []);

  useEffect(() => {
    if (selectedVersionId === null) return;
    if (viewMode === "classroom" && classroomHeatmap.length === 0) {
      apiRequest<RoomHeatmapItem[]>(`/timetable/versions/${selectedVersionId}/heatmaps/classrooms`)
        .then(setClassroomHeatmap)
        .catch((err) => setToast(err instanceof Error ? err.message : "Failed to load classroom heatmap"));
    } else if (viewMode === "lab" && labHeatmap.length === 0) {
      apiRequest<RoomHeatmapItem[]>(`/timetable/versions/${selectedVersionId}/heatmaps/labs`)
        .then(setLabHeatmap)
        .catch((err) => setToast(err instanceof Error ? err.message : "Failed to load lab heatmap"));
    }
  }, [viewMode, selectedVersionId, classroomHeatmap.length, labHeatmap.length]);

  useEffect(() => {
    setLoading(true);
    loadMetadata()
      .catch((err) => setToast(err instanceof Error ? err.message : "Failed to load data"))
      .finally(() => setLoading(false));
  }, [loadMetadata]);

  useEffect(() => {
    if (selectedVersionId !== null) {
      loadVersionData(selectedVersionId).catch((err) =>
        setToast(err instanceof Error ? err.message : "Failed to load timetable")
      );
    }
  }, [selectedVersionId, loadVersionData]);

  const selectedVersion = versions.find((v) => v.id === selectedVersionId) ?? null;
  const isEditable = selectedVersion ? selectedVersion.status !== "PUBLISHED" && selectedVersion.status !== "ARCHIVED" : false;

  // Exclude external NONE faculty from departmental Faculty selector
  const departmentFaculty = useMemo(() => faculty.filter((f) => !f.is_external && f.active), [faculty]);

  const filteredSessions = useMemo(() => {
    if (viewMode === "class" && selectedDivisionId !== null) {
      return sessions.filter((s) => s.division_id === selectedDivisionId);
    }
    if (viewMode === "faculty" && selectedFacultyId !== null) {
      return sessions.filter((s) => s.faculty_id === selectedFacultyId);
    }
    return sessions;
  }, [sessions, viewMode, selectedDivisionId, selectedFacultyId]);

  const handleSaveSession = async (
    sessionId: number,
    updates: { day_of_week: number; start_period: number; faculty_id: number | null; room_id: number | null; is_locked: boolean }
  ) => {
    if (!selectedVersionId) return;
    await apiRequest(`/timetable/versions/${selectedVersionId}/sessions/${sessionId}`, {
      method: "PATCH",
      body: JSON.stringify(updates),
    });
    await loadVersionData(selectedVersionId);
    setToast("Session updated.");
  };

  const handleDropSession = async (session: ScheduledSessionItem, day: number, period: number) => {
    if (!selectedVersionId || !isEditable || session.is_locked) return;
    try {
      await apiRequest(`/timetable/versions/${selectedVersionId}/sessions/${session.id}`, {
        method: "PATCH",
        body: JSON.stringify({ day_of_week: day, start_period: period }),
      });
      await loadVersionData(selectedVersionId);
      setToast("Session moved.");
    } catch (err) {
      setToast(err instanceof Error ? err.message : "Failed to move session");
    }
  };

  const handleSplitSession = async (sessionId: number) => {
    if (!selectedVersionId) return;
    await apiRequest(`/timetable/versions/${selectedVersionId}/sessions/${sessionId}/split`, { method: "POST" });
    await loadVersionData(selectedVersionId);
    setToast("Practical block split into 1+1.");
  };

  const handleDeleteSession = async (sessionId: number) => {
    if (!selectedVersionId) return;
    await apiRequest(`/timetable/versions/${selectedVersionId}/sessions/${sessionId}`, { method: "DELETE" });
    await loadVersionData(selectedVersionId);
    setToast("Session removed.");
  };

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-10 w-64 animate-pulse rounded-lg bg-slate-200" />
        <div className="h-80 animate-pulse rounded-xl bg-slate-200" />
      </div>
    );
  }

  return (
    <section className="space-y-5">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Weekly Timetable</h1>
          <p className="text-sm text-slate-600">
            Interactive Master, Class, Faculty, Classroom, and Laboratory views.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Timetable version"
            value={selectedVersionId ?? ""}
            onChange={(e) => setSelectedVersionId(e.target.value ? Number(e.target.value) : null)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-800"
          >
            {versions.length === 0 && <option value="">No versions yet</option>}
            {versions.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name} ({v.status})
              </option>
            ))}
          </select>

          {selectedVersionId && (
            <button
              onClick={() => loadVersionData(selectedVersionId)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          )}
        </div>
      </div>

      {/* View mode selector */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-2 shadow-xs">
        <div className="flex flex-wrap gap-1">
          {(
            [
              ["master", "Master"],
              ["class", "Class"],
              ["faculty", "Faculty"],
              ["classroom", "Classroom"],
              ["lab", "Laboratory"],
            ] as const
          ).map(([mode, label]) => (
            <button
              key={mode}
              onClick={() => setViewMode(mode)}
              className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                viewMode === mode ? "bg-blue-700 text-white" : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {viewMode === "class" && (
          <select
            aria-label="Select class"
            value={selectedDivisionId ?? ""}
            onChange={(e) => setSelectedDivisionId(Number(e.target.value))}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
          >
            {divisions.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        )}

        {viewMode === "faculty" && (
          <select
            aria-label="Select faculty"
            value={selectedFacultyId ?? ""}
            onChange={(e) => setSelectedFacultyId(Number(e.target.value))}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
          >
            {departmentFaculty.map((f) => (
              <option key={f.id} value={f.id}>
                {f.code} — {f.full_name}
              </option>
            ))}
          </select>
        )}
      </div>

      {toast && (
        <div className="flex items-center justify-between rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-800">
          <span>{toast}</span>
          <button onClick={() => setToast("")} className="font-semibold">
            Dismiss
          </button>
        </div>
      )}

      {/* Validation summary */}
      {validation && selectedVersionId && (
        <div
          className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-4 py-2.5 text-xs ${
            validation.is_valid
              ? "border-emerald-200 bg-emerald-50/70 text-emerald-800"
              : "border-red-200 bg-red-50/70 text-red-800"
          }`}
        >
          <div className="flex items-center gap-2 font-medium">
            {validation.is_valid ? (
              <>
                <CheckCircle2 className="h-4 w-4" />
                <span>0 Hard Conflicts</span>
              </>
            ) : (
              <>
                <AlertTriangle className="h-4 w-4" />
                <span>{validation.hard_conflicts.length} Hard Conflict(s) Detected</span>
              </>
            )}
            {validation.soft_warnings.length > 0 && (
              <span className="text-amber-700">· {validation.soft_warnings.length} Soft Warning(s)</span>
            )}
          </div>
          {!isEditable && selectedVersion && (
            <span className="font-medium text-slate-600">
              {selectedVersion.status} version is read-only. Create or restore a Draft in Generate to edit.
            </span>
          )}
        </div>
      )}

      {!selectedVersionId ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
          No timetable version exists yet. Go to <strong>Generate</strong> to run automatic scheduling or start a blank timetable.
        </div>
      ) : viewMode === "classroom" ? (
        <UtilizationHeatmap
          title="Classroom Utilization Heatmap"
          subtitle="Tracks classroom occupancy for both lectures and classroom-hosted practicals."
          items={classroomHeatmap}
          days={settings.days}
          targetPct={settings.lab_target_utilization_pct}
        />
      ) : viewMode === "lab" ? (
        <UtilizationHeatmap
          title="Laboratory Utilization Heatmap"
          subtitle="Tracks dedicated laboratory utilization independently from classrooms."
          items={labHeatmap}
          days={settings.days}
          targetPct={settings.lab_target_utilization_pct}
        />
      ) : (
        <TimetableGrid
          days={settings.days}
          periods={settings.periods}
          breaks={settings.breaks}
          sessions={filteredSessions}
          editable={isEditable}
          onSelectSession={(s) => setEditingSession(s)}
          onDropSession={handleDropSession}
        />
      )}

      {editingSession && (
        <SessionEditModal
          session={editingSession}
          days={settings.days}
          periods={settings.periods}
          faculty={faculty}
          rooms={rooms.filter((r) => r.active)}
          editable={isEditable}
          onClose={() => setEditingSession(null)}
          onSave={handleSaveSession}
          onSplit={handleSplitSession}
          onDelete={handleDeleteSession}
        />
      )}
    </section>
  );
}
