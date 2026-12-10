"use client";

import { Fragment, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  CheckSquare,
  Clock,
  Link2,
  Lock,
  Move,
  Plus,
  SlidersHorizontal,
  Square,
  Trash2,
  Unlock,
} from "lucide-react";
import {
  BreakConfig,
  BuilderPaletteItem,
  InstitutionMeta,
  MoveValidationResult,
  P7Activity,
  P7Config,
  PeriodHeader,
  ScheduledSessionItem,
} from "@/types/timetable";

export interface GridRowSpec {
  key: string;
  title: string;
  subtitle?: string;
  divisionId?: number;
  dayOfWeek?: number;
  sessions: ScheduledSessionItem[];
  p7Title?: string;
  p7Activity?: P7Activity;
}

interface TimetableGridProps {
  caption: string;
  periods: PeriodHeader[];
  breaks?: BreakConfig[];
  p7Config?: P7Config;
  rows: GridRowSpec[];
  editable?: boolean;
  viewMode?: "DIVISION" | "FACULTY" | "LAB";
  coordinatedMode?: boolean;
  selectionMode?: boolean;
  selectedSessionIds?: number[];
  highlightedSessionIds?: number[];
  highlightedSlot?: { dayOfWeek: number; periodNo: number; divisionId?: number; tone?: "error" | "focus" } | null;
  searchQuery?: string;
  filterLocked?: "ALL" | "LOCKED" | "UNLOCKED";
  filterInvalidSessionIds?: number[];
  sheetHeading?: string;
  institutionMeta?: InstitutionMeta;
  subjectsCatalog?: { id: number; code: string; short_name: string; name: string }[];
  facultyCatalog?: { id: number; code: string; full_name: string }[];
  onToggleSelectSession?: (sessionId: number) => void;
  onQuickToggleLock?: (session: ScheduledSessionItem) => Promise<void>;
  onValidateDragTarget?: (
    dragSession: ScheduledSessionItem,
    targetDay: number,
    targetPeriod: number,
    targetRoomId?: number,
  ) => Promise<MoveValidationResult | null>;
  onDropMove?: (
    dragSession: ScheduledSessionItem,
    targetDay: number,
    targetPeriod: number,
    targetRoomId?: number,
  ) => Promise<void>;
  onSelectSession?: (session: ScheduledSessionItem) => void;
  draggingPaletteItem?: BuilderPaletteItem | null;
  allowP7BuilderDrop?: boolean;
  onValidatePaletteDrop?: (
    item: BuilderPaletteItem,
    targetDay: number,
    targetPeriod: number,
    divisionId?: number,
  ) => Promise<MoveValidationResult | null>;
  onDropPaletteBlock?: (
    item: BuilderPaletteItem,
    targetDay: number,
    targetPeriod: number,
    divisionId?: number,
  ) => Promise<void>;
  onClickEmptySlot?: (dayOfWeek: number, periodNo: number, divisionId?: number) => void;
  onQuickDeleteSession?: (session: ScheduledSessionItem) => void;
  onToggleEntireP7Lock?: () => void;
  onToggleP7BlockLock?: (act: P7Activity) => void;
  onOpenP7Manager?: (act?: P7Activity | null) => void;
}

type ColSpec =
  | {
      kind: "PERIOD";
      periodNo: number;
      startTime: string;
      endTime: string;
      durationMinutes: number;
    }
  | {
      kind: "BREAK";
      afterPeriod: number;
      breakMeta: BreakConfig;
    };

function fmt12hLocal(hhmm: string): string {
  const parts = (hhmm || "").split(":");
  if (parts.length !== 2) return hhmm;
  const h = Number(parts[0]);
  const m = Number(parts[1]);
  if (Number.isNaN(h) || Number.isNaN(m)) return hhmm;
  const suf = h < 12 ? "AM" : "PM";
  const h12 = h % 12 || 12;
  return `${h12}:${String(m).padStart(2, "0")} ${suf}`;
}

