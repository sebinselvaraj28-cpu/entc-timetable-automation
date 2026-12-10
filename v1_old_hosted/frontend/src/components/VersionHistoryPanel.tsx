"use client";

import { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Copy,
  GitCompare,
  History,
  Pencil,
  Plus,
  Rocket,
  Trash2,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";
import { VersionProjection, VersionSummary } from "@/types/timetable";

interface VersionHistoryPanelProps {
  versions: VersionSummary[];
  activeVersionId: number;
  verificationApproved: boolean;
  canEdit: boolean;
  onNotify: (msg: string) => void;
  onSelectVersion: (versionId: number) => Promise<void>;
  onCompareVersions: (fromId: number, toId: number) => void;
  onRefresh: () => Promise<void>;
}

export function VersionHistoryPanel({
  versions,
  activeVersionId,
  verificationApproved,
  canEdit,
  onNotify,
  onSelectVersion,
  onCompareVersions,
  onRefresh,
}: VersionHistoryPanelProps) {
  const [busy, setBusy] = useState(false);

  // Dialog states
  const [blankOpen, setBlankOpen] = useState(false);
  const [blankName, setBlankName] = useState("Manual Timetable Draft");
  const blankRef = useRef<HTMLDialogElement | null>(null);

  const [renameTarget, setRenameTarget] = useState<VersionSummary | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const renameRef = useRef<HTMLDialogElement | null>(null);

  const [publishTarget, setPublishTarget] = useState<VersionSummary | null>(null);
  const publishRef = useRef<HTMLDialogElement | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<VersionSummary | null>(null);
  const deleteRef = useRef<HTMLDialogElement | null>(null);

  const activePublished = versions.find((v) => v.status === "PUBLISHED");

  useEffect(() => {
    const dlg = blankRef.current;
    if (!dlg) return;
    if (blankOpen && !dlg.open) dlg.showModal();
    if (!blankOpen && dlg.open) dlg.close();
  }, [blankOpen]);

  useEffect(() => {
    const dlg = renameRef.current;
    if (!dlg) return;
    if (renameTarget && !dlg.open) dlg.showModal();
    if (!renameTarget && dlg.open) dlg.close();
  }, [renameTarget]);

  useEffect(() => {
    const dlg = publishRef.current;
    if (!dlg) return;
    if (publishTarget && !dlg.open) dlg.showModal();
    if (!publishTarget && dlg.open) dlg.close();
  }, [publishTarget]);

  useEffect(() => {
    const dlg = deleteRef.current;
    if (!dlg) return;
    if (deleteTarget && !dlg.open) dlg.showModal();
    if (!deleteTarget && dlg.open) dlg.close();
  }, [deleteTarget]);

  const handleDuplicate = async (v: VersionSummary) => {
    setBusy(true);
    try {
      const dup = await apiFetch<VersionProjection>(
        `/timetable/versions/${v.id}/duplicate`,
        {
          method: "POST",
          body: JSON.stringify({ name: `${v.name} (Copy)` }),
        },
      );
      await onRefresh();
      await onSelectVersion(dup.version.id);
      onNotify(`Duplicated v${v.version_number} -> ${dup.version.name}.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to duplicate version");
    } finally {
      setBusy(false);
    }
  };

  const handleMoveToPipeline = async (v: VersionSummary) => {
    setBusy(true);
    try {
      await apiFetch(`/timetable/versions/${v.id}/move-to-pipeline`, { method: "POST" });
      await onRefresh();
      onNotify(`Moved "${v.name}" (v${v.version_number}) to Pipeline for validation & preview.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed moving to pipeline");
    } finally {
      setBusy(false);
    }
  };

  const handleResumeEditing = async (v: VersionSummary) => {
    setBusy(true);
    try {
      await apiFetch(`/timetable/versions/${v.id}/resume-draft`, { method: "POST" });
      await onRefresh();
      await onSelectVersion(v.id);
      onNotify(`Returned "${v.name}" (v${v.version_number}) to Draft editing mode.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed resuming draft");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveDraft = async (v: VersionSummary) => {
    setBusy(true);
    try {
      await apiFetch(`/timetable/versions/${v.id}/save-draft`, { method: "POST", body: JSON.stringify({}) });
      await onRefresh();
      onNotify(`Saved checkpoint for "${v.name}" (v${v.version_number}) in Draft.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Save draft failed");
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async (v: VersionSummary) => {
    setBusy(true);
    try {
      await apiFetch(`/timetable/versions/${v.id}/approve`, { method: "POST" });
      await onRefresh();
      onNotify(`Marked ${v.name} (v${v.version_number}) as APPROVED.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Approval failed");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmPublish = async () => {
    if (!publishTarget) return;
    setBusy(true);
    try {
      await apiFetch(`/timetable/versions/${publishTarget.id}/publish`, { method: "POST" });
      setPublishTarget(null);
      await onRefresh();
      await onSelectVersion(publishTarget.id);
      onNotify(`Published ${publishTarget.name} (v${publishTarget.version_number}) as active timetable.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Publish failed");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setBusy(true);
    try {
      await apiFetch(`/timetable/versions/${deleteTarget.id}`, { method: "DELETE" });
      const wasActive = deleteTarget.id === activeVersionId;
      setDeleteTarget(null);
      await onRefresh();
      if (wasActive && activePublished) {
        await onSelectVersion(activePublished.id);
      }
      onNotify(`Deleted working version "${deleteTarget.name}".`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div>
          <h2 className="text-base font-bold text-[#1E3A5F] flex items-center gap-2">
            <History className="h-4 w-4" /> Saved Timetable Versions &amp; Publishing Protection
          </h2>
          <p className="mt-1 text-xs text-slate-600">
            Manage generated, imported, and manual timetable versions cleanly. Existing active published timetables require explicit confirmation before replacement.
          </p>
        </div>
        {canEdit && (
          <button
            type="button"
            disabled={!verificationApproved || busy}
            onClick={() => {
              setBlankName(`Manual Timetable v${versions.length + 1}`);
              setBlankOpen(true);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E3A5F] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#152943] disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" /> New Blank Timetable
          </button>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div
          className="table-wrapper rounded-lg border border-slate-200"
          tabIndex={0}
          role="region"
          aria-label="Timetable versions table"
        >
          <table className="w-full min-w-[960px] border-separate border-spacing-0 text-left text-xs">
            <thead className="sticky top-0 bg-slate-100">
              <tr>
                <th className="border-b border-slate-200 px-3 py-2">Ver</th>
                <th className="border-b border-slate-200 px-3 py-2">Name</th>
                <th className="border-b border-slate-200 px-3 py-2">Status</th>
                <th className="border-b border-slate-200 px-3 py-2">Origin Type</th>
                <th className="border-b border-slate-200 px-3 py-2">Scheduled</th>
                <th className="border-b border-slate-200 px-3 py-2">Hard Errors</th>
                <th className="border-b border-slate-200 px-3 py-2">Unscheduled</th>
                <th className="border-b border-slate-200 px-3 py-2">Actions</th>
              </tr>
            </thead>
            <tbody>
              {versions.map((v) => {
                const isSelected = v.id === activeVersionId;
                return (
                  <tr key={v.id} className={isSelected ? "bg-sky-50/60" : "hover:bg-slate-50"}>
                    <td className="border-b border-slate-100 px-3 py-2.5 font-mono font-bold text-[#1E3A5F]">
                      v{v.version_number}
                      {isSelected && (
                        <span className="ml-1.5 rounded bg-[#1E3A5F] px-1.5 py-0.5 text-[9px] text-white">
                          OPEN
                        </span>
                      )}
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2.5 font-semibold text-slate-900">
                      {v.name}
                      {v.is_approved && (
                        <span className="ml-2 rounded bg-emerald-100 px-1.5 py-0.5 text-[9px] font-bold text-emerald-800">
                          APPROVED
                        </span>
                      )}
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2.5">
                      <StatusBadge status={v.status} />
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2.5">
                      <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-700">
                        {v.version_type}
                      </span>
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2.5 font-mono">
                      {v.total_scheduled_hours}h
                    </td>
                    <td
                      className={`border-b border-slate-100 px-3 py-2.5 font-mono font-bold ${
                        v.hard_conflicts_count === 0 ? "text-emerald-700" : "text-rose-700"
                      }`}
                    >
                      {v.hard_conflicts_count}
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2.5 font-mono text-amber-700">
                      {v.total_unscheduled_hours}h
                    </td>
                    <td className="border-b border-slate-100 px-3 py-2.5">
                      <div className="flex flex-wrap gap-1.5">
                        <button
                          type="button"
                          onClick={() => onSelectVersion(v.id)}
                          className="rounded border border-[#1E3A5F] px-2 py-1 text-[11px] font-semibold text-[#1E3A5F] hover:bg-sky-50"
                        >
                          Open
                        </button>
                        {activeVersionId !== v.id && (
                          <button
                            type="button"
                            onClick={() => onCompareVersions(v.id, activeVersionId)}
                            className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                          >
                            <GitCompare className="h-3 w-3" /> Compare
                          </button>
                        )}
                        {canEdit && (
                          <>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleDuplicate(v)}
                              className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                            >
                              <Copy className="h-3 w-3" /> Duplicate
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => {
                                setRenameTarget(v);
                                setRenameValue(v.name);
                              }}
                              className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                            >
                              <Pencil className="h-3 w-3" /> Rename
                            </button>
                            {v.status === "DRAFT" && (
                              <>
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => handleSaveDraft(v)}
                                  className="inline-flex items-center gap-1 rounded border border-sky-300 bg-sky-50 px-2 py-1 text-[11px] font-semibold text-sky-800 hover:bg-sky-100"
                                >
                                  Save Draft
                                </button>
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => handleMoveToPipeline(v)}
                                  className="inline-flex items-center gap-1 rounded border border-indigo-300 bg-indigo-50 px-2 py-1 text-[11px] font-semibold text-indigo-800 hover:bg-indigo-100"
                                >
                                  Move to Pipeline
                                </button>
                              </>
                            )}
                            {v.status === "PIPELINE" && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => handleResumeEditing(v)}
                                className="inline-flex items-center gap-1 rounded border border-amber-300 bg-amber-50 px-2 py-1 text-[11px] font-semibold text-amber-900 hover:bg-amber-100"
                              >
                                Resume Editing
                              </button>
                            )}
                            {!v.is_approved && v.hard_conflicts_count === 0 && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => handleApprove(v)}
                                className="inline-flex items-center gap-1 rounded border border-emerald-300 bg-emerald-50 px-2 py-1 text-[11px] font-semibold text-emerald-800 hover:bg-emerald-100"
                              >
                                <CheckCircle2 className="h-3 w-3" /> Approve
                              </button>
                            )}
                            {v.status !== "PUBLISHED" && (
                              <button
                                type="button"
                                disabled={busy || v.hard_conflicts_count > 0}
                                onClick={() => setPublishTarget(v)}
                                className="inline-flex items-center gap-1 rounded bg-emerald-600 px-2 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700 disabled:opacity-40"
                              >
                                <Rocket className="h-3 w-3" /> Publish
                              </button>
                            )}
                            {v.status !== "PUBLISHED" && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => setDeleteTarget(v)}
                                aria-label={`Delete version ${v.name}`}
                                className="rounded border border-rose-200 px-2 py-1 text-rose-700 hover:bg-rose-50"
                              >
                                <Trash2 className="h-3 w-3" />
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Create Blank Draft Dialog */}
      <dialog
        ref={blankRef}
        onClose={() => setBlankOpen(false)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setBlankOpen(false);
        }}
        className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl"
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            try {
              const created = await apiFetch<VersionProjection>("/timetable/versions/blank", {
                method: "POST",
                body: JSON.stringify({ name: blankName }),
              });
              setBlankOpen(false);
              await onRefresh();
              await onSelectVersion(created.version.id);
              onNotify(`Created blank draft ${created.version.name}.`);
            } catch (err) {
              onNotify(err instanceof Error ? err.message : "Failed to create blank draft");
            } finally {
              setBusy(false);
            }
          }}
          className="space-y-4"
        >
          <h3 className="text-base font-bold text-[#1E3A5F]">New Blank Timetable Draft</h3>
          <div>
            <label htmlFor="vh-blank-name" className="mb-1 block text-xs font-semibold text-slate-700">
              Version Name
            </label>
            <input
              id="vh-blank-name"
              required
              value={blankName}
              onChange={(e) => setBlankName(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setBlankOpen(false)} className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold">
              Cancel
            </button>
            <button type="submit" disabled={busy} className="rounded-lg bg-[#1E3A5F] px-3.5 py-1.5 text-xs font-semibold text-white">
              Create Blank
            </button>
          </div>
        </form>
      </dialog>

      {/* Rename Dialog */}
      <dialog
        ref={renameRef}
        onClose={() => setRenameTarget(null)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setRenameTarget(null);
        }}
        className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl"
      >
        {renameTarget && (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setBusy(true);
              try {
                await apiFetch(`/timetable/versions/${renameTarget.id}/rename`, {
                  method: "PATCH",
                  body: JSON.stringify({ name: renameValue }),
                });
                setRenameTarget(null);
                await onRefresh();
                onNotify(`Renamed v${renameTarget.version_number} to "${renameValue}".`);
              } catch (err) {
                onNotify(err instanceof Error ? err.message : "Rename failed");
              } finally {
                setBusy(false);
              }
            }}
            className="space-y-4"
          >
            <h3 className="text-base font-bold text-[#1E3A5F]">Rename v{renameTarget.version_number}</h3>
            <div>
              <label htmlFor="vh-rename-input" className="mb-1 block text-xs font-semibold text-slate-700">
                Version Name
              </label>
              <input
                id="vh-rename-input"
                required
                value={renameValue}
                onChange={(e) => setRenameValue(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setRenameTarget(null)} className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold">
                Cancel
              </button>
              <button type="submit" disabled={busy} className="rounded-lg bg-[#1E3A5F] px-3.5 py-1.5 text-xs font-semibold text-white">
                Save Name
              </button>
            </div>
          </form>
        )}
      </dialog>

      {/* Publish Confirmation Dialog */}
      <dialog
        ref={publishRef}
        onClose={() => setPublishTarget(null)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setPublishTarget(null);
        }}
        className="w-full max-w-md rounded-2xl border border-emerald-300 bg-white p-6 shadow-2xl"
      >
        {publishTarget && (
          <div className="space-y-4">
            <h3 className="text-base font-bold text-[#1E3A5F]">Confirm Publish Replacement</h3>
            <p className="text-xs text-slate-600">
              Publish <strong>{publishTarget.name} (v{publishTarget.version_number})</strong> as the live active timetable?
              {activePublished && activePublished.id !== publishTarget.id
                ? ` Existing active v${activePublished.version_number} (${activePublished.name}) will move cleanly to ARCHIVED history.`
                : ""}
            </p>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setPublishTarget(null)} className="rounded-lg border border-slate-300 px-3.5 py-1.5 text-xs font-semibold">
                Cancel
              </button>
              <button type="button" disabled={busy} onClick={handleConfirmPublish} className="rounded-lg bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white">
                Confirm Publish
              </button>
            </div>
          </div>
        )}
      </dialog>

      {/* Delete Draft Confirmation Dialog */}
      <dialog
        ref={deleteRef}
        onClose={() => setDeleteTarget(null)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setDeleteTarget(null);
        }}
        className="w-full max-w-sm rounded-2xl border border-rose-300 bg-white p-6 shadow-2xl"
      >
        {deleteTarget && (
          <div className="space-y-4">
            <h3 className="text-base font-bold text-rose-800">Delete Working Draft?</h3>
            <p className="text-xs text-slate-600">
              Remove <strong>{deleteTarget.name} (v{deleteTarget.version_number})</strong> permanently? Active published timetables cannot be deleted.
            </p>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setDeleteTarget(null)} className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold">
                Keep
              </button>
              <button type="button" disabled={busy} onClick={handleConfirmDelete} className="rounded-lg bg-rose-600 px-3.5 py-1.5 text-xs font-semibold text-white">
                Delete Version
              </button>
            </div>
          </div>
        )}
      </dialog>
    </div>
  );
}
