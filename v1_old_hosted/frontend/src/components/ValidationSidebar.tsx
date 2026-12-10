"use client";

import { useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  History,
  Lock,
  Redo2,
  ShieldAlert,
  Undo2,
  XCircle,
} from "lucide-react";
import { StatusBadge } from "@/components/StatusBadge";
import { ValidationNotification, VersionProjection } from "@/types/timetable";

interface ValidationSidebarProps {
  projection: VersionProjection;
  canEdit: boolean;
  busyUndoRedo: boolean;
  onUndo: () => Promise<void>;
  onRedo: () => Promise<void>;
  onFocusNotification: (notif: ValidationNotification) => void;
  onFocusSessionId: (sessionId: number, divisionName: string) => void;
  onUnlockAllSelected?: (sessionIds: number[]) => Promise<void>;
  onResolveConflict?: (notif: ValidationNotification) => Promise<void>;
}

export function ValidationSidebar({
  projection,
  canEdit,
  busyUndoRedo,
  onUndo,
  onRedo,
  onFocusNotification,
  onFocusSessionId,
  onResolveConflict,
}: ValidationSidebarProps) {
  const [tab, setTab] = useState<"ALERTS" | "LOCKS" | "HISTORY">("ALERTS");
  const [severityFilter, setSeverityFilter] = useState<"ALL" | "RED" | "YELLOW">("ALL");

  const notifications = useMemo(() => {
    const raw = projection.cross_check.notifications || [];
    if (severityFilter === "ALL") return raw;
    return raw.filter((n) => n.severity === severityFilter);
  }, [projection.cross_check.notifications, severityFilter]);

  const redCount = (projection.cross_check.notifications || []).filter((n) => n.severity === "RED").length;
  const yellowCount = (projection.cross_check.notifications || []).filter((n) => n.severity === "YELLOW").length;
  const lockedSessions = useMemo(
    () => projection.sessions.filter((s) => s.is_locked),
    [projection.sessions],
  );

  const health = projection.cross_check.health || (redCount > 0 ? "INVALID" : yellowCount > 0 ? "WARNINGS" : "VALID");

  return (
    <aside
      aria-label="Live Validation and History Sidebar"
      className="flex w-full shrink-0 flex-col rounded-xl border border-slate-200 bg-white shadow-xs xl:w-88"
    >
      {/* Overall Health Header */}
      <div className="border-b border-slate-200 p-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            {health === "VALID" && <CheckCircle2 className="h-5 w-5 text-emerald-600" />}
            {health === "WARNINGS" && <AlertTriangle className="h-5 w-5 text-amber-600" />}
            {health === "INVALID" && <XCircle className="h-5 w-5 text-rose-600" />}
            <div>
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                Schedule Validation Engine
              </div>
              <div className="text-sm font-bold text-slate-900">
                Health: <StatusBadge status={health} />
              </div>
            </div>
          </div>
          <div className="text-right text-[11px] font-mono">
            <div className={redCount > 0 ? "font-bold text-rose-700" : "text-emerald-700"}>
              {redCount} Hard Error{redCount === 1 ? "" : "s"}
            </div>
            <div className="text-amber-700">
              {yellowCount} Warning{yellowCount === 1 ? "" : "s"}
            </div>
          </div>
        </div>

        {/* Undo / Redo Strip */}
        {canEdit && (
          <div className="mt-3 flex items-center gap-2 border-t border-slate-100 pt-3">
            <button
              type="button"
              disabled={busyUndoRedo || !projection.history?.can_undo}
              onClick={onUndo}
              className="flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
            >
              <Undo2 className="h-3.5 w-3.5" /> Undo
            </button>
            <button
              type="button"
              disabled={busyUndoRedo || !projection.history?.can_redo}
              onClick={onRedo}
              className="flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
            >
              <Redo2 className="h-3.5 w-3.5" /> Redo
            </button>
          </div>
        )}
      </div>

      {/* Sub-Tabs */}
      <div className="flex border-b border-slate-200 bg-slate-50 text-[11px] font-semibold">
        <button
          type="button"
          onClick={() => setTab("ALERTS")}
          className={`flex-1 py-2 border-b-2 transition ${
            tab === "ALERTS"
              ? "border-[#1E3A5F] bg-white text-[#1E3A5F]"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          Alerts ({redCount + yellowCount})
        </button>
        <button
          type="button"
          onClick={() => setTab("LOCKS")}
          className={`flex-1 py-2 border-b-2 transition ${
            tab === "LOCKS"
              ? "border-[#1E3A5F] bg-white text-[#1E3A5F]"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          Locks ({lockedSessions.length})
        </button>
        <button
          type="button"
          onClick={() => setTab("HISTORY")}
          className={`flex-1 py-2 border-b-2 transition ${
            tab === "HISTORY"
              ? "border-[#1E3A5F] bg-white text-[#1E3A5F]"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          History ({projection.history?.entries.length || 0})
        </button>
      </div>

      {/* Content */}
      <div className="max-h-[680px] flex-1 overflow-y-auto p-3 space-y-2.5">
        {tab === "ALERTS" && (
          <>
            <div className="flex items-center gap-1 text-[11px]">
              {(["ALL", "RED", "YELLOW"] as const).map((lvl) => (
                <button
                  key={lvl}
                  type="button"
                  onClick={() => setSeverityFilter(lvl)}
                  className={`rounded-md px-2 py-1 font-semibold ${
                    severityFilter === lvl
                      ? "bg-[#1E3A5F] text-white"
                      : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                  }`}
                >
                  {lvl === "ALL" ? "All" : lvl === "RED" ? `Errors (${redCount})` : `Warnings (${yellowCount})`}
                </button>
              ))}
            </div>

            {notifications.length === 0 ? (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-4 text-center text-xs text-emerald-800">
                <CheckCircle2 className="mx-auto mb-1 h-5 w-5 text-emerald-600" />
                No active {severityFilter !== "ALL" ? severityFilter.toLowerCase() : ""} rule violations or warnings!
              </div>
            ) : (
              notifications.map((n) => {
                const isRed = n.severity === "RED";
                return (
                  <div
                    key={n.id}
                    className={`w-full rounded-xl border p-3 text-left text-xs transition hover:shadow-sm ${
                      isRed
                        ? "border-rose-200 border-l-4 border-l-rose-600 bg-rose-50/50"
                        : "border-amber-200 border-l-4 border-l-amber-500 bg-amber-50/50"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="font-bold text-slate-900 flex items-center gap-1">
                        {isRed ? (
                          <ShieldAlert className="h-3.5 w-3.5 text-rose-600 shrink-0" />
                        ) : (
                          <AlertTriangle className="h-3.5 w-3.5 text-amber-600 shrink-0" />
                        )}
                        <span>{n.title}</span>
                      </div>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[9px] font-bold uppercase ${
                          isRed ? "bg-rose-100 text-rose-800" : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {n.severity}
                      </span>
                    </div>

                    <div className="mt-1 flex flex-wrap gap-1 text-[10px] font-mono text-slate-600">
                      {n.division_name && <span className="rounded bg-white px-1.5 py-0.5 border border-slate-200">{n.division_name}</span>}
                      {n.day_name && <span className="rounded bg-white px-1.5 py-0.5 border border-slate-200">{n.day_name}</span>}
                      {n.start_period && <span className="rounded bg-white px-1.5 py-0.5 border border-slate-200">P{n.start_period}</span>}
                      {n.faculty_code && <span className="rounded bg-white px-1.5 py-0.5 border border-slate-200">{n.faculty_code}</span>}
                      {n.room_code && <span className="rounded bg-white px-1.5 py-0.5 border border-slate-200">{n.room_code}</span>}
                    </div>

                    <p className="mt-1.5 text-[11px] leading-snug text-slate-700">{n.explanation}</p>
                    {n.suggested_fix && (
                      <p className="mt-1 text-[10px] font-medium text-[#1E3A5F]">
                        Suggested fix: {n.suggested_fix}
                      </p>
                    )}
                    <div className="mt-2 flex items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => onFocusNotification(n)}
                        className="text-[10px] font-semibold text-sky-700 underline hover:text-sky-900"
                      >
                        Click to locate &amp; highlight →
                      </button>
                      {isRed && canEdit && n.affected_session_ids.length > 0 && onResolveConflict && (
                        <button
                          type="button"
                          onClick={() => void onResolveConflict(n)}
                          className="rounded-md bg-[#1E3A5F] px-2 py-1 text-[10px] font-semibold text-white hover:bg-[#152943]"
                        >
                          Resolve Clash
                        </button>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </>
        )}

        {tab === "LOCKS" && (
          <div className="space-y-2">
            {lockedSessions.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
                No locked blocks yet. Click the lock icon on any lecture or practical block to pin it.
              </div>
            ) : (
              lockedSessions.map((ls) => (
                <button
                  key={ls.id}
                  type="button"
                  onClick={() => onFocusSessionId(ls.id, ls.division_name)}
                  className="flex w-full items-center justify-between gap-2 rounded-lg border border-amber-200 bg-amber-50/40 px-3 py-2 text-left text-xs hover:bg-amber-50"
                >
                  <div className="min-w-0">
                    <div className="truncate font-bold text-slate-900">
                      <Lock className="mr-1 inline h-3 w-3 text-amber-700" />
                      {ls.division_name} {ls.practical_group_name ? `(${ls.practical_group_name})` : ""} — {ls.subject_short_name}
                    </div>
                    <div className="text-[10px] text-slate-600 font-mono">
                      {ls.day_name} P{ls.start_period}
                      {ls.duration_periods === 2 ? `–P${ls.start_period + 1}` : ""} · {ls.display_faculty_code} · {ls.room_code}
                    </div>
                  </div>
                </button>
              ))
            )}
          </div>
        )}

        {tab === "HISTORY" && (
          <div className="space-y-2">
            {(projection.history?.entries || []).length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
                No edits recorded on this version yet.
              </div>
            ) : (
              projection.history!.entries.map((entry) => (
                <div
                  key={entry.id}
                  className={`rounded-lg border px-3 py-2 text-[11px] ${
                    entry.is_undone
                      ? "border-slate-200 bg-slate-50 text-slate-400 line-through"
                      : "border-slate-200 bg-white text-slate-800"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1 font-semibold">
                    <span className="flex items-center gap-1 text-[#1E3A5F]">
                      <History className="h-3 w-3" /> {entry.action_type}
                    </span>
                    <span className="text-[10px] font-mono text-slate-400">{entry.actor_username}</span>
                  </div>
                  <div className="mt-0.5">{entry.summary}</div>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
