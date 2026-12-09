"use client";

import { useState } from "react";
import { AlertTriangle, CheckCircle2, FileSpreadsheet, Lock, RefreshCw, ShieldCheck, Unlock, Upload } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";
import { CurriculumVerificationState, VerificationRow } from "@/types/timetable";

interface AcademicVerificationPanelProps {
  verificationState: CurriculumVerificationState | null;
  canEdit: boolean;
  onNotify: (msg: string) => void;
  onRefresh: () => Promise<void>;
  onOpenBuilder?: () => void;
}

export function AcademicVerificationPanel({
  verificationState,
  canEdit,
  onNotify,
  onRefresh,
  onOpenBuilder,
}: AcademicVerificationPanelProps) {
  const [filterClass, setFilterClass] = useState<string>("ALL");
  const [filterKind, setFilterKind] = useState<string>("ALL");
  const [busy, setBusy] = useState(false);
  const [comparisonMeta, setComparisonMeta] = useState<any>(null);
  const [handmadeFile, setHandmadeFile] = useState<File | null>(null);
  const [generatedFile, setGeneratedFile] = useState<File | null>(null);
  const [editingKey, setEditingKey] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState<{ faculty_code: string; lec_hours: number; pr_hours: number }>({
    faculty_code: "",
    lec_hours: 0,
    pr_hours: 0,
  });

  if (!verificationState) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-6 text-xs text-slate-600">
        Loading curriculum verification dataset...
      </div>
    );
  }

  const { verification, constraint_policy, rows, summary, capacity_impact } = verificationState;
  const isApproved = verification.status === "APPROVED";

  const filteredRows = rows.filter((r) => {
    if (filterClass !== "ALL" && r.division_name !== filterClass) return false;
    if (filterKind === "PENDING" && r.status === "CONFIRMED") return false;
    if (filterKind === "DISCREPANCY" && r.classification === "CONFIRMED") return false;
    if (filterKind === "MISSING" && r.classification !== "MISSING") return false;
    return true;
  });

  const handleExtractCompare = async (useUploads = false) => {
    setBusy(true);
    try {
      const form = new FormData();
      if (useUploads && handmadeFile) form.append("handmade_file", handmadeFile);
      if (useUploads && generatedFile) form.append("generated_file", generatedFile);
      const res = await apiFetch("/curriculum/extract-compare", {
        method: "POST",
        body: useUploads && (handmadeFile || generatedFile) ? form : undefined,
      });
      setComparisonMeta(res);
      await onRefresh();
      onNotify(
        `Extracted ${res.summary.total_entries} entries (${res.summary.confirmed_count} confirmed, ${res.summary.missing_count} missing legend/source, ${res.summary.discrepancy_count} discrepancies).`,
      );
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Extraction failed");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveRowEdit = async (row: VerificationRow) => {
    setBusy(true);
    try {
      await apiFetch(`/curriculum/verification/rows/${encodeURIComponent(row.row_key)}`, {
        method: "PATCH",
        body: JSON.stringify({
          faculty_code: editDraft.faculty_code,
          lec_hours: editDraft.lec_hours,
          pr_hours: editDraft.pr_hours,
          status: "CONFIRMED",
        }),
      });
      setEditingKey(null);
      await onRefresh();
      onNotify(`Confirmed ${row.division_name} ${row.short_name}.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Update failed");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmSingle = async (rowKey: string) => {
    setBusy(true);
    try {
      await apiFetch("/curriculum/verification/approve", {
        method: "POST",
        body: JSON.stringify({ row_keys: [rowKey] }),
      });
      await onRefresh();
      onNotify("Confirmed individual entry.");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to confirm row");
    } finally {
      setBusy(false);
    }
  };

  const handleApproveComplete = async () => {
    setBusy(true);
    try {
      await apiFetch("/curriculum/verification/approve", {
        method: "POST",
        body: JSON.stringify({ row_keys: [], constraint_policy }),
      });
      await onRefresh();
      onNotify("Academic Load & Curriculum Approved! Manual Timetable Builder is now unlocked.");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to approve curriculum");
    } finally {
      setBusy(false);
    }
  };

  const handleTogglePolicy = async (key: keyof typeof constraint_policy) => {
    if (!canEdit || key === "morning_periods") return;
    setBusy(true);
    try {
      const updated = { ...constraint_policy, [key]: !constraint_policy[key] };
      await apiFetch("/curriculum/constraints", {
        method: "PUT",
        body: JSON.stringify(updated),
      });
      await onRefresh();
      onNotify("Updated realistic scheduling constraint policy.");
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to update constraint policy");
    } finally {
      setBusy(false);
    }
  };

  const handleResetVerification = async () => {
    setBusy(true);
    try {
      await apiFetch("/curriculum/verification/reset", { method: "POST" });
      await onRefresh();
      onNotify("Curriculum returned to Pending Review state.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Status Banner */}
      <div
        className={`flex flex-wrap items-center justify-between gap-4 rounded-xl border p-5 shadow-xs ${
          isApproved ? "border-emerald-300 bg-emerald-50/70" : "border-amber-300 bg-amber-50/80"
        }`}
      >
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            {isApproved ? (
              <ShieldCheck className="h-5 w-5 text-emerald-700" />
            ) : (
              <Lock className="h-5 w-5 text-amber-700" />
            )}
            <h2 className="text-base font-bold text-[#1E3A5F]">
              Academic Load &amp; Curriculum Verification (Mandatory Pre-Builder Check)
            </h2>
            <StatusBadge status={isApproved ? "COMPLETE" : "PENDING VERIFICATION"} />
          </div>
          <p className="text-xs text-slate-700">
            Side-by-side verification of <strong>Current Master Timetable.xlsx</strong> (saved separately as{" "}
            <code className="rounded bg-white px-1 py-0.5 font-semibold">v1_org</code>) vs{" "}
            <strong>ENTC_Master_Timetable.xlsx</strong> (<code className="rounded bg-white px-1 py-0.5 font-semibold">v1</code>) and faculty workload records.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {canEdit && (
            <>
              <button
                type="button"
                disabled={busy}
                onClick={() => handleExtractCompare(false)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 font-semibold text-slate-700 hover:bg-slate-50"
              >
                <RefreshCw className="h-3.5 w-3.5" /> Re-Extract Reference Pair
              </button>
              {!isApproved ? (
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleApproveComplete}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-4 py-2 font-semibold text-white hover:bg-emerald-800 shadow-xs"
                >
                  <CheckCircle2 className="h-4 w-4" /> Approve Complete Academic Load
                </button>
              ) : (
                <>
                  {onOpenBuilder && (
                    <button
                      type="button"
                      onClick={onOpenBuilder}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E3A5F] px-4 py-2 font-semibold text-white hover:bg-[#152943]"
                    >
                      <Unlock className="h-3.5 w-3.5" /> Open Manual Builder
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleResetVerification}
                    className="rounded-lg border border-amber-300 bg-white px-3 py-2 font-semibold text-amber-800 hover:bg-amber-100"
                  >
                    Re-Open Review
                  </button>
                </>
              )}
            </>
          )}
        </div>
      </div>

      {/* Step 1: Workbook Upload / Re-Comparison */}
      {canEdit && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
          <div className="font-bold text-[#1E3A5F] flex items-center gap-1.5">
            <FileSpreadsheet className="h-4 w-4" /> Step 1 — Compare Reference or Newly Uploaded Workbooks
          </div>
          <div className="mt-3 flex flex-wrap items-end gap-3">
            <label className="block">
              <span className="font-semibold text-slate-700">Handmade / Current Excel</span>
              <input
                type="file"
                accept=".xlsx"
                onChange={(e) => setHandmadeFile(e.target.files?.[0] || null)}
                className="mt-1 block rounded border border-slate-300 px-2 py-1 text-xs"
              />
            </label>
            <label className="block">
              <span className="font-semibold text-slate-700">Generated Reference Excel</span>
              <input
                type="file"
                accept=".xlsx"
                onChange={(e) => setGeneratedFile(e.target.files?.[0] || null)}
                className="mt-1 block rounded border border-slate-300 px-2 py-1 text-xs"
              />
            </label>
            <button
              type="button"
              disabled={busy || (!handmadeFile && !generatedFile)}
              onClick={() => handleExtractCompare(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E3A5F] px-3 py-2 font-semibold text-white hover:bg-[#152943] disabled:opacity-40"
            >
              <Upload className="h-3.5 w-3.5" /> Compare Uploaded Workbooks
            </button>
          </div>
        </div>
      )}

      {/* KPIs + Discrepancy Highlights */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {[
          { label: "Extracted Items", val: summary.total, tone: "text-[#1E3A5F]" },
          { label: "Confirmed Matches", val: summary.confirmed, tone: "text-emerald-700" },
          { label: "Discrepancies", val: summary.conflicting, tone: "text-amber-700" },
          { label: "Missing / Legend Gaps", val: summary.missing, tone: "text-purple-700" },
          { label: "Pending Review", val: summary.pending, tone: "text-rose-700" },
        ].map((k) => (
          <div key={k.label} className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <div className="text-[11px] font-medium text-slate-500">{k.label}</div>
            <div className={`mt-1 text-2xl font-bold ${k.tone}`}>{k.val}</div>
          </div>
        ))}
      </div>

      {/* Pending Curriculum Questions */}
      <div className="grid gap-3 md:grid-cols-2">
        {(comparisonMeta?.pending_questions || [
          {
            id: "apt",
            title: "Aptitude Training (Absent from Handmade Legend)",
            detail: "Appears 5h/wk in SE-A and 5h/wk in SE-B (P1–P6) in Current Master Timetable.xlsx with no faculty listed; absent from generated timetable.",
            suggestion: "Preserved in v1_org; configure or assign trainer in Subject & Curriculum Manager if desired in new timetables.",
          },
          {
            id: "ml_mar",
            title: "ML vs Marathi (MAR) & SE Hours Deltas",
            detail: "Handmade has ML (PG SA1–3; AOV SB1–3) + omits ESD TH; BE uses rotating B1–B3 batches + 8h Project Phase + 6h DM.",
            suggestion: "Verified rows preserve authentic load sheet without silently overwriting approved hours.",
          },
        ]).map((q: any) => (
          <div key={q.id} className="rounded-xl border border-amber-200 bg-amber-50/50 p-3.5 text-xs">
            <div className="font-bold text-amber-950 flex items-center gap-1.5">
              <AlertTriangle className="h-3.5 w-3.5 text-amber-700" /> {q.title}
            </div>
            <p className="mt-1 text-slate-700">{q.detail}</p>
            <p className="mt-1 text-[11px] font-medium text-amber-900">Advisory: {q.suggestion}</p>
          </div>
        ))}
      </div>

      {/* Step 3: Editable Verification Comparison Table */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-bold text-[#1E3A5F]">Step 3 — Editable Academic Load &amp; Comparison Table</h3>
            <p className="text-xs text-slate-500">
              Inspect confirmed, inferred, missing, and conflicting entries directly. Confirm individual rows or approve all.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 text-xs">
            <select
              aria-label="Filter by class"
              value={filterClass}
              onChange={(e) => setFilterClass(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5"
            >
              <option value="ALL">All Classes</option>
              {["SE-A", "SE-B", "TE-A", "TE-B", "BE"].map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
            <select
              aria-label="Filter by status"
              value={filterKind}
              onChange={(e) => setFilterKind(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5"
            >
              <option value="ALL">All Classifications ({rows.length})</option>
              <option value="PENDING">Pending Only ({summary.pending})</option>
              <option value="DISCREPANCY">Discrepancies / Inferred</option>
              <option value="MISSING">Missing From Legend / Other File</option>
            </select>
          </div>
        </div>

        <div className="table-wrapper rounded-lg border border-slate-200" tabIndex={0} role="region" aria-label="Editable academic load verification table">
          <table className="w-full border-separate border-spacing-0 text-left text-xs">
            <thead className="sticky top-0 bg-slate-100">
              <tr>
                {["Class", "Subject", "Handmade vs Generated", "Faculty", "Lec/wk", "PR/wk", "Labs", "Status", "Action"].map((h) => (
                  <th key={h} scope="col" className="border-b border-slate-200 px-3 py-2 font-semibold">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filteredRows.map((row) => {
                const isEd = editingKey === row.row_key;
                return (
                  <tr key={row.row_key} className="hover:bg-slate-50 align-top">
                    <th scope="row" className="border-b border-slate-100 px-3 py-2 font-bold text-[#1E3A5F]">
                      {row.division_name}
                    </th>
                    <td className="border-b border-slate-100 px-3 py-2">
                      <div className="font-semibold text-slate-900">{row.subject_name}</div>
                      <div className="text-[10px] text-slate-500">Abbr: {row.short_name}</div>
                      <div className="mt-0.5 text-[10px] text-slate-600">{row.notes}</div>
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2 text-[11px] font-mono">
                      <div>H: {row.handmade_lec_hours}L ({row.handmade_lec_p7} P7) / {row.handmade_pr_hours}P×{row.handmade_batches}</div>
                      <div className="text-slate-500">G: {row.generated_lec_hours}L / {row.generated_pr_hours}P×{row.generated_batches}</div>
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2">
                      {isEd ? (
                        <>
                          <input
                            type="text"
                            list="verification-faculty-options"
                            value={editDraft.faculty_code}
                            onChange={(e) => setEditDraft((d) => ({ ...d, faculty_code: e.target.value }))}
                            className="w-24 rounded border border-slate-300 px-1.5 py-1 text-xs"
                          />
                          <datalist id="verification-faculty-options">
                            <option value="NONE">NONE — External / Non-Department Faculty</option>
                          </datalist>
                        </>
                      ) : (
                        <span className="font-semibold text-slate-800">{row.faculty_code}</span>
                      )}
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2 font-mono">
                      {isEd ? (
                        <input
                          type="number"
                          min={0}
                          max={20}
                          value={editDraft.lec_hours}
                          onChange={(e) => setEditDraft((d) => ({ ...d, lec_hours: Number(e.target.value) }))}
                          className="w-14 rounded border border-slate-300 px-1.5 py-1 text-xs"
                        />
                      ) : (
                        row.lec_hours
                      )}
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2 font-mono">
                      {isEd ? (
                        <input
                          type="number"
                          min={0}
                          max={20}
                          value={editDraft.pr_hours}
                          onChange={(e) => setEditDraft((d) => ({ ...d, pr_hours: Number(e.target.value) }))}
                          className="w-14 rounded border border-slate-300 px-1.5 py-1 text-xs"
                        />
                      ) : (
                        row.pr_hours
                      )}
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2 text-[11px] text-slate-600">
                      {row.lab_preferences || "-"}
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2">
                      <div className="flex flex-col gap-1">
                        <span
                          className={`inline-block rounded-full px-2 py-0.5 text-[10px] font-bold w-fit ${
                            row.classification === "CONFIRMED"
                              ? "bg-emerald-100 text-emerald-800"
                              : row.classification === "MISSING"
                                ? "bg-purple-100 text-purple-800"
                                : "bg-amber-100 text-amber-800"
                          }`}
                        >
                          {row.classification}
                        </span>
                        <StatusBadge status={row.status === "CONFIRMED" ? "COMPLETE" : "PENDING"} />
                      </div>
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2 whitespace-nowrap">
                      {canEdit && (
                        isEd ? (
                          <div className="flex gap-1">
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleSaveRowEdit(row)}
                              className="rounded bg-emerald-700 px-2 py-1 text-[10px] font-semibold text-white"
                            >
                              Save
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingKey(null)}
                              className="rounded border border-slate-300 px-2 py-1 text-[10px]"
                            >
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <div className="flex gap-1">
                            <button
                              type="button"
                              onClick={() => {
                                setEditingKey(row.row_key);
                                setEditDraft({ faculty_code: row.faculty_code, lec_hours: row.lec_hours, pr_hours: row.pr_hours });
                              }}
                              className="rounded border border-slate-300 bg-white px-2 py-1 text-[10px] font-semibold hover:bg-slate-50"
                            >
                              Edit
                            </button>
                            {row.status !== "CONFIRMED" && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => handleConfirmSingle(row.row_key)}
                                className="rounded bg-[#1E3A5F] px-2 py-1 text-[10px] font-semibold text-white"
                              >
                                Confirm
                              </button>
                            )}
                          </div>
                        )
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Step 4: Hard vs Soft Realistic Constraints + Capacity Check */}
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs text-xs">
          <h3 className="text-sm font-bold text-[#1E3A5F]">Hard vs Soft Constraint Policy (Configurable)</h3>
          <p className="mt-1 text-slate-500">
            Essential clashes stay Hard (RED). Scheduling structure rules can be tuned rather than causing impossible failures.
          </p>
          <div className="mt-3 space-y-2">
            {[
              ["enforce_faculty_clash", "Hard: Prevent simultaneous faculty double-booking"],
              ["enforce_lab_clash", "Hard: Prevent simultaneous laboratory double-booking"],
              ["enforce_classroom_clash", "Hard: Prevent simultaneous classroom double-booking"],
              ["enforce_max_2_practical_slots", "Hard: Max 2 practical slots per class per day"],
              ["enforce_min_3_lecture_mornings", "Hard: Min 3 lecture-only mornings per week (P1–P2)"],
              ["enforce_classroom_only_theory", "Hard: Keep lectures out of laboratory rooms"],
              ["enforce_lab_only_practical", "Restrict: Require laboratory rooms strictly for practicals (unchecked = Allow classrooms without warning)"],
              ["enforce_p7_outside_syllabus", "Hard: Keep P7 reserved strictly for activities (unchecked = Yellow warning)"],
            ].map(([key, label]) => (
              <label key={key} className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 px-3 py-2">
                <span className="font-medium text-slate-800">{label}</span>
                <input
                  type="checkbox"
                  disabled={!canEdit || busy}
                  checked={Boolean((constraint_policy as any)[key])}
                  onChange={() => handleTogglePolicy(key as any)}
                  className="h-4 w-4 accent-[#1E3A5F]"
                />
              </label>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs text-xs">
          <h3 className="text-sm font-bold text-[#1E3A5F]">Division Weekly Load vs P1–P6 Capacity (30h)</h3>
          <div className="mt-3 space-y-2.5">
            {capacity_impact.divisions.map((d) => (
              <div key={d.division_id} className="rounded-lg border border-slate-100 bg-slate-50 p-2.5">
                <div className="flex justify-between font-semibold">
                  <span>{d.division_name}</span>
                  <span className={d.exceeds_capacity ? "text-amber-700" : "text-emerald-700"}>
                    {d.lecture_hours}L + {d.practical_class_hours}P = {d.total_class_hours} / 30h
                  </span>
                </div>
                <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                  <div
                    className={`h-full ${d.exceeds_capacity ? "bg-amber-500" : "bg-emerald-600"}`}
                    style={{ width: `${Math.min(100, (d.total_class_hours / 30) * 100)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
