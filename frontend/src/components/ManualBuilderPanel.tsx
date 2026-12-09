"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Blocks,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  Layers,
  Link2,
  Pencil,
  Plus,
  Redo2,
  Rocket,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Undo2,
  X,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";
import { GridRowSpec, TimetableGrid } from "@/components/TimetableGrid";
import {
  BuilderPaletteItem,
  BuilderPaletteResponse,
  ConstraintPolicy,
  CurriculumVerificationState,
  MoveValidationResult,
  ScheduledSessionItem,
  VersionProjection,
  VersionSummary,
} from "@/types/timetable";

interface ManualBuilderPanelProps {
  projection: VersionProjection | null;
  versions: VersionSummary[];
  verificationState: CurriculumVerificationState | null;
  canEdit: boolean;
  onNotify: (msg: string) => void;
  onVersionSelected: (versionId: number) => Promise<void>;
  onProjectionUpdated: (proj: VersionProjection) => void;
  onRefresh: () => Promise<void>;
  onSelectSession: (session: ScheduledSessionItem) => void;
  onValidateDragTarget: (
    dragSession: ScheduledSessionItem,
    targetDay: number,
    targetPeriod: number,
    targetRoomId?: number,
  ) => Promise<MoveValidationResult | null>;
  onDropMove: (
    dragSession: ScheduledSessionItem,
    targetDay: number,
    targetPeriod: number,
    targetRoomId?: number,
  ) => Promise<void>;
  onQuickToggleLock: (session: ScheduledSessionItem) => Promise<void>;
  onUndo: () => Promise<void>;
  onRedo: () => Promise<void>;
  onOpenVerification: () => void;
  onOpenSubjects: () => void;
}

