"use client";

import { useState } from "react";
import { AlertTriangle, CheckCircle2, FileSpreadsheet, Save, Sparkles, Upload } from "lucide-react";
import { apiFetch, getStoredToken } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";
import { HandmadeImportPreview, SubjectManagerItem, VersionProjection } from "@/types/timetable";

interface HandmadeImportPanelProps {
  subjects: SubjectManagerItem[];
  canEdit: boolean;
  onNotify: (msg: string) => void;
  onImportedVersion: (versionId: number) => Promise<void>;
  onRefresh: () => Promise<void>;
}

interface MappingEditState {
  action: "MAP" | "CREATE_NEW" | "ACTIVITY_KEEP";
  subject_id: number | "";
  new_subject_code: string;
  new_subject_name: string;
  new_short_name: string;
  new_year_level: string;
  new_subject_kind: string;
}

export function HandmadeImportPanel({
  subjects,
  canEdit,
  onNotify,
  onImportedVersion,
  onRefresh,
}: HandmadeImportPanelProps) {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<HandmadeImportPreview | null>(null);
  const [mappingEdits, setMappingEdits] = useState<Record<string, MappingEditState>>({});
  const [versionName, setVersionName] = useState("Imported Handmade Timetable");
  const [preserveExact, setPreserveExact] = useState(true);
  const [createBeBatches, setCreateBeBatches] = useState(true);
  const [previewDivFilter, setPreviewDivFilter] = useState("ALL");
  const [busy, setBusy] = useState(false);

  const seedMappingState = (data: HandmadeImportPreview) => {
    const next: Record<string, MappingEditState> = {};
    data.mappings.forEach((m) => {
      next[m.raw_abbr] = {
        action: m.suggested_subject_id ? "MAP" : m.kind === "ACTIVITY" ? "ACTIVITY_KEEP" : "CREATE_NEW",
        subject_id: m.suggested_subject_id || "",
        new_subject_code: `${m.raw_abbr.replace(/[^A-Za-z0-9]/g, "").slice(0, 8)}-${m.year_level}`,
        new_subject_name: m.suggested_subject_name || m.raw_abbr,
        new_short_name: m.raw_abbr,
        new_year_level: m.year_level || "SE",
        new_subject_kind: m.kind === "PRACTICAL" ? "PRACTICAL" : "TRAINING",
      };
    });
    setMappingEdits(next);
  };

  const runPreview = async (useReference: boolean) => {
    setBusy(true);
    try {
      let data: HandmadeImportPreview;
      if (useReference) {
        data = await apiFetch<HandmadeImportPreview>(
          "/timetable/import/preview?use_reference_handmade=true",
          { method: "POST" },
        );
      } else {
        if (!selectedFile) {
          onNotify("Choose an .xlsx handmade timetable file first.");
          return;
        }
        const form = new FormData();
        form.append("file", selectedFile);
        const token = getStoredToken();
        const res = await fetch("/api/v1/timetable/import/preview?use_reference_handmade=false", {
          method: "POST",
          headers: token ? { Authorization: `Bearer ${token}` } : {},
          body: form,
        });
        if (!res.ok) {
          const text = await res.text();
          throw new Error(text || `Preview failed (${res.status})`);
        }
        data = (await res.json()) as HandmadeImportPreview;
      }
      setPreview(data);
      seedMappingState(data);
      setVersionName(`Imported: ${data.filename.replace(/\.xlsx$/i, "")}`);
      onNotify(`Loaded handmade preview: ${data.stats.total_blocks} blocks (${data.mappings.length} distinct labels).`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to preview workbook");
    } finally {
      setBusy(false);
    }
  };

  const handleCommit = async (publishNow: boolean) => {
    if (!preview) return;
    setBusy(true);
    try {
      const mappingsPayload = Object.entries(mappingEdits).map(([raw_abbr, st]) => ({
        raw_abbr,
        action: st.action,
        subject_id: st.action === "MAP" && st.subject_id ? Number(st.subject_id) : null,
        new_subject_code: st.new_subject_code,
        new_subject_name: st.new_subject_name,
        new_short_name: st.new_short_name,
        new_year_level: st.new_year_level,
        new_subject_kind: st.new_subject_kind,
      }));
      const res = await apiFetch<VersionProjection>("/timetable/import/commit", {
        method: "POST",
        body: JSON.stringify({
          preview_id: preview.preview_id,
          version_name: versionName,
          mappings: mappingsPayload,
          preserve_exact_arrangement: preserveExact,
          create_be_rotating_batches: createBeBatches,
          publish: publishNow,
        }),
      });
      await onRefresh();
      await onImportedVersion(res.version.id);
      onNotify(`Saved imported timetable as v${res.version.version_number} (${res.version.name}) with ${res.sessions.length} blocks.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Import commit failed");
    } finally {
      setBusy(false);
    }
  };

  const previewSessionsFiltered = (preview?.preview_sessions || []).filter((s) =>
    previewDivFilter === "ALL" ? true : s.division_name === previewDivFilter,
  );

  return (
    <div className="space-y-5">
      {/* 1. Upload / Reference Workbook Banner */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-[#1E3A5F] flex items-center gap-2">
              <FileSpreadsheet className="h-4 w-4" /> Import &amp; Replicate Handmade Timetable (.xlsx)
            </h2>
            <p className="mt-1 text-xs text-slate-600">
              Parses an Excel master timetable verbatim, preserves the exact arrangement without auto-rearranging blocks, maps unfamiliar abbreviations cleanly, and flags conflicts &amp; warnings transparently.
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() => runPreview(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-300 bg-indigo-50 px-3.5 py-2 text-xs font-semibold text-indigo-900 hover:bg-indigo-100"
          >
            <Sparkles className="h-3.5 w-3.5" /> Load Uploaded Current Master Timetable.xlsx
          </button>
        </div>

        <div className="flex flex-wrap items-end gap-3 text-xs">
          <div>
            <label htmlFor="handmade-xlsx-file" className="mb-1 block font-semibold text-slate-700">
              Upload Handmade Workbook (.xlsx)
            </label>
            <input
              id="handmade-xlsx-file"
              type="file"
              accept=".xlsx,.xlsm"
              onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
              className="rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1.5 text-xs"
            />
          </div>
          <button
            type="button"
            disabled={busy || !selectedFile}
            onClick={() => runPreview(false)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E3A5F] px-4 py-2 font-semibold text-white hover:bg-[#152943] disabled:opacity-50"
          >
            <Upload className="h-3.5 w-3.5" /> Inspect &amp; Preview Workbook
          </button>
        </div>
      </div>

      {/* 2. Preview Summary, Abbreviations Mapping & Preserved Validation */}
      {preview && (
        <div className="space-y-5">
          {/* Stats & Validation Health */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5 text-xs">
            <div className="rounded-xl border border-slate-200 bg-white p-3.5">
              <div className="text-slate-500">Workbook Blocks</div>
              <div className="mt-1 font-mono text-xl font-bold text-[#1E3A5F]">{preview.stats.total_blocks}</div>
              <div className="text-[11px] text-slate-500">
                P1–P6: {preview.stats.p1_6_blocks} · P7: {preview.stats.p7_blocks}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5">
              <div className="text-slate-500">Unmapped / New</div>
              <div className="mt-1 font-mono text-xl font-bold text-amber-700">{preview.stats.unmapped_count}</div>
              <div className="text-[11px] text-slate-500">Needs confirm or auto-create</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5">
              <div className="text-slate-500">Audit Health</div>
              <div className="mt-1"><StatusBadge status={preview.validation.health || "WARNINGS"} /></div>
              <div className="mt-1 text-[11px] text-slate-500">Arrangement preserved verbatim</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5">
              <div className="text-slate-500">RED Hard Conflicts</div>
              <div className="mt-1 font-mono text-xl font-bold text-rose-700">
                {preview.validation.hard_conflicts.length}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5">
              <div className="text-slate-500">YELLOW Warnings</div>
              <div className="mt-1 font-mono text-xl font-bold text-amber-700">
                {preview.validation.warnings.length}
              </div>
            </div>
          </div>

          {/* Conflict & Warning Breakdown */}
          {(preview.validation.hard_conflicts.length > 0 || preview.validation.warnings.length > 0) && (
            <div className="grid gap-4 lg:grid-cols-2 text-xs">
              <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4">
                <h3 className="mb-2 font-bold text-rose-900 flex items-center gap-1.5">
                  <AlertTriangle className="h-4 w-4 text-rose-700" /> Preserved Hard Conflicts ({preview.validation.hard_conflicts.length})
                </h3>
                {preview.validation.hard_conflicts.length === 0 ? (
                  <p className="text-emerald-700 font-medium flex items-center gap-1">
                    <CheckCircle2 className="h-3.5 w-3.5" /> Zero hard conflicts detected.
                  </p>
                ) : (
                  <ul className="max-h-40 overflow-y-auto space-y-1 list-disc pl-4 text-rose-900">
                    {preview.validation.hard_conflicts.map((c, idx) => (
                      <li key={idx}>{c}</li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4">
                <h3 className="mb-2 font-bold text-amber-950">
                  Soft Constraint &amp; Policy Warnings ({preview.validation.warnings.length})
                </h3>
                <ul className="max-h-40 overflow-y-auto space-y-1 list-disc pl-4 text-amber-900">
                  {preview.validation.warnings.slice(0, 20).map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          {/* Unfamiliar Abbreviation / Subject Mapping Table */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-3">
            <h3 className="text-sm font-bold text-[#1E3A5F]">
              Abbreviation &amp; Legend Mapping ({preview.mappings.length} distinct labels)
            </h3>
            <div className="table-wrapper rounded-lg border border-slate-200" tabIndex={0} role="region" aria-label="Abbreviation mapping table">
              <table className="w-full min-w-[920px] border-separate border-spacing-0 text-left text-xs">
                <thead className="sticky top-0 bg-slate-100">
                  <tr>
                    <th className="border-b border-slate-200 px-3 py-2">Excel Abbr</th>
                    <th className="border-b border-slate-200 px-3 py-2">Sample Div</th>
                    <th className="border-b border-slate-200 px-3 py-2">Kind / Count</th>
                    <th className="border-b border-slate-200 px-3 py-2">Legend</th>
                    <th className="border-b border-slate-200 px-3 py-2">Resolution Action</th>
                    <th className="border-b border-slate-200 px-3 py-2">Mapped Subject / New Entry</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.mappings.map((m) => {
                    const st = mappingEdits[m.raw_abbr];
                    if (!st) return null;
                    return (
                      <tr key={m.raw_abbr} className="hover:bg-slate-50">
                        <td className="border-b border-slate-100 px-3 py-2 font-mono font-bold text-[#1E3A5F]">
                          {m.raw_abbr}
                        </td>
                        <td className="border-b border-slate-100 px-3 py-2">{m.sample_division}</td>
                        <td className="border-b border-slate-100 px-3 py-2">
                          {m.kind} · {m.occurrences}x
                        </td>
                        <td className="border-b border-slate-100 px-3 py-2">
                          {m.in_legend ? (
                            <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-bold text-emerald-800">
                              IN LEGEND
                            </span>
                          ) : (
                            <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-900">
                              MISSING
                            </span>
                          )}
                        </td>
                        <td className="border-b border-slate-100 px-3 py-2">
                          <select
                            aria-label={`Mapping action for ${m.raw_abbr}`}
                            value={st.action}
                            disabled={!canEdit}
                            onChange={(e) =>
                              setMappingEdits((prev) => ({
                                ...prev,
                                [m.raw_abbr]: { ...st, action: e.target.value as any },
                              }))
                            }
                            className="rounded border border-slate-300 px-2 py-1 text-xs"
                          >
                            <option value="MAP">Map to Existing Subject</option>
                            <option value="CREATE_NEW">Create New Subject</option>
                            <option value="ACTIVITY_KEEP">Keep Exact Label</option>
                          </select>
                        </td>
                        <td className="border-b border-slate-100 px-3 py-2">
                          {st.action === "MAP" ? (
                            <select
                              aria-label={`Select subject for ${m.raw_abbr}`}
                              value={st.subject_id}
                              disabled={!canEdit}
                              onChange={(e) =>
                                setMappingEdits((prev) => ({
                                  ...prev,
                                  [m.raw_abbr]: { ...st, subject_id: Number(e.target.value) || "" },
                                }))
                              }
                              className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
                            >
                              <option value="">-- Choose Subject --</option>
                              {subjects.map((sub) => (
                                <option key={sub.id} value={sub.id}>
                                  {sub.year_level} · {sub.short_name} — {sub.name}
                                </option>
                              ))}
                            </select>
                          ) : st.action === "CREATE_NEW" ? (
                            <div className="flex flex-wrap gap-1.5">
                              <input
                                placeholder="Code"
                                value={st.new_subject_code}
                                onChange={(e) =>
                                  setMappingEdits((prev) => ({
                                    ...prev,
                                    [m.raw_abbr]: { ...st, new_subject_code: e.target.value },
                                  }))
                                }
                                className="w-24 rounded border border-slate-300 px-2 py-1 text-xs font-mono"
                              />
                              <input
                                placeholder="Full Subject Name"
                                value={st.new_subject_name}
                                onChange={(e) =>
                                  setMappingEdits((prev) => ({
                                    ...prev,
                                    [m.raw_abbr]: { ...st, new_subject_name: e.target.value },
                                  }))
                                }
                                className="flex-1 min-w-36 rounded border border-slate-300 px-2 py-1 text-xs"
                              />
                              <select
                                value={st.new_subject_kind}
                                onChange={(e) =>
                                  setMappingEdits((prev) => ({
                                    ...prev,
                                    [m.raw_abbr]: { ...st, new_subject_kind: e.target.value },
                                  }))
                                }
                                className="rounded border border-slate-300 px-2 py-1 text-xs"
                              >
                                <option value="TRAINING">TRAINING</option>
                                <option value="THEORY">THEORY</option>
                                <option value="PRACTICAL">PRACTICAL</option>
                                <option value="ACTIVITY">ACTIVITY</option>
                              </select>
                            </div>
                          ) : (
                            <span className="text-slate-500">Preserves raw text &ldquo;{m.raw_abbr}&rdquo;</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Extracted Cells Inspection & Commit Controls */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-bold text-[#1E3A5F]">Preview Extracted Slots:</span>
                {["ALL", "SE-A", "SE-B", "TE-A", "TE-B", "BE"].map((div) => (
                  <button
                    key={div}
                    type="button"
                    onClick={() => setPreviewDivFilter(div)}
                    className={`rounded-md px-2.5 py-1 font-semibold ${
                      previewDivFilter === div
                        ? "bg-[#1E3A5F] text-white"
                        : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                    }`}
                  >
                    {div}
                  </button>
                ))}
              </div>
              <span className="text-xs text-slate-500">
                Showing {previewSessionsFiltered.length} of {preview.preview_sessions.length} preserved blocks
              </span>
            </div>

            <div className="table-wrapper max-h-64 rounded-lg border border-slate-200" tabIndex={0} role="region" aria-label="Extracted sessions preview">
              <table className="w-full border-separate border-spacing-0 text-left text-xs">
                <thead className="sticky top-0 bg-slate-100">
                  <tr>
                    <th className="border-b border-slate-200 px-3 py-2">Div</th>
                    <th className="border-b border-slate-200 px-3 py-2">Day / Slot</th>
                    <th className="border-b border-slate-200 px-3 py-2">Type</th>
                    <th className="border-b border-slate-200 px-3 py-2">Batch</th>
                    <th className="border-b border-slate-200 px-3 py-2">Subject</th>
                    <th className="border-b border-slate-200 px-3 py-2">Faculty</th>
                    <th className="border-b border-slate-200 px-3 py-2">Room</th>
                  </tr>
                </thead>
                <tbody>
                  {previewSessionsFiltered.slice(0, 120).map((s) => (
                    <tr key={s.id} className="hover:bg-slate-50">
                      <td className="border-b border-slate-100 px-3 py-1.5 font-semibold">{s.division_name}</td>
                      <td className="border-b border-slate-100 px-3 py-1.5 font-mono">
                        {s.day_name} P{s.start_period}{s.duration_periods === 2 ? `-P${s.start_period + 1}` : ""}
                      </td>
                      <td className="border-b border-slate-100 px-3 py-1.5">{s.session_type}</td>
                      <td className="border-b border-slate-100 px-3 py-1.5">{s.practical_group_name || "—"}</td>
                      <td className="border-b border-slate-100 px-3 py-1.5 font-medium">
                        {s.custom_label || s.subject_short_name}
                      </td>
                      <td className="border-b border-slate-100 px-3 py-1.5 font-mono">{s.display_faculty_code}</td>
                      <td className="border-b border-slate-100 px-3 py-1.5 font-mono">{s.room_code}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {canEdit && (
              <div className="flex flex-wrap items-end justify-between gap-4 border-t border-slate-200 pt-4 text-xs">
                <div className="flex flex-wrap items-center gap-4">
                  <div>
                    <label htmlFor="import-version-name" className="mb-1 block font-semibold text-slate-700">
                      Saved Version Name
                    </label>
                    <input
                      id="import-version-name"
                      value={versionName}
                      onChange={(e) => setVersionName(e.target.value)}
                      className="w-64 rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </div>
                  <label className="inline-flex items-center gap-1.5 font-medium text-slate-700">
                    <input
                      type="checkbox"
                      checked={preserveExact}
                      onChange={(e) => setPreserveExact(e.target.checked)}
                      className="h-3.5 w-3.5"
                    />
                    Preserve exact arrangement (never auto-rearrange)
                  </label>
                  <label className="inline-flex items-center gap-1.5 font-medium text-slate-700">
                    <input
                      type="checkbox"
                      checked={createBeBatches}
                      onChange={(e) => setCreateBeBatches(e.target.checked)}
                      className="h-3.5 w-3.5"
                    />
                    Keep BE Rotating Fixed Batches (B1–B3)
                  </label>
                </div>

                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleCommit(false)}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E3A5F] px-4 py-2 font-semibold text-white hover:bg-[#152943] disabled:opacity-50"
                  >
                    <Save className="h-3.5 w-3.5" /> Save as Imported Draft
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