export function TimetableGrid({
  caption,
  periods,
  breaks,
  p7Config,
  rows,
  editable = false,
  viewMode = "DIVISION",
  coordinatedMode = true,
  selectionMode = false,
  selectedSessionIds = [],
  highlightedSessionIds = [],
  highlightedSlot = null,
  searchQuery = "",
  filterLocked = "ALL",
  filterInvalidSessionIds,
  onToggleSelectSession,
  onQuickToggleLock,
  onValidateDragTarget,
  onDropMove,
  onSelectSession,
  draggingPaletteItem = null,
  allowP7BuilderDrop = false,
  onValidatePaletteDrop,
  onDropPaletteBlock,
  onClickEmptySlot,
  onQuickDeleteSession,
  onToggleEntireP7Lock,
  onToggleP7BlockLock,
  onOpenP7Manager,
}: TimetableGridProps) {
  const captionId = useId();
  const [draggingSession, setDraggingSession] = useState<ScheduledSessionItem | null>(null);
  const [hoveredSplitGroup, setHoveredSplitGroup] = useState<string | null>(null);
  const [hoverTargetKey, setHoverTargetKey] = useState<string | null>(null);
  const [hoverValidation, setHoverValidation] = useState<MoveValidationResult | null>(null);
  const [rollingBackId, setRollingBackId] = useState<number | null>(null);
  const lastDryRunKeyRef = useRef<string>("");
  const highlightRef = useRef<HTMLDivElement | null>(null);

  const schedPeriods = useMemo(
    () =>
      [...periods]
        .filter((p) => p.period_no >= 1 && p.period_no <= 7)
        .sort((a, b) => a.period_no - b.period_no),
    [periods],
  );

  const breakList = useMemo<BreakConfig[]>(() => {
    if (breaks && breaks.length > 0) return breaks;
    return [
      {
        id: "long_break",
        label: "LONG BREAK",
        after_period: 2,
        start_time: "10:45",
        end_time: "11:30",
        duration_minutes: 45,
      },
      {
        id: "short_break",
        label: "SHORT BREAK",
        after_period: 4,
        start_time: "13:30",
        end_time: "13:45",
        duration_minutes: 15,
      },
    ];
  }, [breaks]);

  // Build chronological columns with dedicated vertical BREAK separator columns after P2 & P4
  const columns = useMemo<ColSpec[]>(() => {
    const out: ColSpec[] = [];
    const byAfter = new Map<number, BreakConfig[]>();
    for (const brk of breakList) {
      const list = byAfter.get(brk.after_period) || [];
      list.push(brk);
      byAfter.set(brk.after_period, list);
    }
    for (const p of schedPeriods) {
      const dur = p.period_no === 7 && p7Config ? p7Config.duration_minutes : p.duration_minutes;
      const st = p.period_no === 7 && p7Config ? p7Config.start_time : p.start_time;
      const et = p.period_no === 7 && p7Config ? p7Config.end_time : p.end_time;
      out.push({
        kind: "PERIOD",
        periodNo: p.period_no,
        startTime: st,
        endTime: et,
        durationMinutes: dur || (p.period_no === 7 ? 45 : 60),
      });
      const brks = byAfter.get(p.period_no) || [];
      for (const b of brks) {
        out.push({ kind: "BREAK", afterPeriod: p.period_no, breakMeta: b });
      }
    }
    return out;
  }, [schedPeriods, breakList, p7Config]);

  const selectedSet = useMemo(() => new Set(selectedSessionIds), [selectedSessionIds]);
  const highlightedSet = useMemo(() => new Set(highlightedSessionIds), [highlightedSessionIds]);
  const invalidSet = useMemo(
    () => (filterInvalidSessionIds ? new Set(filterInvalidSessionIds) : null),
    [filterInvalidSessionIds],
  );

  const p7EntireLocked = Boolean(p7Config?.entire_p7_locked);
  const p7Duration = p7Config?.duration_minutes ?? (schedPeriods.find((p) => p.period_no === 7)?.duration_minutes || 45);

  useEffect(() => {
    if (highlightedSessionIds.length > 0 && highlightRef.current) {
      highlightRef.current.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
    }
  }, [highlightedSessionIds]);

  const coordinatedSiblingIds = useMemo(() => {
    if (!draggingSession || !coordinatedMode || draggingSession.session_type !== "PRACTICAL") {
      return new Set<number>([draggingSession?.id || -1]);
    }
    if ((draggingSession.batch_scheduling_mode || "").toUpperCase() === "INDEPENDENT") {
      return new Set<number>([draggingSession.id]);
    }
    const ids = new Set<number>([draggingSession.id]);
    rows.forEach((r) => {
      r.sessions.forEach((s) => {
        if (s.session_type !== "PRACTICAL") return;
        if ((s.batch_scheduling_mode || "").toUpperCase() === "INDEPENDENT") return;
        if (draggingSession.sync_group_id && s.sync_group_id === draggingSession.sync_group_id) {
          ids.add(s.id);
        } else if (
          s.division_id === draggingSession.division_id &&
          s.subject_id === draggingSession.subject_id &&
          s.day_of_week === draggingSession.day_of_week &&
          s.start_period === draggingSession.start_period
        ) {
          ids.add(s.id);
        }
      });
    });
    return ids;
  }, [draggingSession, coordinatedMode, rows]);

  const legendFaculty = useMemo(() => {
    const map = new Map<string, { code: string; color: string }>();
    rows.forEach((r) => {
      r.sessions.forEach((s) => {
        if (s.display_faculty_code && s.display_faculty_code !== "NONE" && !map.has(s.display_faculty_code)) {
          map.set(s.display_faculty_code, {
            code: s.display_faculty_code,
            color: s.faculty_color_hex || "#1E3A5F",
          });
        }
      });
    });
    return Array.from(map.values()).slice(0, 14);
  }, [rows]);

  const matchesFilter = (s: ScheduledSessionItem): boolean => {
    if (filterLocked === "LOCKED" && !s.is_locked) return false;
    if (filterLocked === "UNLOCKED" && s.is_locked) return false;
    if (invalidSet && !invalidSet.has(s.id)) return false;
    const q = searchQuery.trim().toLowerCase();
    if (!q) return true;
    return (
      s.subject_name.toLowerCase().includes(q) ||
      s.subject_short_name.toLowerCase().includes(q) ||
      s.display_faculty_code.toLowerCase().includes(q) ||
      s.division_name.toLowerCase().includes(q) ||
      s.room_code.toLowerCase().includes(q) ||
      (s.practical_group_name || "").toLowerCase().includes(q)
    );
  };

  const handleDragOverCell = async (
    e: React.DragEvent<HTMLTableCellElement>,
    row: GridRowSpec,
    periodNo: number,
  ) => {
    if (!editable || row.dayOfWeek === undefined) return;
    if (!draggingSession && !draggingPaletteItem) return;
    if (periodNo === 7 && (!allowP7BuilderDrop || !draggingPaletteItem)) return;
    if (periodNo > 7) return;
    e.preventDefault();

    const activeDivId = draggingSession?.division_id ?? draggingPaletteItem?.division_id;
    if (row.divisionId !== undefined && activeDivId !== undefined && row.divisionId !== activeDivId) {
      e.dataTransfer.dropEffect = "none";
      const cellKey = `${row.key}-${periodNo}`;
      if (hoverTargetKey !== cellKey) {
        setHoverTargetKey(cellKey);
        setHoverValidation({
          status: "RED",
          allowed: false,
          health: "INVALID",
          summary_message: `Cannot move session into ${row.title}.`,
          notifications: [],
          hard_errors: [],
          warnings: [],
          affected_session_ids: draggingSession ? [draggingSession.id] : [],
        });
      }
      return;
    }

    e.dataTransfer.dropEffect = draggingPaletteItem ? "copy" : "move";
    const cellKey = `${row.key}-${periodNo}`;
    if (lastDryRunKeyRef.current === cellKey) return;
    lastDryRunKeyRef.current = cellKey;
    setHoverTargetKey(cellKey);

    if (draggingPaletteItem && onValidatePaletteDrop) {
      const res = await onValidatePaletteDrop(draggingPaletteItem, row.dayOfWeek, periodNo, row.divisionId);
      if (lastDryRunKeyRef.current === cellKey) {
        setHoverValidation(res);
      }
      return;
    }

    if (draggingSession) {
      if (draggingSession.is_locked) {
        setHoverValidation({
          status: "RED",
          allowed: false,
          health: "INVALID",
          summary_message: `Session #${draggingSession.id} (${draggingSession.subject_short_name}) is LOCKED.`,
          notifications: [],
          hard_errors: [],
          warnings: [],
          affected_session_ids: [draggingSession.id],
        });
        return;
      }

      if (onValidateDragTarget) {
        const res = await onValidateDragTarget(draggingSession, row.dayOfWeek, periodNo);
        if (lastDryRunKeyRef.current === cellKey) {
          setHoverValidation(res);
        }
      }
    }
  };

  const handleDropOnCell = async (
    e: React.DragEvent<HTMLTableCellElement>,
    row: GridRowSpec,
    periodNo: number,
  ) => {
    e.preventDefault();
    const dragged = draggingSession;
    const paletteDragged = draggingPaletteItem;
    setHoverTargetKey(null);
    lastDryRunKeyRef.current = "";

    if (!editable || row.dayOfWeek === undefined || periodNo > 7) {
      setDraggingSession(null);
      setHoverValidation(null);
      return;
    }

    if (paletteDragged && onDropPaletteBlock) {
      if (periodNo === 7 && !allowP7BuilderDrop) {
        setHoverValidation(null);
        return;
      }
      try {
        await onDropPaletteBlock(paletteDragged, row.dayOfWeek, periodNo, row.divisionId);
      } finally {
        setHoverValidation(null);
      }
      return;
    }

    if (!dragged || periodNo > 6 || !onDropMove) {
      setDraggingSession(null);
      setHoverValidation(null);
      return;
    }

    if (row.divisionId !== undefined && row.divisionId !== dragged.division_id) {
      setRollingBackId(dragged.id);
      setTimeout(() => setRollingBackId(null), 650);
      setDraggingSession(null);
      return;
    }

    try {
      await onDropMove(dragged, row.dayOfWeek, periodNo);
      setHoverValidation(null);
    } catch {
      setRollingBackId(dragged.id);
      setTimeout(() => setRollingBackId(null), 650);
    } finally {
      setDraggingSession(null);
    }
  };

  const colCountTotal = 1 + columns.length;

  return (
    <div className="space-y-2.5 ui-panel-enter">
      {/* Live Drag Validation Banner + Faculty Color Chips */}
      {(hoverValidation || legendFaculty.length > 0 || editable) && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[11px] shadow-2xs">
          {hoverValidation ? (
            <div
              className={`flex flex-1 items-center gap-2 rounded-md px-2.5 py-1 font-semibold ${
                hoverValidation.status === "RED"
                  ? "border border-rose-200 bg-rose-50 text-rose-800"
                  : hoverValidation.status === "YELLOW"
                    ? "border border-amber-200 bg-amber-50 text-amber-800"
                    : "border border-emerald-200 bg-emerald-50 text-emerald-800"
              }`}
            >
              <span className="rounded bg-white/80 px-1.5 py-0.5 text-[10px] font-bold uppercase">
                {hoverValidation.status}
              </span>
              <span className="truncate">{hoverValidation.summary_message}</span>
            </div>
          ) : legendFaculty.length > 0 ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] font-bold uppercase tracking-wide text-slate-400 mr-0.5">
                Faculty:
              </span>
              {legendFaculty.map((lf) => (
                <span
                  key={lf.code}
                  className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-slate-700"
                >
                  <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: lf.color }} />
                  {lf.code}
                </span>
              ))}
            </div>
          ) : (
            <span className="text-slate-500">Timetable workspace ready. Drag blocks or click a slot to schedule.</span>
          )}
          {editable && (
            <span className="text-[10px] font-medium text-slate-500">
              {coordinatedMode ? "Coordinated Labs ON (parallel batches move together)" : "Single-Batch Mode ON"}
            </span>
          )}
        </div>
      )}

      {/* V16 Modern Timetable Container */}
      <div
        className="table-wrapper rounded-xl border border-slate-200 bg-white shadow-xs"
        tabIndex={0}
        role="region"
        aria-labelledby={captionId}
      >
        <table className="w-full min-w-[1100px] border-separate border-spacing-0 text-left text-xs">
          <caption id={captionId} className="sr-only">
            {caption}
          </caption>
          <thead className="sticky top-0 z-10 bg-[#1E3A5F] text-white">
            <tr>
              <th className="sticky left-0 z-20 w-40 border-b border-r border-slate-700/60 bg-[#1E3A5F] px-3 py-2.5 font-semibold">
                {viewMode === "DIVISION" ? "Day / Class" : viewMode === "FACULTY" ? "Weekday" : "Weekday / Lab"}
              </th>
              {columns.map((col, cIdx) => {
                if (col.kind === "BREAK") {
                  const bm = col.breakMeta;
                  return (
                    <th
                      key={`brk-hdr-${cIdx}-${bm.id}`}
                      title={`${bm.label}: ${fmt12hLocal(bm.start_time)} – ${fmt12hLocal(bm.end_time)} (${bm.duration_minutes}m)`}
                      className="w-8 min-w-[32px] max-w-[32px] border-b border-r border-amber-300/60 bg-amber-100/95 px-0.5 py-2 text-center align-middle font-bold text-[#1E3A5F]"
                    >
                      <span className="inline-block text-[9px] font-bold tracking-widest uppercase [writing-mode:vertical-rl] rotate-180 select-none">
                        BREAK
                      </span>
                    </th>
                  );
                }

                const isP7 = col.periodNo === 7;
                const widthStyle = isP7
                  ? { width: `${Math.max(110, Math.min(200, Math.round(148 * (p7Duration / 60))))}px` }
                  : undefined;

                return (
                  <th
                    key={`p-hdr-${col.periodNo}`}
                    style={widthStyle}
                    className={`border-b border-r border-slate-700/50 px-2 py-2 text-center font-semibold last:border-r-0 ${
                      isP7 ? "bg-[#17304F]" : ""
                    }`}
                  >
                    <div className="flex items-center justify-center gap-1">
                      <span>P{col.periodNo}</span>
                      {isP7 && (
                        <span className="rounded bg-white/15 px-1.5 py-0.2 text-[9px] font-mono font-semibold text-amber-200">
                          {p7Duration}m
                        </span>
                      )}
                      {isP7 && p7EntireLocked && <Lock className="h-3 w-3 text-amber-300" />}
                    </div>
                    <div className="text-[10px] font-normal text-slate-200">
                      {fmt12hLocal(col.startTime)}–{fmt12hLocal(col.endTime)}
                    </div>
                    {isP7 && editable && (onToggleEntireP7Lock || onOpenP7Manager) && (
                      <div className="mt-1 flex items-center justify-center gap-1">
                        {onToggleEntireP7Lock && (
                          <button
                            type="button"
                            onClick={onToggleEntireP7Lock}
                            title={p7EntireLocked ? "Unlock entire P7 column" : "Lock entire P7 column"}
                            className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[9px] font-semibold transition ${
                              p7EntireLocked
                                ? "bg-amber-400 text-slate-900"
                                : "bg-white/15 text-white hover:bg-white/25"
                            }`}
                          >
                            {p7EntireLocked ? <Lock className="h-2.5 w-2.5" /> : <Unlock className="h-2.5 w-2.5" />}
                            {p7EntireLocked ? "P7 Locked" : "Lock P7"}
                          </button>
                        )}
                        {onOpenP7Manager && (
                          <button
                            type="button"
                            onClick={() => onOpenP7Manager(null)}
                            className="inline-flex items-center gap-0.5 rounded bg-white/15 px-1.5 py-0.5 text-[9px] font-semibold text-white hover:bg-white/25 transition"
                          >
                            <SlidersHorizontal className="h-2.5 w-2.5" /> Manage
                          </button>
                        )}
                      </div>
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={colCountTotal} className="px-6 py-10 text-center text-xs text-slate-500">
                  No timetable sessions scheduled yet in this view.
                </td>
              </tr>
            ) : (
              rows.map((row, rowIdx) => {
                const cells: React.ReactNode[] = [];
                let skipPeriodNo: number | null = null;

                for (let cIdx = 0; cIdx < columns.length; cIdx++) {
                  const col = columns[cIdx];

                  if (col.kind === "BREAK") {
                    const bm = col.breakMeta;
                    cells.push(
                      <td
                        key={`${row.key}-brk-${bm.id}`}
                        title={`${bm.label}: ${fmt12hLocal(bm.start_time)} – ${fmt12hLocal(bm.end_time)}`}
                        className="w-8 min-w-[32px] max-w-[32px] border-b border-r border-amber-200/80 bg-amber-50/75 p-0.5 text-center align-middle"
                      >
                        {rowIdx === 0 || rowIdx % 5 === 0 ? (
                          <span className="inline-block text-[8px] font-bold tracking-widest text-amber-800/80 [writing-mode:vertical-rl] rotate-180 select-none">
                            BREAK
                          </span>
                        ) : null}
                      </td>,
                    );
                    continue;
                  }

                  const periodNo = col.periodNo;
                  if (skipPeriodNo === periodNo) {
                    skipPeriodNo = null;
                    continue;
                  }

                  const slotSessions = row.sessions.filter(
                    (s) => periodNo >= s.start_period && periodNo < s.start_period + s.duration_periods,
                  );

                  // P7 column
                  if (periodNo === 7) {
                    const p7Act = row.p7Activity;
                    const p7Blocks = row.sessions.filter((s) => s.start_period === 7);
                    const cellKey7 = `${row.key}-7`;
                    const isHover7 = hoverTargetKey === cellKey7;
                    let p7HoverCls = "";
                    if (isHover7 && hoverValidation) {
                      p7HoverCls =
                        hoverValidation.status === "RED"
                          ? "bg-rose-100/80 ring-2 ring-inset ring-rose-500"
                          : hoverValidation.status === "YELLOW"
                            ? "bg-amber-100/80 ring-2 ring-inset ring-amber-500"
                            : "bg-emerald-100/80 ring-2 ring-inset ring-emerald-500";
                    }

                    cells.push(
                      <td
                        key={`${row.key}-p7`}
                        onDragOver={(e) => handleDragOverCell(e, row, 7)}
                        onDrop={(e) => handleDropOnCell(e, row, 7)}
                        className={`border-b border-slate-200 bg-slate-50/80 p-1.5 align-top transition-colors ${p7HoverCls}`}
                      >
                        {p7Blocks.length > 0 ? (
                          <div className="space-y-1">
                            {p7Blocks.map((s) => (
                              <div
                                key={s.id}
                                onClick={() => editable && onSelectSession?.(s)}
                                style={{ borderLeftColor: s.faculty_color_hex || "#1E3A5F", borderLeftWidth: "3px" }}
                                className="group rounded-md border border-slate-200 bg-white px-2 py-1 text-[10px] shadow-2xs cursor-pointer hover:shadow-xs"
                              >
                                <div className="flex items-center justify-between gap-1 font-bold text-slate-900">
                                  <span className="truncate">{s.subject_short_name || s.custom_label}</span>
                                  {s.is_locked && <Lock className="h-2.5 w-2.5 text-amber-700 shrink-0" />}
                                </div>
                                <div className="mt-0.5 flex items-center justify-between text-[9px] text-slate-500 font-mono">
                                  <span>{s.display_faculty_code}</span>
                                  <span>{s.room_code}</span>
                                </div>
                              </div>
                            ))}
                          </div>
                        ) : p7Act ? (
                          <div
                            className={`rounded-md border px-2 py-1.5 text-[11px] transition ${
                              p7Act.is_locked
                                ? "border-amber-300 bg-amber-50/70 text-amber-950"
                                : "border-slate-200 bg-white text-slate-700"
                            }`}
                          >
                            <div className="flex items-center justify-between gap-1">
                              <span className="font-semibold leading-snug">{row.p7Title || p7Act.title}</span>
                              {editable && onToggleP7BlockLock && (
                                <button
                                  type="button"
                                  title={p7Act.individual_locked ? "Unlock P7 block" : "Lock P7 block"}
                                  onClick={() => onToggleP7BlockLock(p7Act)}
                                  className={`rounded p-0.5 ${
                                    p7Act.is_locked ? "text-amber-800" : "text-slate-300 hover:text-slate-600"
                                  }`}
                                >
                                  {p7Act.is_locked ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
                                </button>
                              )}
                            </div>
                            {editable && onOpenP7Manager && (
                              <button
                                type="button"
                                onClick={() => onOpenP7Manager(p7Act)}
                                className="mt-1 inline-flex items-center gap-0.5 text-[9px] font-semibold text-[#1E3A5F] hover:underline"
                              >
                                <Clock className="h-2.5 w-2.5" /> Configure / Replace
                              </button>
                            )}
                          </div>
                        ) : row.p7Title ? (
                          <div className="rounded-md border border-slate-200 bg-white px-2 py-1.5 text-[11px] font-medium text-slate-700">
                            {row.p7Title}
                          </div>
                        ) : editable && onClickEmptySlot && allowP7BuilderDrop && row.dayOfWeek !== undefined ? (
                          <button
                            type="button"
                            onClick={() => onClickEmptySlot(row.dayOfWeek!, 7, row.divisionId)}
                            className="flex min-h-[48px] w-full items-center justify-center rounded-md border border-dashed border-slate-300 text-[10px] text-slate-400 hover:border-[#1E3A5F] hover:bg-slate-100 hover:text-[#1E3A5F]"
                          >
                            <Plus className="h-3 w-3 mr-0.5" /> P7
                          </button>
                        ) : (
                          <div className="flex min-h-[48px] items-center justify-center text-slate-300">—</div>
                        )}
                      </td>,
                    );
                    continue;
                  }

                  const startingHere = slotSessions.filter((s) => s.start_period === periodNo);
                  const nextPeriod = columns[cIdx + 1]?.kind === "PERIOD" ? columns[cIdx + 1] : null;
                  const allMerged2Hr =
                    startingHere.length > 0 &&
                    startingHere.every((s) => s.duration_periods === 2) &&
                    slotSessions.length === startingHere.length &&
                    nextPeriod !== null &&
                    nextPeriod.kind === "PERIOD" &&
                    nextPeriod.periodNo === periodNo + 1;

                  const colSpan = allMerged2Hr ? 2 : 1;
                  if (allMerged2Hr) skipPeriodNo = periodNo + 1;

                  const cellKey = `${row.key}-${periodNo}`;
                  const isHoverCell = hoverTargetKey === cellKey;
                  const isSlotHighlighted =
                    highlightedSlot &&
                    highlightedSlot.dayOfWeek === row.dayOfWeek &&
                    highlightedSlot.periodNo === periodNo &&
                    (highlightedSlot.divisionId === undefined || highlightedSlot.divisionId === row.divisionId);

                  let hoverBg = "";
                  if (isHoverCell && hoverValidation) {
                    hoverBg =
                      hoverValidation.status === "RED"
                        ? "bg-rose-100/80 ring-2 ring-inset ring-rose-500"
                        : hoverValidation.status === "YELLOW"
                          ? "bg-amber-100/80 ring-2 ring-inset ring-amber-500"
                          : "bg-emerald-100/80 ring-2 ring-inset ring-emerald-500";
                  } else if (isHoverCell) {
                    hoverBg = "bg-sky-50 ring-2 ring-inset ring-sky-400";
                  } else if (isSlotHighlighted) {
                    hoverBg =
                      highlightedSlot?.tone === "focus"
                        ? "bg-sky-50/80 ring-2 ring-inset ring-sky-500"
                        : "bg-rose-50/70 ring-2 ring-inset ring-rose-400";
                  }

                  cells.push(
                    <td
                      key={`${row.key}-p${periodNo}`}
                      colSpan={colSpan}
                      onDragOver={(e) => handleDragOverCell(e, row, periodNo)}
                      onDragLeave={() => {
                        if (hoverTargetKey === cellKey) {
                          setHoverTargetKey(null);
                        }
                      }}
                      onDrop={(e) => handleDropOnCell(e, row, periodNo)}
                      className={`border-b border-r border-slate-200 p-1.5 align-top transition-colors ${hoverBg} ${
                        allMerged2Hr ? "bg-indigo-50/20" : ""
                      }`}
                    >
                      {startingHere.length === 0 ? (
                        editable && onClickEmptySlot && row.dayOfWeek !== undefined ? (
                          <button
                            type="button"
                            onClick={() => onClickEmptySlot(row.dayOfWeek!, periodNo, row.divisionId)}
                            className={`flex min-h-[58px] w-full items-center justify-center rounded-md border border-dashed text-[10px] transition ${
                              draggingSession || draggingPaletteItem
                                ? "border-sky-300 bg-sky-50/40 text-sky-700"
                                : "border-slate-200/80 text-slate-400 hover:border-[#1E3A5F] hover:bg-slate-50 hover:text-[#1E3A5F]"
                            }`}
                          >
                            {draggingSession || draggingPaletteItem ? `Drop P${periodNo}` : "+ Place"}
                          </button>
                        ) : (
                          <div
                            className={`flex min-h-[58px] items-center justify-center rounded border border-dashed text-[10px] ${
                              draggingSession || draggingPaletteItem
                                ? "border-sky-300 bg-sky-50/30 text-sky-600"
                                : "border-transparent text-slate-300"
                            }`}
                          >
                            {draggingSession || draggingPaletteItem ? `Drop P${periodNo}` : "—"}
                          </div>
                        )
                      ) : (
                        <div className="space-y-1.5">
                          {startingHere.map((s) => {
                            const visibleByFilter = matchesFilter(s);
                            const isLab = s.session_type === "PRACTICAL";
                            const isCoordSibling = draggingSession && coordinatedSiblingIds.has(s.id);
                            const isSelected = selectedSet.has(s.id);
                            const isHighlighted = highlightedSet.has(s.id);
                            const isSplitPartner = hoveredSplitGroup && s.split_group_id === hoveredSplitGroup;
                            const isRollingBack = rollingBackId === s.id;
                            const accentHex = s.faculty_color_hex || "#1E3A5F";

                            return (
                              <div
                                key={s.id}
                                ref={isHighlighted ? highlightRef : undefined}
                                draggable={editable}
                                onDragStart={(e) => {
                                  if (!editable) return;
                                  setDraggingSession(s);
                                  e.dataTransfer.effectAllowed = "move";
                                  e.dataTransfer.setData("text/plain", String(s.id));
                                }}
                                onDragEnd={() => {
                                  setDraggingSession(null);
                                  setHoverTargetKey(null);
                                  setHoverValidation(null);
                                  lastDryRunKeyRef.current = "";
                                }}
                                onMouseEnter={() => {
                                  if (s.split_group_id) setHoveredSplitGroup(s.split_group_id);
                                }}
                                onMouseLeave={() => {
                                  if (s.split_group_id) setHoveredSplitGroup(null);
                                }}
                                onClick={() => {
                                  if (selectionMode && onToggleSelectSession) {
                                    onToggleSelectSession(s.id);
                                    return;
                                  }
                                  if (editable && onSelectSession) {
                                    onSelectSession(s);
                                  }
                                }}
                                style={{ borderLeftColor: accentHex, borderLeftWidth: "4px" }}
                                className={`group relative w-full rounded-md border px-2 py-1.5 text-left transition ${
                                  visibleByFilter ? "opacity-100" : "opacity-25"
                                } ${
                                  s.is_provisional
                                    ? "border-dashed border-purple-400 bg-purple-50/70 text-purple-950"
                                    : isLab
                                      ? "border-indigo-200 bg-indigo-50/50 text-slate-900"
                                      : "border-slate-200 bg-white text-slate-900"
                                } ${editable ? "cursor-grab active:cursor-grabbing hover:shadow-sm" : "cursor-default"} ${
                                  isCoordSibling ? "bg-indigo-100/60 ring-2 ring-indigo-500" : ""
                                } ${isHighlighted ? "bg-rose-50/60 ring-2 ring-rose-500" : ""} ${
                                  isSplitPartner ? "bg-teal-50/50 ring-2 ring-teal-500" : ""
                                } ${isSelected ? "bg-sky-50 ring-2 ring-[#1E3A5F]" : ""} ${
                                  isRollingBack ? "bg-rose-100 ring-2 ring-rose-600" : ""
                                }`}
                              >
                                <div className="flex items-start justify-between gap-1">
                                  <div className="flex min-w-0 items-center gap-1">
                                    {selectionMode && editable && (
                                      <button
                                        type="button"
                                        onClick={(ev) => {
                                          ev.stopPropagation();
                                          onToggleSelectSession?.(s.id);
                                        }}
                                        aria-label={`Select session ${s.subject_short_name}`}
                                        className="shrink-0 text-[#1E3A5F]"
                                      >
                                        {isSelected ? (
                                          <CheckSquare className="h-3.5 w-3.5" />
                                        ) : (
                                          <Square className="h-3.5 w-3.5 text-slate-400" />
                                        )}
                                      </button>
                                    )}
                                    <span className="truncate text-[11px] font-bold leading-tight text-slate-900">
                                      {s.practical_group_name ? `${s.practical_group_name}: ` : ""}
                                      {s.subject_short_name}
                                    </span>
                                  </div>

                                  <div className="flex shrink-0 items-center gap-0.5">
                                    {s.split_group_id && (
                                      <span
                                        title="Split 1+1 practical part (linked 1h segment)"
                                        className="inline-flex items-center gap-0.5 rounded bg-teal-100 px-1 py-0.5 text-[9px] font-bold text-teal-900"
                                      >
                                        <Link2 className="h-2.5 w-2.5" />
                                        {s.split_part_index}/2
                                      </span>
                                    )}
                                    {editable && onQuickDeleteSession && !s.is_locked && (
                                      <button
                                        type="button"
                                        title="Remove block from slot"
                                        aria-label={`Remove ${s.subject_short_name}`}
                                        onClick={(ev) => {
                                          ev.stopPropagation();
                                          onQuickDeleteSession(s);
                                        }}
                                        className="rounded p-0.5 text-slate-300 opacity-0 transition group-hover:opacity-100 hover:bg-rose-100 hover:text-rose-700"
                                      >
                                        <Trash2 className="h-3 w-3" />
                                      </button>
                                    )}
                                    {editable && onQuickToggleLock ? (
                                      <button
                                        type="button"
                                        title={s.is_locked ? "Locked — click to unlock" : "Unlocked — click to lock"}
                                        aria-label={s.is_locked ? "Unlock block" : "Lock block"}
                                        onClick={(ev) => {
                                          ev.stopPropagation();
                                          onQuickToggleLock(s);
                                        }}
                                        className={`rounded p-0.5 transition ${
                                          s.is_locked
                                            ? "bg-amber-100 text-amber-800 hover:bg-amber-200"
                                            : "text-slate-300 opacity-0 group-hover:opacity-100 hover:bg-slate-100 hover:text-slate-600"
                                        }`}
                                      >
                                        {s.is_locked ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
                                      </button>
                                    ) : (
                                      s.is_locked && <Lock className="h-3 w-3 text-amber-700" />
                                    )}
                                    {editable && !s.is_locked && (
                                      <Move className="h-2.5 w-2.5 text-slate-300 opacity-0 group-hover:opacity-100" />
                                    )}
                                  </div>
                                </div>

                                <div className="mt-1 flex items-center justify-between gap-1 text-[10px]">
                                  <span
                                    className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono font-bold text-white"
                                    style={{ backgroundColor: accentHex }}
                                  >
                                    {s.display_faculty_code}
                                  </span>
                                  <span className="truncate font-mono text-slate-600">
                                    {viewMode === "DIVISION" ? s.room_code : `${s.division_name}·${s.room_code}`}
                                  </span>
                                </div>

                                {s.duration_periods === 2 && (
                                  <div className="mt-0.5 text-[9px] font-semibold uppercase tracking-wide text-indigo-700">
                                    2h Continuous Lab
                                  </div>
                                )}
                                {s.is_provisional && (
                                  <div className="mt-0.5 text-[9px] font-bold uppercase text-purple-700">
                                    Provisional
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </td>,
                  );
                }

                return (
                  <tr key={row.key} className="hover:bg-slate-50/40">
                    <th className="sticky left-0 z-10 border-b border-r border-slate-200 bg-white px-3 py-2 align-top font-semibold text-slate-800">
                      <div className="font-bold text-[#1E3A5F]">{row.title}</div>
                      {row.subtitle && <div className="text-[10px] font-normal text-slate-500">{row.subtitle}</div>}
                    </th>
                    {cells}
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