export function ManualBuilderPanel({
  projection,
  versions,
  verificationState,
  canEdit,
  onNotify,
  onVersionSelected,
  onProjectionUpdated,
  onRefresh,
  onSelectSession,
  onValidateDragTarget,
  onDropMove,
  onQuickToggleLock,
  onUndo,
  onRedo,
  onOpenVerification,
  onOpenSubjects,
}: ManualBuilderPanelProps) {
  const [palette, setPalette] = useState<BuilderPaletteResponse | null>(null);
  const [loadingPalette, setLoadingPalette] = useState(false);
  const [activeDivId, setActiveDivId] = useState<number>(0);
  const [paletteSearch, setPaletteSearch] = useState("");
  const [collapsedCats, setCollapsedCats] = useState<Record<string, boolean>>({});
  const [selectedPaletteItem, setSelectedPaletteItem] = useState<BuilderPaletteItem | null>(null);
  const [draggingPaletteItem, setDraggingPaletteItem] = useState<BuilderPaletteItem | null>(null);

  // Builder options
  const [coordinatedMode, setCoordinatedMode] = useState(true);
  const [splitMode, setSplitMode] = useState<"FULL" | "SPLIT_PART1" | "SPLIT_PART2">("FULL");
  const [pendingSplitGroupId, setPendingSplitGroupId] = useState<string>("");
  const [selectedRoomId, setSelectedRoomId] = useState<number>(0);
  const [selectedFacultyId, setSelectedFacultyId] = useState<string>("AUTO");
  const [selectedBatchId, setSelectedBatchId] = useState<number>(0);
  const [allowP7, setAllowP7] = useState(true);
  const [showConstraintsBar, setShowConstraintsBar] = useState(false);
  const [discardOpen, setDiscardOpen] = useState(false);
  const discardDialogRef = useRef<HTMLDialogElement | null>(null);

  // Assisted feedback & over-allocation confirmation
  const [placementFeedback, setPlacementFeedback] = useState<{
    status: string;
    message: string;
    item: BuilderPaletteItem;
    targetDay: number;
    targetPeriod: number;
    validation?: MoveValidationResult;
  } | null>(null);
  const [pendingOverAlloc, setPendingOverAlloc] = useState<{
    item: BuilderPaletteItem;
    targetDay: number;
    targetPeriod: number;
    message: string;
  } | null>(null);
  const overAllocDialogRef = useRef<HTMLDialogElement | null>(null);

  // Blank draft & publish / rename / duplicate dialogs
  const [newBlankOpen, setNewBlankOpen] = useState(false);
  const [blankName, setBlankName] = useState("Manual Timetable Draft");
  const [blankNotes, setBlankNotes] = useState("");
  const blankDialogRef = useRef<HTMLDialogElement | null>(null);

  const [renameOpen, setRenameOpen] = useState(false);
  const [renameText, setRenameText] = useState("");
  const renameDialogRef = useRef<HTMLDialogElement | null>(null);

  const [publishConfirmOpen, setPublishConfirmOpen] = useState(false);
  const publishDialogRef = useRef<HTMLDialogElement | null>(null);
  const [busy, setBusy] = useState(false);

  const isVerified = verificationState?.verification.status === "APPROVED";
  const currentVersion = projection?.version;
  const activePublished = versions.find((v) => v.status === "PUBLISHED");

  useEffect(() => {
    if (projection && projection.divisions.length > 0 && !activeDivId) {
      setActiveDivId(projection.divisions[0].id);
    }
  }, [projection, activeDivId]);

  const loadPalette = useCallback(async () => {
    if (!projection) return;
    setLoadingPalette(true);
    try {
      const data = await apiFetch<BuilderPaletteResponse>(
        `/curriculum/palette?version_id=${projection.version.id}`,
      );
      setPalette(data);
    } catch {
      // Non-fatal; projection alerts will surface
    } finally {
      setLoadingPalette(false);
    }
  }, [projection]);

  useEffect(() => {
    loadPalette();
  }, [loadPalette]);

  // Sync native <dialog> modals
  useEffect(() => {
    const dlg = overAllocDialogRef.current;
    if (!dlg) return;
    if (pendingOverAlloc && !dlg.open) dlg.showModal();
    if (!pendingOverAlloc && dlg.open) dlg.close();
  }, [pendingOverAlloc]);

  useEffect(() => {
    const dlg = blankDialogRef.current;
    if (!dlg) return;
    if (newBlankOpen && !dlg.open) dlg.showModal();
    if (!newBlankOpen && dlg.open) dlg.close();
  }, [newBlankOpen]);

  useEffect(() => {
    const dlg = renameDialogRef.current;
    if (!dlg) return;
    if (renameOpen && !dlg.open) dlg.showModal();
    if (!renameOpen && dlg.open) dlg.close();
  }, [renameOpen]);

  useEffect(() => {
    const dlg = publishDialogRef.current;
    if (!dlg) return;
    if (publishConfirmOpen && !dlg.open) dlg.showModal();
    if (!publishConfirmOpen && dlg.open) dlg.close();
  }, [publishConfirmOpen]);

  useEffect(() => {
    const dlg = discardDialogRef.current;
    if (!dlg) return;
    if (discardOpen && !dlg.open) dlg.showModal();
    if (!discardOpen && dlg.open) dlg.close();
  }, [discardOpen]);

  const activeDivision = useMemo(
    () => projection?.divisions.find((d) => d.id === activeDivId) || projection?.divisions[0] || null,
    [projection, activeDivId],
  );

  const isBlankStarter = Boolean(
    currentVersion &&
      currentVersion.version_type === "MANUAL" &&
      projection &&
      projection.sessions.length === 0,
  );

  const builderRows: GridRowSpec[] = useMemo(() => {
    if (!projection || !activeDivision) return [];
    return projection.days.map((dayName, dayIdx) => {
      const p7 =
        currentVersion?.version_type === "MANUAL"
          ? undefined
          : projection.p7_activities.find(
              (x) => x.division_id === activeDivision.id && x.day_of_week === dayIdx,
            );
      return {
        key: `builder-${activeDivision.id}-${dayIdx}`,
        title: dayName,
        subtitle: `${activeDivision.name} · Room ${activeDivision.home_room_code || "-"}`,
        divisionId: activeDivision.id,
        dayOfWeek: dayIdx,
        sessions: projection.sessions.filter(
          (s) => s.division_id === activeDivision.id && s.day_of_week === dayIdx,
        ),
        p7Title: p7?.title,
        p7Activity: p7,
      };
    });
  }, [projection, activeDivision, currentVersion?.version_type]);

  const buildPlacePayload = (
    item: BuilderPaletteItem,
    targetDay: number,
    targetPeriod: number,
    dryRun: boolean,
    confirmOverAllocation: boolean,
  ) => ({
    requirement_id: item.requirement_id,
    division_id: item.division_id || activeDivId,
    subject_id: item.subject_id,
    session_type: item.session_type,
    target_day: targetDay,
    target_period: targetPeriod,
    duration_periods:
      item.session_type === "PRACTICAL" && splitMode === "FULL" ? item.block_size : 1,
    practical_group_id: selectedBatchId > 0 ? selectedBatchId : (item.practical_group_id ?? null),
    place_coordinated:
      selectedBatchId > 0 || item.batch_scheduling_mode === "INDEPENDENT" ? false : coordinatedMode,
    room_id: selectedRoomId > 0 ? selectedRoomId : null,
    faculty_id:
      selectedFacultyId !== "AUTO" && selectedFacultyId !== "NONE" ? Number(selectedFacultyId) : null,
    display_faculty_code: selectedFacultyId === "NONE" ? "NONE" : null,
    split_mode: item.session_type === "PRACTICAL" ? splitMode : "FULL",
    split_group_id: splitMode === "SPLIT_PART2" && pendingSplitGroupId ? pendingSplitGroupId : null,
    allow_p7: allowP7 || targetPeriod === 7 || item.preferred_periods.includes(7),
    is_locked: false,
    confirm_over_allocation: confirmOverAllocation,
    dry_run: dryRun,
  });

  const handleValidatePaletteDrop = async (
    item: BuilderPaletteItem,
    targetDay: number,
    targetPeriod: number,
  ): Promise<MoveValidationResult | null> => {
    if (!projection) return null;
    try {
      const res = await apiFetch<{ validation: MoveValidationResult }>(
        `/timetable/versions/${projection.version.id}/place-block`,
        {
          method: "POST",
          body: JSON.stringify(buildPlacePayload(item, targetDay, targetPeriod, true, true)),
        },
      );
      return res.validation;
    } catch {
      return null;
    }
  };

  const executePlacement = async (
    item: BuilderPaletteItem,
    targetDay: number,
    targetPeriod: number,
    confirmOverAllocation = false,
  ) => {
    if (!projection) return;
    setBusy(true);
    try {
      // Check dry_run first so over_allocation prompts cleanly before 409
      if (!confirmOverAllocation) {
        const dryRes = await apiFetch<{
          validation: MoveValidationResult;
          over_allocation: boolean;
          over_allocation_message: string;
        }>(`/timetable/versions/${projection.version.id}/place-block`, {
          method: "POST",
          body: JSON.stringify(buildPlacePayload(item, targetDay, targetPeriod, true, false)),
        });

        if (!dryRes.validation.allowed) {
          setPlacementFeedback({
            status: "RED",
            message: dryRes.validation.summary_message,
            item,
            targetDay,
            targetPeriod,
            validation: dryRes.validation,
          });
          return;
        }
        if (dryRes.over_allocation) {
          setPendingOverAlloc({
            item,
            targetDay,
            targetPeriod,
            message: dryRes.over_allocation_message,
          });
          return;
        }
      }

      const res = await apiFetch<{
        validation: MoveValidationResult;
        placed_session_ids: number[];
        coordinated_count: number;
        over_allocation: boolean;
        over_allocation_message: string;
        projection?: VersionProjection;
      }>(`/timetable/versions/${projection.version.id}/place-block`, {
        method: "POST",
        body: JSON.stringify(
          buildPlacePayload(item, targetDay, targetPeriod, false, confirmOverAllocation),
        ),
      });

      if (res.projection) {
        onProjectionUpdated(res.projection);
        // Track split_group_id automatically when Part 1 of a 1+1 practical is placed
        if (item.session_type === "PRACTICAL" && splitMode === "SPLIT_PART1" && res.placed_session_ids.length > 0) {
          const placedObj = res.projection.sessions.find((s) => s.id === res.placed_session_ids[0]);
          if (placedObj?.split_group_id) {
            setPendingSplitGroupId(placedObj.split_group_id);
            setSplitMode("SPLIT_PART2");
            onNotify(
              `Placed Split Part 1/2 (${item.subject_short_name}). Now place Split Part 2/2 (${placedObj.split_group_id}) on another 1h slot.`,
            );
          }
        } else if (splitMode === "SPLIT_PART2") {
          setPendingSplitGroupId("");
          setSplitMode("FULL");
          onNotify(`Linked Split Part 2/2 for ${item.subject_short_name}.`);
        } else {
          onNotify(
            `Placed ${item.subject_short_name} (${res.coordinated_count} block(s)) — ${res.validation.status}.`,
          );
        }
      }
      setPlacementFeedback(null);
      await loadPalette();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Placement failed");
    } finally {
      setBusy(false);
    }
  };

  const handleQuickDeleteSession = async (session: ScheduledSessionItem) => {
    if (!projection || !canEdit) return;
    setBusy(true);
    try {
      const updated = await apiFetch<VersionProjection>(
        `/timetable/sessions/${session.id}?delete_coordinated=${coordinatedMode}`,
        { method: "DELETE" },
      );
      onProjectionUpdated(updated);
      await loadPalette();
      onNotify(`Removed ${session.subject_short_name} from slot.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to remove session");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateBlank = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!isVerified) {
      onNotify("Approve Academic Load & Curriculum Verification before creating a blank timetable.");
      return;
    }
    setBusy(true);
    try {
      const created = await apiFetch<VersionProjection>("/timetable/versions/blank", {
        method: "POST",
        body: JSON.stringify({ name: blankName, notes: blankNotes }),
      });
      setNewBlankOpen(false);
      await onRefresh();
      await onVersionSelected(created.version.id);
      onNotify(`Created blank timetable draft: ${created.version.name} (v${created.version.version_number}).`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Could not create blank timetable");
    } finally {
      setBusy(false);
    }
  };

  const handleDuplicateCurrent = async () => {
    if (!currentVersion) return;
    setBusy(true);
    try {
      const dup = await apiFetch<VersionProjection>(
        `/timetable/versions/${currentVersion.id}/duplicate`,
        {
          method: "POST",
          body: JSON.stringify({ name: `${currentVersion.name} (Copy)` }),
        },
      );
      await onRefresh();
      await onVersionSelected(dup.version.id);
      onNotify(`Duplicated v${currentVersion.version_number} -> ${dup.version.name} (v${dup.version.version_number}).`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Duplicate failed");
    } finally {
      setBusy(false);
    }
  };

  const handleRenameSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!currentVersion) return;
    setBusy(true);
    try {
      await apiFetch(`/timetable/versions/${currentVersion.id}/rename`, {
        method: "PATCH",
        body: JSON.stringify({ name: renameText }),
      });
      setRenameOpen(false);
      await onRefresh();
      await onVersionSelected(currentVersion.id);
      onNotify(`Renamed version to "${renameText}".`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Rename failed");
    } finally {
      setBusy(false);
    }
  };

  const handleQuickCreateBlankImmediate = async () => {
    if (!isVerified) {
      onNotify("Approve Academic Load & Curriculum Verification before creating a blank timetable.");
      return;
    }
    setBusy(true);
    try {
      const created = await apiFetch<VersionProjection>("/timetable/versions/blank", {
        method: "POST",
        body: JSON.stringify({
          name: `Blank Scratch Timetable v${versions.length + 1}`,
          notes: "Started empty from Build From Scratch",
        }),
      });
      await onRefresh();
      await onVersionSelected(created.version.id);
      onNotify(`Created blank 0-session timetable: ${created.version.name}.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Could not create blank timetable");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveDraft = async () => {
    if (!currentVersion) return;
    setBusy(true);
    try {
      const updated = await apiFetch<VersionProjection>(
        `/timetable/versions/${currentVersion.id}/save-draft`,
        { method: "POST", body: JSON.stringify({}) },
      );
      onProjectionUpdated(updated);
      await onRefresh();
      onNotify(`Saved Draft checkpoint for "${currentVersion.name}".`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Save draft failed");
    } finally {
      setBusy(false);
    }
  };

  const handleMoveToPipeline = async () => {
    if (!currentVersion) return;
    setBusy(true);
    try {
      const updated = await apiFetch<VersionProjection>(
        `/timetable/versions/${currentVersion.id}/move-to-pipeline`,
        { method: "POST" },
      );
      onProjectionUpdated(updated);
      await onRefresh();
      onNotify(`Moved "${currentVersion.name}" to Pipeline for validation & preview.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Move to pipeline failed");
    } finally {
      setBusy(false);
    }
  };

  const handleResumeEditing = async () => {
    if (!currentVersion) return;
    setBusy(true);
    try {
      const updated = await apiFetch<VersionProjection>(
        `/timetable/versions/${currentVersion.id}/resume-draft`,
        { method: "POST" },
      );
      onProjectionUpdated(updated);
      await onRefresh();
      onNotify(`Returned "${currentVersion.name}" to Draft editing mode.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Resume editing failed");
    } finally {
      setBusy(false);
    }
  };

  const handleDiscardConfirmed = async () => {
    if (!currentVersion) return;
    setBusy(true);
    try {
      await apiFetch(`/timetable/versions/${currentVersion.id}`, { method: "DELETE" });
      setDiscardOpen(false);
      await onRefresh();
      if (activePublished && activePublished.id !== currentVersion.id) {
        await onVersionSelected(activePublished.id);
      }
      onNotify(`Discarded working version "${currentVersion.name}".`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Discard failed");
    } finally {
      setBusy(false);
    }
  };

  const handlePublishConfirmed = async () => {
    if (!currentVersion) return;
    setBusy(true);
    try {
      await apiFetch(`/timetable/versions/${currentVersion.id}/publish`, { method: "POST" });
      setPublishConfirmOpen(false);
      await onRefresh();
      await onVersionSelected(currentVersion.id);
      onNotify(`Published v${currentVersion.version_number} (${currentVersion.name}) as the active timetable.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Publish failed");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleConstraint = async (key: keyof ConstraintPolicy, val: boolean) => {
    if (!verificationState) return;
    const nextPolicy = { ...verificationState.constraint_policy, [key]: val };
    setBusy(true);
    try {
      await apiFetch("/curriculum/constraints", {
        method: "PUT",
        body: JSON.stringify(nextPolicy),
      });
      await onRefresh();
      onNotify(`Updated scheduling policy: ${key} -> ${val ? "HARD" : "SOFT"}`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed updating constraint");
    } finally {
      setBusy(false);
    }
  };

  const filteredCategories = useMemo(() => {
    if (!palette) return [];
    const q = paletteSearch.trim().toLowerCase();
    return Object.entries(palette.categories)
      .map(([cat, items]) => {
        const filtered = items.filter((item) => {
          if (activeDivId && item.division_id !== activeDivId) return false;
          if (!q) return true;
          return (
            item.subject_short_name.toLowerCase().includes(q) ||
            item.subject_name.toLowerCase().includes(q) ||
            item.faculty_code.toLowerCase().includes(q)
          );
        });
        return [cat, filtered] as [string, BuilderPaletteItem[]];
      })
      .filter(([, items]) => items.length > 0);
  }, [palette, paletteSearch, activeDivId]);

  return (
    <div className="space-y-4">
      {/* 1. Approval Onboarding Gate */}
      {!isVerified && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border-2 border-amber-300 bg-amber-50 p-4 text-xs text-amber-950 shadow-xs">
          <div className="flex items-start gap-2.5">
            <ShieldAlert className="h-5 w-5 shrink-0 text-amber-700" />
            <div>
              <div className="font-bold">Academic Load &amp; Curriculum Approval Required Before Creating Blank Drafts</div>
              <p className="mt-0.5 text-amber-800">
                Complete the curriculum verification table first to unlock blank-from-scratch manual timetable creation. You can still inspect existing drafts like <code>v1_org</code>.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onOpenVerification}
            className="rounded-lg bg-amber-700 px-3.5 py-2 font-semibold text-white hover:bg-amber-800"
          >
            Go to Academic Verification
          </button>
        </div>
      )}

      {/* Blank Start Guidance when viewing an existing populated non-manual timetable */}
      {canEdit && currentVersion && currentVersion.version_type !== "MANUAL" && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border-2 border-[#1E3A5F]/25 bg-sky-50/70 p-4 text-xs shadow-xs">
          <div>
            <div className="font-bold text-[#1E3A5F]">
              Start With a Completely Blank Timetable (Build From Scratch)
            </div>
            <p className="mt-0.5 text-slate-600">
              You are currently inspecting <strong>v{currentVersion.version_number} ({currentVersion.name})</strong>. Click &quot;Start Blank Timetable (0 Sessions)&quot; to open a fresh, empty grid without loading Master sessions while preserving all days, breaks, classes, batches &amp; curriculum blocks.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {versions
              .filter((v) => v.version_type === "MANUAL" && v.status !== "PUBLISHED")
              .slice(0, 2)
              .map((mv) => (
                <button
                  key={mv.id}
                  type="button"
                  onClick={() => void onVersionSelected(mv.id)}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-semibold text-slate-800 hover:bg-slate-50"
                >
                  Open Draft: v{mv.version_number} ({mv.status})
                </button>
              ))}
            <button
              type="button"
              disabled={!isVerified || busy}
              onClick={handleQuickCreateBlankImmediate}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E3A5F] px-3.5 py-2 font-semibold text-white hover:bg-[#152943] disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" /> Start Blank Timetable (0 Sessions)
            </button>
          </div>
        </div>
      )}

      {isBlankStarter && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 px-4 py-2.5 text-xs text-emerald-900">
          <strong>Blank Grid Ready (0 sessions placed):</strong> Select any subject from the left Block Palette (customize Faculty, Room, or Batch below if needed) and drag or click any slot on the grid.
        </div>
      )}

      {/* 2. Version Lifecycle & Builder Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-bold text-[#1E3A5F] flex items-center gap-1.5">
            <Blocks className="h-4 w-4" /> Manual Builder Workspace
          </span>
          {currentVersion && (
            <>
              <span className="rounded bg-slate-100 px-2 py-0.5 font-mono font-bold text-slate-800">
                v{currentVersion.version_number} · {currentVersion.name}
              </span>
              <StatusBadge status={currentVersion.status} />
              <span className="rounded bg-indigo-50 px-2 py-0.5 font-semibold text-indigo-800">
                {currentVersion.version_type}
              </span>
              {currentVersion.is_approved && (
                <span className="inline-flex items-center gap-1 rounded bg-emerald-100 px-2 py-0.5 font-bold text-emerald-800">
                  <CheckCircle2 className="h-3 w-3" /> APPROVED
                </span>
              )}
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {canEdit && (
            <>
              <button
                type="button"
                disabled={!isVerified || busy}
                onClick={() => {
                  setBlankName(`Manual Timetable v${versions.length + 1}`);
                  setNewBlankOpen(true);
                }}
                className="inline-flex items-center gap-1 rounded-lg bg-[#1E3A5F] px-3 py-1.5 font-semibold text-white hover:bg-[#152943] disabled:opacity-50"
              >
                <Plus className="h-3.5 w-3.5" /> New Blank Timetable
              </button>
              {currentVersion && currentVersion.status === "DRAFT" && (
                <>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleSaveDraft}
                    className="rounded-lg border border-sky-300 bg-sky-50 px-2.5 py-1.5 font-semibold text-sky-900 hover:bg-sky-100"
                  >
                    Save Draft
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleMoveToPipeline}
                    className="rounded-lg border border-indigo-300 bg-indigo-50 px-2.5 py-1.5 font-semibold text-indigo-900 hover:bg-indigo-100"
                  >
                    Move to Pipeline
                  </button>
                </>
              )}
              {currentVersion && currentVersion.status === "PIPELINE" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleResumeEditing}
                  className="rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5 font-semibold text-amber-900 hover:bg-amber-100"
                >
                  Resume Editing
                </button>
              )}
              <button
                type="button"
                disabled={busy || !currentVersion}
                onClick={handleDuplicateCurrent}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Copy className="h-3.5 w-3.5" /> Duplicate
              </button>
              <button
                type="button"
                disabled={busy || !currentVersion}
                onClick={() => {
                  setRenameText(currentVersion?.name || "");
                  setRenameOpen(true);
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Pencil className="h-3.5 w-3.5" /> Rename
              </button>
              {currentVersion && currentVersion.status !== "PUBLISHED" && (
                <>
                  <button
                    type="button"
                    disabled={busy || currentVersion.hard_conflicts_count > 0}
                    onClick={() => setPublishConfirmOpen(true)}
                    className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700 disabled:opacity-45"
                  >
                    <Rocket className="h-3.5 w-3.5" /> Publish
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setDiscardOpen(true)}
                    className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 font-semibold text-rose-700 hover:bg-rose-100"
                  >
                    Discard
                  </button>
                </>
              )}
              <button
                type="button"
                disabled={!projection?.history?.can_undo || busy}
                onClick={onUndo}
                aria-label="Undo last builder action"
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
              >
                <Undo2 className="h-3.5 w-3.5" /> Undo
              </button>
              <button
                type="button"
                disabled={!projection?.history?.can_redo || busy}
                onClick={onRedo}
                aria-label="Redo last builder action"
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
              >
                <Redo2 className="h-3.5 w-3.5" /> Redo
              </button>
            </>
          )}
          <button
            type="button"
            onClick={() => setShowConstraintsBar((v) => !v)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-100"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" /> Rule Policy
          </button>
        </div>
      </div>

      {/* Optional Hard vs Soft Constraint Policy Switcher */}
      {showConstraintsBar && verificationState && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="font-bold text-[#1E3A5F]">
              Realistic Hard vs Soft Constraints (Toggle checks between RED blocking vs YELLOW warning)
            </h3>
            <span className="text-[11px] text-slate-500">Faculty/Lab/Room clashes remain strictly guarded.</span>
          </div>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { key: "enforce_max_2_practical_slots" as const, label: "Rule 1: Max 2 Practical Slots/Day" },
              { key: "enforce_min_3_lecture_mornings" as const, label: "Rule 2: Min 3 Lecture Mornings" },
              { key: "enforce_classroom_only_theory" as const, label: "Theory in Classrooms Only" },
              { key: "enforce_lab_only_practical" as const, label: "Restrict Practicals to Labs Only" },
              { key: "enforce_p7_outside_syllabus" as const, label: "P7 Outside-Syllabus Only" },
              { key: "enforce_locked_blocks" as const, label: "Protect Locked Blocks" },
            ].map((item) => {
              const checked = Boolean(verificationState.constraint_policy[item.key]);
              return (
                <label
                  key={item.key}
                  className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-2 font-medium ${
                    checked ? "border-rose-200 bg-rose-50/40 text-slate-800" : "border-amber-200 bg-amber-50/40 text-amber-900"
                  }`}
                >
                  <span>{item.label}</span>
                  <input
                    type="checkbox"
                    disabled={!canEdit || busy}
                    checked={checked}
                    onChange={(e) => handleToggleConstraint(item.key, e.target.checked)}
                    className="h-3.5 w-3.5"
                  />
                </label>
              );
            })}
          </div>
        </div>
      )}

      {/* 3. Main Split Builder Workspace: Left Palette + Center Grid */}
      {projection && (
        <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
          {/* LEFT EXPANDABLE BLOCK PALETTE */}
          <aside className="flex flex-col rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="border-b border-slate-200 p-3 space-y-2">
              <div className="flex items-center justify-between">
                <h2 className="text-xs font-bold uppercase tracking-wider text-[#1E3A5F] flex items-center gap-1.5">
                  <Layers className="h-3.5 w-3.5" /> Block Palette ({activeDivision?.name})
                </h2>
                <button
                  type="button"
                  onClick={onOpenSubjects}
                  className="text-[11px] font-semibold text-indigo-700 hover:underline"
                >
                  + Manage Subjects
                </button>
              </div>
              <input
                type="search"
                aria-label="Search palette blocks"
                placeholder="Search subject or faculty code..."
                value={paletteSearch}
                onChange={(e) => setPaletteSearch(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
              />
              {selectedPaletteItem && (
                <div className="flex items-center justify-between gap-2 rounded-lg border border-sky-300 bg-sky-50 px-2.5 py-1.5 text-[11px] text-sky-950">
                  <span className="truncate font-semibold">
                    Selected: <strong>{selectedPaletteItem.subject_short_name}</strong> ({selectedPaletteItem.session_type})
                  </span>
                  <button
                    type="button"
                    aria-label="Clear selected block"
                    onClick={() => setSelectedPaletteItem(null)}
                    className="rounded p-0.5 hover:bg-sky-200"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </div>
              )}
            </div>

            <div className="max-h-[680px] overflow-y-auto p-3 space-y-3">
              {loadingPalette && (
                <div className="py-4 text-center text-xs text-slate-500">Refreshing block hours...</div>
              )}
              {!loadingPalette && filteredCategories.length === 0 && (
                <div className="py-6 text-center text-xs text-slate-500">
                  No matching blocks for {activeDivision?.name}. Add subjects via Subject Manager.
                </div>
              )}
              {filteredCategories.map(([catName, items]) => {
                const isCollapsed = collapsedCats[catName];
                return (
                  <div key={catName} className="rounded-lg border border-slate-200 bg-slate-50/50">
                    <button
                      type="button"
                      onClick={() => setCollapsedCats((prev) => ({ ...prev, [catName]: !prev[catName] }))}
                      className="flex w-full items-center justify-between px-2.5 py-2 text-[11px] font-bold uppercase tracking-wider text-slate-700 hover:bg-slate-100 rounded-t-lg"
                    >
                      <span>
                        {catName} ({items.length})
                      </span>
                      {isCollapsed ? <ChevronRight className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                    </button>
                    {!isCollapsed && (
                      <div className="space-y-1.5 p-2 pt-0">
                        {items.map((item) => {
                          const isSelected = selectedPaletteItem?.palette_key === item.palette_key;
                          const isPractical = item.session_type === "PRACTICAL";
                          return (
                            <div
                              key={item.palette_key}
                              draggable={canEdit}
                              onDragStart={(e) => {
                                if (!canEdit) return;
                                setDraggingPaletteItem(item);
                                setSelectedPaletteItem(item);
                                e.dataTransfer.effectAllowed = "copy";
                                e.dataTransfer.setData("text/plain", item.palette_key);
                              }}
                              onDragEnd={() => setDraggingPaletteItem(null)}
                              onClick={() => setSelectedPaletteItem(isSelected ? null : item)}
                              className={`cursor-grab active:cursor-grabbing rounded-lg border p-2.5 text-xs transition ${
                                isSelected
                                  ? "border-[#1E3A5F] bg-sky-50 ring-2 ring-[#1E3A5F]/20"
                                  : item.over_allocated
                                    ? "border-amber-300 bg-amber-50/70 hover:border-amber-400"
                                    : item.completed
                                      ? "border-emerald-200 bg-emerald-50/50 opacity-85 hover:opacity-100"
                                      : isPractical
                                        ? "border-indigo-200 bg-white hover:border-indigo-400"
                                        : "border-slate-200 bg-white hover:border-[#1E3A5F]"
                              }`}
                            >
                              <div className="flex items-start justify-between gap-2">
                                <div className="min-w-0">
                                  <div className="font-bold text-[#1E3A5F] truncate">
                                    {item.subject_short_name}
                                    <span className="ml-1.5 rounded bg-slate-100 px-1.5 py-0.5 text-[9px] font-semibold uppercase text-slate-600">
                                      {item.session_type}
                                    </span>
                                  </div>
                                  <div className="truncate text-[11px] text-slate-600" title={item.subject_name}>
                                    {item.subject_name}
                                  </div>
                                </div>
                                <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] font-bold text-white">
                                  {item.faculty_code}
                                </span>
                              </div>

                              <div className="mt-2 flex flex-wrap items-center justify-between gap-1 text-[10px]">
                                <span
                                  className={`font-mono font-bold ${
                                    item.over_allocated
                                      ? "text-amber-700"
                                      : item.completed
                                        ? "text-emerald-700"
                                        : "text-[#1E3A5F]"
                                  }`}
                                >
                                  {item.allocated_hours}h / {item.required_hours}h ·{" "}
                                  {item.over_allocated
                                    ? `Over (+${item.allocated_hours - item.required_hours}h)`
                                    : item.completed
                                      ? "Done"
                                      : `${item.remaining_hours}h left`}
                                </span>

                                {isPractical && item.batches.length > 0 && (
                                  <span className="rounded bg-indigo-100 px-1.5 py-0.5 font-semibold text-indigo-800">
                                    {item.batches.length} batches · {item.block_size}h
                                  </span>
                                )}
                                {item.preferred_periods.length > 0 && (
                                  <span className="rounded bg-amber-100 px-1.5 py-0.5 font-semibold text-amber-800">
                                    Pref: P{item.preferred_periods.join(",P")}
                                  </span>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </aside>

          {/* CENTER TIMETABLE GRID WORKSPACE */}
          <div className="space-y-3 min-w-0">
            {/* Division Tabs + Practical Mode Switch */}
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs text-xs">
              <div className="flex flex-wrap gap-1.5">
                {projection.divisions.map((div) => (
                  <button
                    key={div.id}
                    type="button"
                    onClick={() => {
                      setActiveDivId(div.id);
                      setSelectedPaletteItem(null);
                      setPlacementFeedback(null);
                    }}
                    className={`rounded-lg px-3 py-1.5 font-semibold transition ${
                      activeDivId === div.id
                        ? "bg-[#1E3A5F] text-white"
                        : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                    }`}
                  >
                    {div.name} ({div.home_room_code || "-"})
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <label className="inline-flex items-center gap-1.5 font-semibold text-indigo-900">
                  <input
                    type="checkbox"
                    checked={coordinatedMode}
                    onChange={(e) => setCoordinatedMode(e.target.checked)}
                    className="h-3.5 w-3.5 rounded"
                  />
                  Coordinated Lab Batches
                </label>

                <div className="flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 p-0.5">
                  <span className="px-1.5 text-[10px] font-semibold text-slate-500 flex items-center gap-1">
                    <Link2 className="h-3 w-3" /> Practical:
                  </span>
                  {(["FULL", "SPLIT_PART1", "SPLIT_PART2"] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setSplitMode(m)}
                      className={`rounded px-2 py-1 text-[10px] font-bold transition ${
                        splitMode === m
                          ? "bg-indigo-600 text-white"
                          : "text-slate-700 hover:bg-slate-200"
                      }`}
                    >
                      {m === "FULL" ? "Full 2h" : m === "SPLIT_PART1" ? "Split 1/2 (1h)" : "Split 2/2 (1h)"}
                    </button>
                  ))}
                </div>

                <label className="inline-flex items-center gap-1.5 font-semibold text-slate-700">
                  <span>Faculty:</span>
                  <select
                    aria-label="Faculty override for block placement"
                    value={selectedFacultyId}
                    onChange={(e) => setSelectedFacultyId(e.target.value)}
                    className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium"
                  >
                    <option value="AUTO">Default (Subject Load)</option>
                    <option value="NONE">NONE (Unassigned)</option>
                    {projection.faculty.map((f) => (
                      <option key={f.id} value={String(f.id)}>
                        {f.code} — {f.full_name}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="inline-flex items-center gap-1.5 font-semibold text-slate-700">
                  <span>Batch:</span>
                  <select
                    aria-label="Batch selection for practical placement"
                    value={selectedBatchId}
                    onChange={(e) => setSelectedBatchId(Number(e.target.value))}
                    className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium"
                  >
                    <option value={0}>Auto / Coordinated</option>
                    {projection.occupancy.group_metrics
                      .filter(
                        (gm) =>
                          gm.division_name === activeDivision?.name &&
                          (!selectedPaletteItem?.batches?.length ||
                            selectedPaletteItem.batches.includes(gm.group_name)),
                      )
                      .map((gm) => (
                        <option key={gm.group_id} value={gm.group_id}>
                          {gm.group_name} ({gm.group_type})
                        </option>
                      ))}
                  </select>
                </label>

                <label className="inline-flex items-center gap-1.5 font-semibold text-slate-700">
                  <span>Venue:</span>
                  <select
                    aria-label="Target room override for block placement"
                    value={selectedRoomId}
                    onChange={(e) => setSelectedRoomId(Number(e.target.value))}
                    className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium"
                  >
                    <option value={0}>Auto-Pick Free Room (Lab/Classroom)</option>
                    {projection.rooms.map((rm) => (
                      <option key={rm.id} value={rm.id}>
                        Room {rm.code} ({rm.room_type})
                      </option>
                    ))}
                  </select>
                </label>

                <label className="inline-flex items-center gap-1.5 font-semibold text-slate-700">
                  <input
                    type="checkbox"
                    checked={allowP7}
                    onChange={(e) => setAllowP7(e.target.checked)}
                    className="h-3.5 w-3.5 rounded"
                  />
                  Allow P7 Slot
                </label>
              </div>
            </div>

            {/* Assisted Placement Feedback Banner & Alternative Slots */}
            {placementFeedback && (
              <div className="rounded-xl border border-rose-300 bg-rose-50 p-4 text-xs text-rose-950 space-y-2">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-start gap-2">
                    <AlertTriangle className="h-4 w-4 shrink-0 text-rose-700 mt-0.5" />
                    <div>
                      <div className="font-bold">Placement Conflict Detected — Assisted Alternatives</div>
                      <p className="mt-0.5 text-rose-800">{placementFeedback.message}</p>
                    </div>
                  </div>
                  <button
                    type="button"
                    aria-label="Dismiss conflict notice"
                    onClick={() => setPlacementFeedback(null)}
                    className="rounded p-1 hover:bg-rose-200"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>

                {placementFeedback.validation?.hard_errors?.length ? (
                  <ul className="list-disc pl-5 text-[11px] text-rose-800 space-y-0.5">
                    {placementFeedback.validation.hard_errors.slice(0, 4).map((he) => (
                      <li key={he.id}>
                        <strong>{he.title}:</strong> {he.explanation}
                      </li>
                    ))}
                  </ul>
                ) : null}

                {placementFeedback.validation?.alternatives?.length ? (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <span className="font-semibold text-emerald-900 flex items-center gap-1">
                      <Sparkles className="h-3.5 w-3.5 text-emerald-700" /> Valid Alternatives:
                    </span>
                    {placementFeedback.validation.alternatives.map((alt, i) => (
                      <button
                        key={i}
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          executePlacement(
                            placementFeedback.item,
                            alt.day_of_week,
                            alt.start_period,
                          )
                        }
                        className="rounded-md border border-emerald-300 bg-white px-2.5 py-1 font-semibold text-emerald-800 hover:bg-emerald-50"
                      >
                        {alt.summary}
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>
            )}

            {/* Interactive Grid supporting both Palette Drop + Block Click-to-Place + Block Re-Drag + Remove */}
            <TimetableGrid
              caption={`Manual Builder Grid — ${activeDivision?.name || ""}`}
              sheetHeading={`${(activeDivision?.name || "CLASS").replace("-", " ")} BUILDER TIME TABLE`}
              institutionMeta={projection.institution_meta}
              subjectsCatalog={projection.subjects}
              facultyCatalog={projection.faculty}
              periods={projection.periods}
              breaks={projection.breaks}
              p7Config={projection.p7_config}
              rows={builderRows}
              editable={canEdit}
              coordinatedMode={coordinatedMode}
              draggingPaletteItem={draggingPaletteItem || selectedPaletteItem}
              allowP7BuilderDrop={allowP7}
              onValidatePaletteDrop={handleValidatePaletteDrop}
              onDropPaletteBlock={async (item, dayOfWeek, periodNo) => {
                setDraggingPaletteItem(null);
                await executePlacement(item, dayOfWeek, periodNo, false);
              }}
              onClickEmptySlot={(dayOfWeek, periodNo) => {
                if (!selectedPaletteItem) {
                  onNotify("Select or drag a block from the left Block Palette first to place it in a slot.");
                  return;
                }
                executePlacement(selectedPaletteItem, dayOfWeek, periodNo, false);
              }}
              onValidateDragTarget={onValidateDragTarget}
              onDropMove={onDropMove}
              onQuickToggleLock={onQuickToggleLock}
              onQuickDeleteSession={handleQuickDeleteSession}
              onSelectSession={onSelectSession}
            />
          </div>
        </div>
      )}

      {/* Over-allocation Confirmation Dialog */}
      <dialog
        ref={overAllocDialogRef}
        onClose={() => setPendingOverAlloc(null)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setPendingOverAlloc(null);
        }}
        className="w-full max-w-md rounded-2xl border border-amber-300 bg-white p-6 shadow-2xl"
      >
        {pendingOverAlloc && (
          <div className="space-y-4">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="h-5 w-5 shrink-0 text-amber-600" />
              <div>
                <h2 className="text-base font-bold text-[#1E3A5F]">Confirm Extra Hours (Over-Allocation)</h2>
                <p className="mt-1 text-xs text-slate-600">{pendingOverAlloc.message}</p>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setPendingOverAlloc(null)}
                className="rounded-lg border border-slate-300 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={async () => {
                  const p = pendingOverAlloc;
                  setPendingOverAlloc(null);
                  await executePlacement(p.item, p.targetDay, p.targetPeriod, true);
                }}
                className="rounded-lg bg-amber-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-amber-700"
              >
                Confirm &amp; Place Extra Block
              </button>
            </div>
          </div>
        )}
      </dialog>

      {/* New Blank Timetable Dialog */}
      <dialog
        ref={blankDialogRef}
        onClose={() => setNewBlankOpen(false)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setNewBlankOpen(false);
        }}
        className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl"
      >
        <form onSubmit={handleCreateBlank} className="space-y-4">
          <h2 className="text-base font-bold text-[#1E3A5F]">Start Blank Timetable Draft</h2>
          <div>
            <label htmlFor="blank-draft-name" className="mb-1 block text-xs font-semibold text-slate-700">
              Version Name
            </label>
            <input
              id="blank-draft-name"
              required
              value={blankName}
              onChange={(e) => setBlankName(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label htmlFor="blank-draft-notes" className="mb-1 block text-xs font-semibold text-slate-700">
              Notes (Optional)
            </label>
            <textarea
              id="blank-draft-notes"
              rows={2}
              value={blankNotes}
              onChange={(e) => setBlankNotes(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setNewBlankOpen(false)}
              className="rounded-lg border border-slate-300 px-3.5 py-2 text-xs font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="rounded-lg bg-[#1E3A5F] px-4 py-2 text-xs font-semibold text-white hover:bg-[#152943]"
            >
              Create Blank Draft
            </button>
          </div>
        </form>
      </dialog>

      {/* Rename Version Dialog */}
      <dialog
        ref={renameDialogRef}
        onClose={() => setRenameOpen(false)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setRenameOpen(false);
        }}
        className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl"
      >
        <form onSubmit={handleRenameSubmit} className="space-y-4">
          <h2 className="text-base font-bold text-[#1E3A5F]">Rename Timetable Version</h2>
          <div>
            <label htmlFor="rename-version-input" className="mb-1 block text-xs font-semibold text-slate-700">
              New Version Name
            </label>
            <input
              id="rename-version-input"
              required
              value={renameText}
              onChange={(e) => setRenameText(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setRenameOpen(false)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="rounded-lg bg-[#1E3A5F] px-3.5 py-1.5 text-xs font-semibold text-white"
            >
              Save Name
            </button>
          </div>
        </form>
      </dialog>

      {/* Explicit Publish Overwrite Confirmation Dialog */}
      <dialog
        ref={publishDialogRef}
        onClose={() => setPublishConfirmOpen(false)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setPublishConfirmOpen(false);
        }}
        className="w-full max-w-md rounded-2xl border border-emerald-300 bg-white p-6 shadow-2xl"
      >
        <div className="space-y-4">
          <h2 className="text-base font-bold text-[#1E3A5F]">Confirm Publishing Active Timetable</h2>
          <p className="text-xs text-slate-600">
            Publishing <strong>{currentVersion?.name} (v{currentVersion?.version_number})</strong> will make it the department&apos;s live timetable
            {activePublished && activePublished.id !== currentVersion?.id
              ? ` and archive current active v${activePublished.version_number} (${activePublished.name})`
              : "."}
            {" "}This cannot overwrite drafts silently without this confirmation.
          </p>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setPublishConfirmOpen(false)}
              className="rounded-lg border border-slate-300 px-3.5 py-2 text-xs font-semibold"
            >
              Keep as Draft/Approved
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={handlePublishConfirmed}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
            >
              Confirm Publish
            </button>
          </div>
        </div>
      </dialog>
      {/* Discard Draft Confirmation Dialog */}
      <dialog
        ref={discardDialogRef}
        onClose={() => setDiscardOpen(false)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setDiscardOpen(false);
        }}
        className="w-full max-w-sm rounded-2xl border border-rose-300 bg-white p-6 shadow-2xl"
      >
        <div className="space-y-4">
          <h2 className="text-base font-bold text-rose-800">Discard Working Draft?</h2>
          <p className="text-xs text-slate-600">
            Delete <strong>{currentVersion?.name} (v{currentVersion?.version_number})</strong> permanently? Active published timetables remain untouched.
          </p>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setDiscardOpen(false)}
              className="rounded-lg border border-slate-300 px-3.5 py-2 text-xs font-semibold"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={handleDiscardConfirmed}
              className="rounded-lg bg-rose-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-700"
            >
              Discard Draft
            </button>
          </div>
        </div>
      </dialog>
    </div>
  );
}
