"use client";

import { useCallback, useEffect, useState } from "react";
import {
  CheckSquare,
  Download,
  Eye,
  FileSpreadsheet,
  FlaskConical,
  Layers,
  Save,
  Users,
  X,
} from "lucide-react";
import { apiFetch, downloadBinary } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";
import {
  ExportPreviewResponse,
  ExportSectionPreferences,
  VersionProjection,
  VersionSummary,
} from "@/types/timetable";

interface ExportCentrePanelProps {
  projection: VersionProjection | null;
  versions: VersionSummary[];
  settingsData: any;
  canEdit: boolean;
  onNotify: (msg: string) => void;
  onRefresh: () => Promise<void>;
}

type ExportCategory = "MASTER_CLASS" | "LABORATORY" | "FACULTY";

const DEFAULT_PREFS: ExportSectionPreferences = {
  include_subject_legend: true,
  include_faculty_legend: true,
  include_faculty_summary: true,
  include_tt_incharge_sig: false,
  include_hod_sig: false,
  include_dean_sig: false,
};

export function ExportCentrePanel({
  projection,
  versions,
  settingsData,
  canEdit,
  onNotify,
  onRefresh,
}: ExportCentrePanelProps) {
  const [category, setCategory] = useState<ExportCategory>("MASTER_CLASS");
  const [versionScope, setVersionScope] = useState<"CURRENT" | "LATEST_APPROVED">("CURRENT");
  const [busyBulk, setBusyBulk] = useState(false);

  // Remembered optional footer sections below official exported Excel timetables
  const [prefs, setPrefs] = useState<ExportSectionPreferences>(DEFAULT_PREFS);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewTarget, setPreviewTarget] = useState<{
    category: string;
    targetId?: number;
    label: string;
  }>({ category: "MASTER", label: "Master Timetable" });
  const [previewData, setPreviewData] = useState<ExportPreviewResponse | null>(null);

  // Official Signatories & WEF Date Config
  const [ttIncharge, setTtIncharge] = useState("");
  const [hod, setHod] = useState("");
  const [dean, setDean] = useState("");
  const [wefDate, setWefDate] = useState("");

  useEffect(() => {
    const sigRow = (settingsData?.settings || []).find((s: any) => s.key === "export_signatories")?.value;
    if (sigRow) {
      setTtIncharge(sigRow.tt_incharge || "");
      setHod(sigRow.hod || "");
      setDean(sigRow.dean_academics || "");
      setWefDate(sigRow.wef_date || "");
    }
    const prefRow = (settingsData?.settings || []).find(
      (s: any) => s.key === "export_section_preferences",
    )?.value;
    if (prefRow && typeof prefRow === "object") {
      setPrefs((prev) => ({
        ...prev,
        ...Object.fromEntries(
          Object.keys(DEFAULT_PREFS)
            .filter((k) => k in prefRow)
            .map((k) => [k, Boolean(prefRow[k])]),
        ),
      }));
    }
  }, [settingsData]);

  useEffect(() => {
    apiFetch<ExportSectionPreferences>("/settings/export-preferences")
      .then((res) => setPrefs((prev) => ({ ...prev, ...res })))
      .catch(() => {});
  }, []);

  const latestApproved = versions.find((v) => v.status === "PUBLISHED") || versions[0] || null;
  const targetVersionId =
    versionScope === "LATEST_APPROVED"
      ? latestApproved?.id || projection?.version.id || null
      : projection?.version.id || latestApproved?.id || null;

  const targetVersionMeta =
    versions.find((v) => v.id === targetVersionId) || projection?.version || null;

  const buildQueryParams = useCallback(
    (p: ExportSectionPreferences = prefs) => {
      const sp = new URLSearchParams({
        include_subject_legend: String(p.include_subject_legend),
        include_faculty_legend: String(p.include_faculty_legend),
        include_faculty_summary: String(p.include_faculty_summary),
        include_tt_incharge_sig: String(p.include_tt_incharge_sig),
        include_hod_sig: String(p.include_hod_sig),
        include_dean_sig: String(p.include_dean_sig),
      });
      return sp.toString();
    },
    [prefs],
  );

  const loadPreview = useCallback(
    async (
      cat: string,
      targetId?: number,
      label?: string,
      overridePrefs?: ExportSectionPreferences,
    ) => {
      if (!targetVersionId) return;
      setPreviewLoading(true);
      setPreviewOpen(true);
      if (label) {
        setPreviewTarget({ category: cat, targetId, label });
      }
      try {
        const sp = new URLSearchParams(buildQueryParams(overridePrefs || prefs));
        sp.set("category", cat);
        if (targetId !== undefined) sp.set("target_id", String(targetId));
        const res = await apiFetch<ExportPreviewResponse>(
          `/timetable/versions/${targetVersionId}/export/preview?${sp.toString()}`,
        );
        setPreviewData(res);
      } catch (err) {
        onNotify(err instanceof Error ? err.message : "Failed to load export preview");
      } finally {
        setPreviewLoading(false);
      }
    },
    [targetVersionId, buildQueryParams, prefs, onNotify],
  );

  const handleTogglePref = async (key: keyof ExportSectionPreferences) => {
    const nextPrefs = { ...prefs, [key]: !prefs[key] };
    setPrefs(nextPrefs);
    if (previewOpen) {
      void loadPreview(previewTarget.category, previewTarget.targetId, previewTarget.label, nextPrefs);
    }
    if (canEdit) {
      try {
        await apiFetch("/settings/export-preferences", {
          method: "PUT",
          body: JSON.stringify(nextPrefs),
        });
      } catch {
        // Non-blocking fallback: query params still pass exact flags on download
      }
    }
  };

  const handleSaveSignatories = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch("/settings/export-signatories", {
        method: "PUT",
        body: JSON.stringify({
          tt_incharge: ttIncharge.trim(),
          hod: hod.trim(),
          dean_academics: dean.trim(),
          wef_date: wefDate.trim(),
        }),
      });
      await onRefresh();
      onNotify("Saved official export signatory & WEF metadata.");
      if (previewOpen) {
        void loadPreview(previewTarget.category, previewTarget.targetId, previewTarget.label);
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to save signatory settings");
    }
  };

  const withQuery = (path: string) => {
    const qs = buildQueryParams();
    return path.includes("?") ? `${path}&${qs}` : `${path}?${qs}`;
  };

  const triggerSingleDownload = async (path: string, filename: string) => {
    if (!targetVersionId) return;
    try {
      await downloadBinary(withQuery(path), filename);
      onNotify(`Downloaded ${filename}`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : `Failed downloading ${filename}`);
    }
  };

  const triggerBulkDownloads = async (items: { path: string; filename: string }[]) => {
    if (!targetVersionId || items.length === 0) return;
    setBusyBulk(true);
    let okCount = 0;
    try {
      for (const item of items) {
        await downloadBinary(withQuery(item.path), item.filename);
        okCount += 1;
        await new Promise((r) => setTimeout(r, 220));
      }
      onNotify(`Downloaded ${okCount} independent Excel workbook(s) cleanly (zero combined reports).`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Bulk download interrupted");
    } finally {
      setBusyBulk(false);
    }
  };

  if (!projection) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-xs text-slate-500">
        No timetable version available to export yet.
      </div>
    );
  }

  return (
    <div className="space-y-6 ui-panel-enter">
      {/* Top Export Version Selector & Policy Header */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="text-base font-bold text-[#1E3A5F]">
              Official College Export Centre (Reference Print Layout)
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">
              Dedicated print styling isolated from the interactive website dashboard: Times New Roman, official KJEI Trinity crest, black cell borders, and vertical BREAK columns. Validation, metrics, and unscheduled report sheets are never appended.
            </p>
          </div>
          {targetVersionMeta && (
            <div className="flex items-center gap-2 text-xs">
              <StatusBadge status={targetVersionMeta.status} />
              <span className="font-mono font-bold text-slate-700">v{targetVersionMeta.version_number}</span>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-slate-700">Target Timetable Version:</span>
            <button
              type="button"
              onClick={() => setVersionScope("CURRENT")}
              className={`rounded-lg px-3 py-1.5 font-semibold transition ${
                versionScope === "CURRENT"
                  ? "bg-[#1E3A5F] text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              Currently Selected (v{projection.version.version_number})
            </button>
            <button
              type="button"
              onClick={() => setVersionScope("LATEST_APPROVED")}
              className={`rounded-lg px-3 py-1.5 font-semibold transition ${
                versionScope === "LATEST_APPROVED"
                  ? "bg-emerald-700 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              Latest Approved ({latestApproved ? `v${latestApproved.version_number}` : "None"})
            </button>
          </div>

          <button
            type="button"
            onClick={() => {
              if (category === "LABORATORY") {
                void loadPreview("LAB_COMMON", undefined, "Common Laboratory Timetable");
              } else if (category === "FACULTY" && projection.faculty[0]) {
                void loadPreview("FACULTY", projection.faculty[0].id, `Faculty ${projection.faculty[0].code}`);
              } else {
                void loadPreview("MASTER", undefined, "Master Timetable");
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#1E3A5F] bg-[#1E3A5F]/5 px-3.5 py-1.5 font-semibold text-[#1E3A5F] hover:bg-[#1E3A5F] hover:text-white transition"
          >
            <Eye className="h-3.5 w-3.5" /> Preview Excel Layout Before Download
          </button>
        </div>

        {/* Category Switcher: MASTER & CLASS | LABORATORY | FACULTY */}
        <div className="flex flex-wrap gap-2 border-t border-slate-100 pt-3 text-xs">
          {[
            { key: "MASTER_CLASS" as const, label: "MASTER & CLASS", icon: Layers },
            { key: "LABORATORY" as const, label: "LABORATORY", icon: FlaskConical },
            { key: "FACULTY" as const, label: "FACULTY", icon: Users },
          ].map((c) => {
            const Icon = c.icon;
            const active = category === c.key;
            return (
              <button
                key={c.key}
                type="button"
                onClick={() => setCategory(c.key)}
                className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 font-bold tracking-wide transition ${
                  active
                    ? "bg-[#1E3A5F] text-white shadow-xs"
                    : "border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
                }`}
              >
                <Icon className="h-4 w-4" />
                {c.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* OPTIONAL TIMETABLE EXPORT SECTIONS (CHECKBOXES + REMEMBERED PREFERENCES) */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-bold text-[#1E3A5F] flex items-center gap-1.5">
              <CheckSquare className="h-4 w-4" /> Optional Timetable Export Sections
            </h3>
            <p className="text-slate-500">
              Select which supporting sections appear below the downloaded Excel grid. Unchecked sections are omitted completely with zero blank tables or empty trailing rows (saved automatically for future exports).
            </p>
          </div>
          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-600">
            Excel Exports Only · Never Shown on Website
          </span>
        </div>

        <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          {(
            [
              {
                key: "include_subject_legend",
                label: "Subject Code / Subject Name Summary",
                desc: "Two-column subject abbreviation lookup table",
              },
              {
                key: "include_faculty_legend",
                label: "Faculty Initials / Faculty Name Summary",
                desc: "Two-column initials to full faculty name table",
              },
              {
                key: "include_faculty_summary",
                label: "Faculty Summary Block",
                desc: "Weekly lecture/practical load & free slot breakdown",
              },
              {
                key: "include_tt_incharge_sig",
                label: "Time Table In Charge Signature",
                desc: "Signature footer block on left/balanced span",
              },
              {
                key: "include_hod_sig",
                label: "HOD (ENTC) Signature",
                desc: "Head of Department signature footer block",
              },
              {
                key: "include_dean_sig",
                label: "Dean Academics Signature",
                desc: "Dean Academics approval signature block",
              },
            ] as { key: keyof ExportSectionPreferences; label: string; desc: string }[]
          ).map((opt) => {
            const checked = prefs[opt.key];
            return (
              <label
                key={opt.key}
                className={`flex cursor-pointer items-start gap-2.5 rounded-lg border p-3 transition ${
                  checked
                    ? "border-[#1E3A5F]/40 bg-sky-50/40"
                    : "border-slate-200 bg-slate-50/40 hover:bg-slate-50"
                }`}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => void handleTogglePref(opt.key)}
                  className="mt-0.5 h-4 w-4 rounded border-slate-300 text-[#1E3A5F]"
                />
                <div>
                  <div className="font-semibold text-slate-900">{opt.label}</div>
                  <div className="text-[11px] text-slate-500">{opt.desc}</div>
                </div>
              </label>
            );
          })}
        </div>
      </div>

      {/* LIVE EXPORT PRINT PREVIEW PANEL */}
      {previewOpen && (
        <div className="rounded-xl border-2 border-[#1E3A5F]/30 bg-white p-5 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
            <div>
              <h3 className="text-sm font-bold text-[#1E3A5F]">
                Official Excel Print Preview — {previewTarget.label}
              </h3>
              <p className="text-[11px] text-slate-500">
                Reflects active checkbox selections below (Subject Legend, Faculty Initials, Faculty Summary &amp; Signatories).
              </p>
            </div>
            <div className="flex items-center gap-2">
              {previewData && (
                <button
                  type="button"
                  onClick={() => {
                    if (previewTarget.category === "MASTER") {
                      void triggerSingleDownload(`/timetable/versions/${targetVersionId}/export/master`, "ENTC_Master_Timetable.xlsx");
                    } else if (previewTarget.category === "DIVISION" && previewTarget.targetId) {
                      const d = projection.divisions.find((x) => x.id === previewTarget.targetId);
                      const fn = `ENTC_${(d?.name || "Class").replace("-", "_")}_Timetable.xlsx`;
                      void triggerSingleDownload(`/timetable/versions/${targetVersionId}/export/division/${previewTarget.targetId}`, fn);
                    } else if (previewTarget.category === "LAB_COMMON") {
                      void triggerSingleDownload(`/timetable/versions/${targetVersionId}/export/labs/common`, "ENTC_Common_Laboratory_Timetable.xlsx");
                    } else if (previewTarget.category === "LAB" && previewTarget.targetId) {
                      const lb = projection.labs.find((x) => x.id === previewTarget.targetId);
                      void triggerSingleDownload(`/timetable/versions/${targetVersionId}/export/lab/${previewTarget.targetId}`, `ENTC_Lab_${lb?.code || previewTarget.targetId}_Timetable.xlsx`);
                    } else if (previewTarget.category === "FACULTY" && previewTarget.targetId) {
                      const fc = projection.faculty.find((x) => x.id === previewTarget.targetId);
                      void triggerSingleDownload(`/timetable/versions/${targetVersionId}/export/faculty/${previewTarget.targetId}`, `ENTC_Faculty_${fc?.code || previewTarget.targetId}_Timetable.xlsx`);
                    }
                  }}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800"
                >
                  <Download className="h-3.5 w-3.5" /> Download Previewed Workbook
                </button>
              )}
              <button
                type="button"
                aria-label="Close export preview"
                onClick={() => setPreviewOpen(false)}
                className="rounded-lg border border-slate-300 p-1.5 text-slate-600 hover:bg-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          {previewLoading || !previewData ? (
            <div className="py-6 text-center text-xs text-slate-500">Generating preview layout...</div>
          ) : (
            <div
              className="space-y-4 overflow-x-auto rounded-lg border border-black bg-white p-4 text-black"
              style={{ fontFamily: "'Times New Roman', Times, serif" }}
            >
              {/* Official Print Header */}
              <div className="flex items-center justify-between border-b border-black pb-2">
                <div className="flex items-center gap-3">
                  <img src="/trinity-logo.png" alt="KJEI Trinity Logo" className="h-11 w-11 object-contain" />
                  <div>
                    <div className="text-[12px] font-bold">{previewData.meta.department}</div>
                    <div className="text-[11px] font-bold">{previewData.meta.semester_line}</div>
                    <div className="text-[12px] font-bold uppercase">{previewData.meta.college}</div>
                  </div>
                </div>
                <div className="text-right text-[11px] font-bold">
                  <div>{previewData.meta.rev}</div>
                  <div>{previewData.sheet_heading}</div>
                  <div>{previewData.meta.wef}</div>
                </div>
              </div>

              {/* Compact Print Grid Preview (first 10 rows for readability) */}
              <table className="w-full border-collapse text-[10px]">
                <thead>
                  <tr>
                    <th className="border border-black px-2 py-1 text-center font-bold">Time / Day</th>
                    <th className="border border-black px-2 py-1 text-center font-bold">
                      {previewData.context_col_header}
                    </th>
                    {previewData.columns.map((col, idx) =>
                      col.kind === "BREAK" ? (
                        <th key={`pc-${idx}`} className="w-6 border border-black px-0.5 py-1 text-center font-bold">
                          BRK
                        </th>
                      ) : (
                        <th key={`pc-${idx}`} className="border border-black px-1.5 py-1 text-center font-bold whitespace-pre-line">
                          {col.header}
                        </th>
                      ),
                    )}
                  </tr>
                </thead>
                <tbody>
                  {previewData.rows.slice(0, 10).map((r, rIdx) => (
                    <tr key={rIdx}>
                      <td className="border border-black px-2 py-1 text-center font-bold">{r.day_name}</td>
                      <td className="border border-black px-2 py-1 text-center font-bold whitespace-pre-line">
                        {r.context_label}
                      </td>
                      {previewData.columns.map((col, cIdx) =>
                        col.kind === "BREAK" ? (
                          <td key={`prc-${rIdx}-${cIdx}`} className="border border-black text-center font-bold text-[8px]">
                            {rIdx === 0 ? "BREAK" : ""}
                          </td>
                        ) : (
                          <td
                            key={`prc-${rIdx}-${cIdx}`}
                            className="border border-black px-1.5 py-1 text-center font-bold whitespace-pre-line"
                          >
                            {r.cells[String(col.period_no)] || ""}
                          </td>
                        ),
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
              {previewData.rows.length > 10 && (
                <div className="text-center text-[10px] italic text-slate-600">
                  Showing first 10 rows of {previewData.rows.length} total rows in downloaded Excel file.
                </div>
              )}

              {/* Selected Optional Footer Sections Preview */}
              {(previewData.subject_legend.length > 0 || previewData.faculty_legend.length > 0) && (
                <div className="grid gap-4 md:grid-cols-2">
                  {previewData.subject_legend.length > 0 && (
                    <table className="w-full border-collapse text-[10px]">
                      <thead>
                        <tr>
                          <th className="w-24 border border-black px-2 py-1 font-bold">Subject</th>
                          <th className="border border-black px-2 py-1 font-bold text-left">Name of Subject</th>
                        </tr>
                      </thead>
                      <tbody>
                        {previewData.subject_legend.map((s) => (
                          <tr key={s.code}>
                            <td className="border border-black px-2 py-0.5 text-center font-bold">{s.code}</td>
                            <td className="border border-black px-2 py-0.5 font-bold">{s.name}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                  {previewData.faculty_legend.length > 0 && (
                    <table className="w-full border-collapse text-[10px]">
                      <thead>
                        <tr>
                          <th className="w-20 border border-black px-2 py-1 font-bold">Initials</th>
                          <th className="border border-black px-2 py-1 font-bold text-left">Name of faculty</th>
                        </tr>
                      </thead>
                      <tbody>
                        {previewData.faculty_legend.map((f) => (
                          <tr key={f.code}>
                            <td className="border border-black px-2 py-0.5 text-center font-bold">{f.code}</td>
                            <td className="border border-black px-2 py-0.5 font-bold">{f.name}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              )}

              {previewData.faculty_summary.length > 0 && (
                <table className="w-full border-collapse text-[10px]">
                  <tbody>
                    {previewData.faculty_summary.map((fs) => (
                      <tr key={fs.label}>
                        <td className="w-56 border border-black px-2 py-1 font-bold">{fs.label}</td>
                        <td className="border border-black px-2 py-1">{fs.detail}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {previewData.signatures.length > 0 && (
                <div
                  className={`grid gap-6 pt-6 text-center text-[11px] font-bold ${
                    previewData.signatures.length === 3
                      ? "grid-cols-3"
                      : previewData.signatures.length === 2
                        ? "grid-cols-2"
                        : "grid-cols-1"
                  }`}
                >
                  {previewData.signatures.map((sg) => (
                    <div key={sg.title}>
                      <div className="min-h-5">{sg.name || ""}</div>
                      <div className="mx-auto w-44 border-t border-black pt-1">{sg.title}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* CATEGORY A: MASTER & CLASS */}
      {category === "MASTER_CLASS" && targetVersionId && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-bold text-[#1E3A5F]">Master &amp; Individual Class Workbooks</h3>
              <p className="text-xs text-slate-500">
                Independent workbooks containing only class schedules (no laboratory or faculty tabs).
              </p>
            </div>
            <button
              type="button"
              disabled={busyBulk}
              onClick={() =>
                triggerBulkDownloads([
                  {
                    path: `/timetable/versions/${targetVersionId}/export/master`,
                    filename: "ENTC_Master_Timetable.xlsx",
                  },
                  ...projection.divisions.map((d) => ({
                    path: `/timetable/versions/${targetVersionId}/export/division/${d.id}`,
                    filename: `ENTC_${d.name.replace("-", "_")}_Timetable.xlsx`,
                  })),
                ])
              }
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" />
              {busyBulk ? "Downloading Separate Files..." : "Bulk Download Category (Separate Files)"}
            </button>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 text-xs">
            <div className="flex flex-col justify-between rounded-xl border border-[#1E3A5F]/30 bg-slate-50 p-4">
              <div>
                <div className="font-bold text-[#1E3A5F]">Master Timetable</div>
                <p className="mt-1 text-[11px] text-slate-600">
                  Complete Mon–Fri department grid across all 5 active divisions ({projection.divisions.map((d) => d.name).join(", ")}).
                </p>
              </div>
              <div className="mt-3 flex gap-1.5">
                <button
                  type="button"
                  onClick={() =>
                    triggerSingleDownload(
                      `/timetable/versions/${targetVersionId}/export/master`,
                      "ENTC_Master_Timetable.xlsx",
                    )
                  }
                  className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#1E3A5F] px-3 py-2 font-semibold text-white hover:bg-[#152943]"
                >
                  <FileSpreadsheet className="h-3.5 w-3.5" /> ENTC_Master_Timetable.xlsx
                </button>
                <button
                  type="button"
                  title="Preview Master Timetable Excel layout"
                  onClick={() => void loadPreview("MASTER", undefined, "Master Timetable")}
                  className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-slate-700 hover:bg-slate-100"
                >
                  <Eye className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            {projection.divisions.map((div) => {
              const fname = `ENTC_${div.name.replace("-", "_")}_Timetable.xlsx`;
              return (
                <div key={div.id} className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4">
                  <div>
                    <div className="font-bold text-slate-900">{div.name} Individual Timetable</div>
                    <p className="mt-1 text-[11px] text-slate-500">
                      Only {div.name} ({div.year_level} · Home Room {div.home_room_code || "—"}) weekly schedule.
                    </p>
                  </div>
                  <div className="mt-3 flex gap-1.5">
                    <button
                      type="button"
                      onClick={() =>
                        triggerSingleDownload(
                          `/timetable/versions/${targetVersionId}/export/division/${div.id}`,
                          fname,
                        )
                      }
                      className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 font-semibold text-slate-800 hover:bg-slate-50"
                    >
                      <Download className="h-3.5 w-3.5 text-[#1E3A5F]" /> {fname}
                    </button>
                    <button
                      type="button"
                      title={`Preview ${div.name} Excel layout`}
                      onClick={() => void loadPreview("DIVISION", div.id, `${div.name} Timetable`)}
                      className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-slate-700 hover:bg-slate-100"
                    >
                      <Eye className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* CATEGORY B: LABORATORY TIMETABLES */}
      {category === "LABORATORY" && targetVersionId && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-bold text-[#1E3A5F]">Laboratory Timetables (Dynamic System Labs)</h3>
              <p className="text-xs text-slate-500">
                Includes batch allocations &amp; faculty initials per laboratory. Class &amp; faculty schedules excluded.
              </p>
            </div>
            <button
              type="button"
              disabled={busyBulk}
              onClick={() =>
                triggerBulkDownloads([
                  {
                    path: `/timetable/versions/${targetVersionId}/export/labs/common`,
                    filename: "ENTC_Common_Laboratory_Timetable.xlsx",
                  },
                  ...projection.labs.map((l) => ({
                    path: `/timetable/versions/${targetVersionId}/export/lab/${l.id}`,
                    filename: `ENTC_Lab_${l.code}_Timetable.xlsx`,
                  })),
                ])
              }
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" />
              {busyBulk ? "Downloading Lab Files..." : `Bulk Download All Labs (${projection.labs.length + 1} files)`}
            </button>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            <div className="flex flex-col justify-between rounded-xl border border-[#1E3A5F]/30 bg-slate-50 p-4 sm:col-span-2 lg:col-span-1">
              <div>
                <div className="font-bold text-[#1E3A5F]">Common Laboratory</div>
                <p className="mt-1 text-[11px] text-slate-600">
                  All {projection.labs.length} labs Mon–Fri schedule + weekly utilization summary.
                </p>
              </div>
              <div className="mt-3 flex gap-1.5">
                <button
                  type="button"
                  onClick={() =>
                    triggerSingleDownload(
                      `/timetable/versions/${targetVersionId}/export/labs/common`,
                      "ENTC_Common_Laboratory_Timetable.xlsx",
                    )
                  }
                  className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#1E3A5F] px-3 py-2 font-semibold text-white hover:bg-[#152943]"
                >
                  <FileSpreadsheet className="h-3.5 w-3.5" /> Common Lab (.xlsx)
                </button>
                <button
                  type="button"
                  title="Preview Common Lab Excel layout"
                  onClick={() => void loadPreview("LAB_COMMON", undefined, "Common Laboratory Timetable")}
                  className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-slate-700 hover:bg-slate-100"
                >
                  <Eye className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            {projection.labs.map((lab) => {
              const fname = `ENTC_Lab_${lab.code}_Timetable.xlsx`;
              return (
                <div key={lab.id} className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4">
                  <div>
                    <div className="font-bold text-slate-900">Lab {lab.code}</div>
                    <p className="mt-1 text-[11px] text-slate-500">{lab.name}</p>
                  </div>
                  <div className="mt-3 flex gap-1.5">
                    <button
                      type="button"
                      onClick={() =>
                        triggerSingleDownload(
                          `/timetable/versions/${targetVersionId}/export/lab/${lab.id}`,
                          fname,
                        )
                      }
                      className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 font-semibold text-slate-800 hover:bg-slate-50"
                    >
                      <Download className="h-3.5 w-3.5 text-[#1E3A5F]" /> Lab {lab.code} (.xlsx)
                    </button>
                    <button
                      type="button"
                      title={`Preview Lab ${lab.code} Excel layout`}
                      onClick={() => void loadPreview("LAB", lab.id, `Lab ${lab.code} Timetable`)}
                      className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-slate-700 hover:bg-slate-100"
                    >
                      <Eye className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* CATEGORY C: FACULTY TIMETABLES */}
      {category === "FACULTY" && targetVersionId && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-bold text-[#1E3A5F]">Faculty Individual &amp; Consolidated Timetables</h3>
              <p className="text-xs text-slate-500">
                Includes Faculty Name, Weekly Grid, Assigned Classes, Subjects, Lecture/PR split, Lab rooms, and Free Periods.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() =>
                  triggerSingleDownload(
                    `/timetable/versions/${targetVersionId}/export/faculty/consolidated`,
                    "ENTC_All_Faculty_Timetable.xlsx",
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E3A5F] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#152943]"
              >
                <FileSpreadsheet className="h-3.5 w-3.5" /> Consolidated Faculty (.xlsx)
              </button>
              <button
                type="button"
                disabled={busyBulk}
                onClick={() =>
                  triggerBulkDownloads(
                    projection.faculty.map((f) => ({
                      path: `/timetable/versions/${targetVersionId}/export/faculty/${f.id}`,
                      filename: `ENTC_Faculty_${f.code}_Timetable.xlsx`,
                    })),
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
              >
                <Download className="h-3.5 w-3.5" />
                {busyBulk ? "Downloading Faculty Files..." : `Bulk Download Individual (${projection.faculty.length} files)`}
              </button>
            </div>
          </div>

          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            {projection.faculty.map((f) => {
              const fname = `ENTC_Faculty_${f.code}_Timetable.xlsx`;
              return (
                <div key={f.id} className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2.5">
                  <div className="min-w-0">
                    <div className="font-mono font-bold text-[#1E3A5F]">{f.code}</div>
                    <div className="truncate text-[11px] text-slate-600">{f.full_name}</div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <button
                      type="button"
                      title={`Preview ${f.code} Excel layout`}
                      onClick={() => void loadPreview("FACULTY", f.id, `${f.full_name} (${f.code})`)}
                      className="rounded-md border border-slate-300 px-2 py-1.5 text-slate-700 hover:bg-slate-100"
                    >
                      <Eye className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      title={`Download ${fname}`}
                      onClick={() =>
                        triggerSingleDownload(
                          `/timetable/versions/${targetVersionId}/export/faculty/${f.id}`,
                          fname,
                        )
                      }
                      className="rounded-md border border-slate-300 px-2.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <Download className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Official Header & Signature Footer Configuration */}
      {canEdit && (
        <form onSubmit={handleSaveSignatories} className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-[#1E3A5F]">Official Header WEF Date &amp; Signatories</h3>
              <p className="text-slate-500">
                Printed at top right (`WEF`) and footer signature area when enabled above. Leave blank to print signature titles cleanly without invented names.
              </p>
            </div>
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E3A5F] px-3.5 py-2 font-semibold text-white hover:bg-[#152943]"
            >
              <Save className="h-3.5 w-3.5" /> Save Print Metadata
            </button>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="block">
              <span className="font-semibold text-slate-700">WEF Date</span>
              <input
                type="text"
                placeholder="e.g. 05/01/27"
                value={wefDate}
                onChange={(e) => setWefDate(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
              />
            </label>
            <label className="block">
              <span className="font-semibold text-slate-700">Time Table In Charge</span>
              <input
                type="text"
                placeholder="Configured name (optional)"
                value={ttIncharge}
                onChange={(e) => setTtIncharge(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
              />
            </label>
            <label className="block">
              <span className="font-semibold text-slate-700">HOD (E&amp;TC)</span>
              <input
                type="text"
                placeholder="Configured name (optional)"
                value={hod}
                onChange={(e) => setHod(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
              />
            </label>
            <label className="block">
              <span className="font-semibold text-slate-700">Dean Academics</span>
              <input
                type="text"
                placeholder="Configured name (optional)"
                value={dean}
                onChange={(e) => setDean(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
              />
            </label>
          </div>
        </form>
      )}
    </div>
  );
}
