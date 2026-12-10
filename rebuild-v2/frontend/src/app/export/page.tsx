"use client";

import { useEffect, useState } from "react";
import { Download, FileSpreadsheet } from "lucide-react";
import { apiRequest, downloadFile } from "@/lib/api";
import type { DivisionSummary, FacultySummary, RoomSummary, TimetableVersionSummary } from "@/types/timetable";

export default function ExportPage() {
  const [versions, setVersions] = useState<TimetableVersionSummary[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState<number | null>(null);
  const [divisions, setDivisions] = useState<DivisionSummary[]>([]);
  const [selectedDivisionId, setSelectedDivisionId] = useState<number | null>(null);
  const [labs, setLabs] = useState<RoomSummary[]>([]);
  const [selectedLabId, setSelectedLabId] = useState<number | null>(null);
  const [faculty, setFaculty] = useState<FacultySummary[]>([]);
  const [selectedFacultyId, setSelectedFacultyId] = useState<number | null>(null);

  // Optional footer checkboxes
  const [includeSubjectLegend, setIncludeSubjectLegend] = useState(true);
  const [includeFacultyLegend, setIncludeFacultyLegend] = useState(true);
  const [includeSignatureSection, setIncludeSignatureSection] = useState(false);
  const [includeFacultySummary, setIncludeFacultySummary] = useState(false);
  const [status, setStatus] = useState("");

  useEffect(() => {
    Promise.all([
      apiRequest<TimetableVersionSummary[]>("/timetable/versions"),
      apiRequest<DivisionSummary[]>("/setup/divisions"),
      apiRequest<RoomSummary[]>("/setup/rooms?room_type=LAB"),
      apiRequest<FacultySummary[]>("/setup/faculty?include_external=false"),
    ])
      .then(([vers, divs, rms, facs]) => {
        setVersions(vers);
        setDivisions(divs);
        setLabs(rms.filter((r) => r.active));
        setFaculty(facs.filter((f) => !f.is_external && f.active));
        const pub = vers.find((v) => v.status === "PUBLISHED") ?? vers[0];
        if (pub) setSelectedVersionId(pub.id);
        if (divs[0]) setSelectedDivisionId(divs[0].id);
        if (rms[0]) setSelectedLabId(rms[0].id);
        if (facs[0]) setSelectedFacultyId(facs[0].id);
      })
      .catch((err) => setStatus(err instanceof Error ? err.message : "Failed to load export metadata"));
  }, []);

  const footerQuery = () =>
    `include_subject_legend=${includeSubjectLegend}&include_faculty_legend=${includeFacultyLegend}&include_signature_section=${includeSignatureSection}&include_faculty_summary=${includeFacultySummary}`;

  const runDownload = async (path: string, filename: string) => {
    setStatus("");
    try {
      await downloadFile(path, filename);
      setStatus(`Downloaded ${filename}`);
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "Export failed");
    }
  };

  return (
    <section className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Export Centre</h1>
          <p className="text-sm text-slate-600">
            Official Black &amp; White Times New Roman landscape Excel workbooks separated by category.
          </p>
        </div>

        <select
          aria-label="Select version to export"
          value={selectedVersionId ?? ""}
          onChange={(e) => setSelectedVersionId(Number(e.target.value))}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium"
        >
          {versions.length === 0 && <option value="">No versions available</option>}
          {versions.map((v) => (
            <option key={v.id} value={v.id}>
              {v.name} ({v.status})
            </option>
          ))}
        </select>
      </div>

      {/* Footer Checkboxes */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <h2 className="mb-3 text-sm font-semibold text-slate-900">Optional Footer Sections</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={includeSubjectLegend}
              onChange={(e) => setIncludeSubjectLegend(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300"
            />
            Subject-Code Legend
          </label>
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={includeFacultyLegend}
              onChange={(e) => setIncludeFacultyLegend(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300"
            />
            Faculty-Code Legend
          </label>
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={includeSignatureSection}
              onChange={(e) => setIncludeSignatureSection(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300"
            />
            Signature Section
          </label>
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={includeFacultySummary}
              onChange={(e) => setIncludeFacultySummary(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300"
            />
            Faculty Workload Summary
          </label>
        </div>
      </div>

      {status && (
        <div className="rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-800">{status}</div>
      )}

      {/* 3 Separate Export Categories */}
      <div className="grid gap-4 md:grid-cols-3">
        {/* 1. Master & Class */}
        <div className="flex flex-col justify-between space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="space-y-2">
            <div className="flex items-center gap-2 font-semibold text-slate-900">
              <FileSpreadsheet className="h-4 w-4 text-blue-700" />
              <h2>Master &amp; Class Exports</h2>
            </div>
            <p className="text-xs text-slate-500">
              Master timetable, single class workbook, or consolidated multi-sheet workbook across all classes.
            </p>
            <select
              value={selectedDivisionId ?? ""}
              onChange={(e) => setSelectedDivisionId(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
            >
              {divisions.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </div>
          <div className="space-y-2">
            <button
              disabled={!selectedVersionId}
              onClick={() =>
                runDownload(
                  `/export/versions/${selectedVersionId}/classes?mode=master&${footerQuery()}`,
                  `ENTC_Master_Timetable_v${selectedVersionId}.xlsx`
                )
              }
              className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-blue-700 px-3 py-2 text-xs font-medium text-white hover:bg-blue-800 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" /> Master Timetable (.xlsx)
            </button>
            <button
              disabled={!selectedVersionId || !selectedDivisionId}
              onClick={() =>
                runDownload(
                  `/export/versions/${selectedVersionId}/classes?mode=class-individual&division_id=${selectedDivisionId}&${footerQuery()}`,
                  `ENTC_Class_Timetable_v${selectedVersionId}.xlsx`
                )
              }
              className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" /> Individual Class (.xlsx)
            </button>
            <button
              disabled={!selectedVersionId}
              onClick={() =>
                runDownload(
                  `/export/versions/${selectedVersionId}/classes?mode=class-consolidated&${footerQuery()}`,
                  `ENTC_All_Classes_v${selectedVersionId}.xlsx`
                )
              }
              className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" /> Consolidated Classes (.xlsx)
            </button>
          </div>
        </div>

        {/* 2. Laboratory Exports */}
        <div className="flex flex-col justify-between space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="space-y-2">
            <div className="flex items-center gap-2 font-semibold text-slate-900">
              <FileSpreadsheet className="h-4 w-4 text-indigo-700" />
              <h2>Laboratory Exports</h2>
            </div>
            <p className="text-xs text-slate-500">
              Dedicated individual lab timetable or consolidated workbook across all laboratories.
            </p>
            <select
              value={selectedLabId ?? ""}
              onChange={(e) => setSelectedLabId(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
            >
              {labs.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.code} — {l.name}
                </option>
              ))}
            </select>
          </div>
          <div className="space-y-2">
            <button
              disabled={!selectedVersionId || !selectedLabId}
              onClick={() =>
                runDownload(
                  `/export/versions/${selectedVersionId}/labs?mode=lab-individual&room_id=${selectedLabId}&${footerQuery()}`,
                  `ENTC_Lab_Timetable_v${selectedVersionId}.xlsx`
                )
              }
              className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-indigo-700 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-800 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" /> Individual Lab (.xlsx)
            </button>
            <button
              disabled={!selectedVersionId}
              onClick={() =>
                runDownload(
                  `/export/versions/${selectedVersionId}/labs?mode=lab-consolidated&${footerQuery()}`,
                  `ENTC_All_Labs_v${selectedVersionId}.xlsx`
                )
              }
              className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" /> Consolidated Labs (.xlsx)
            </button>
          </div>
        </div>

        {/* 3. Faculty Exports */}
        <div className="flex flex-col justify-between space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="space-y-2">
            <div className="flex items-center gap-2 font-semibold text-slate-900">
              <FileSpreadsheet className="h-4 w-4 text-emerald-700" />
              <h2>Faculty Exports</h2>
            </div>
            <p className="text-xs text-slate-500">
              Individual departmental faculty timetable or consolidated workbook (excludes external NONE).
            </p>
            <select
              value={selectedFacultyId ?? ""}
              onChange={(e) => setSelectedFacultyId(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
            >
              {faculty.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.code} — {f.full_name}
                </option>
              ))}
            </select>
          </div>
          <div className="space-y-2">
            <button
              disabled={!selectedVersionId || !selectedFacultyId}
              onClick={() =>
                runDownload(
                  `/export/versions/${selectedVersionId}/faculty?mode=faculty-individual&faculty_id=${selectedFacultyId}&${footerQuery()}`,
                  `ENTC_Faculty_Timetable_v${selectedVersionId}.xlsx`
                )
              }
              className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-emerald-700 px-3 py-2 text-xs font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" /> Individual Faculty (.xlsx)
            </button>
            <button
              disabled={!selectedVersionId}
              onClick={() =>
                runDownload(
                  `/export/versions/${selectedVersionId}/faculty?mode=faculty-consolidated&${footerQuery()}`,
                  `ENTC_All_Faculty_v${selectedVersionId}.xlsx`
                )
              }
              className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" /> Consolidated Faculty (.xlsx)
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
