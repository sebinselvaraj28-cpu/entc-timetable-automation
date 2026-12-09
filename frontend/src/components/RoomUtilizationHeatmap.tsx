"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowUpDown,
  Building2,
  CalendarDays,
  CheckCircle2,
  Clock,
  Compass,
  DoorOpen,
  FlaskConical,
  Gauge,
  Lock,
  MousePointerClick,
  School,
  SlidersHorizontal,
  X,
} from "lucide-react";
import {
  BreakConfig,
  RoomCellSessionDetail,
  RoomInfo,
  RoomSlotHeatCell,
  RoomUtilizationRoom,
  RoomUtilizationSummary,
} from "@/types/timetable";

interface RoomUtilizationHeatmapProps {
  roomUtilization?: RoomUtilizationSummary | null;
  breaks?: BreakConfig[];
  roomsCatalog?: RoomInfo[];
  onSelectSession?: (sessionId: number, divisionName: string) => void;
  onFocusClassPeriod?: (
    divisionName: string,
    dayOfWeek: number,
    periodNo: number,
    sessionIds: number[],
  ) => void;
  onJumpToTimetable?: () => void;
}

type ViewMode = "ROOM" | "ALL_ROOMS" | "COMPARE";
type TimeGranularity = "WEEKLY" | "DAILY";
type UsageFilter =
  | "ALL"
  | "FREE"
  | "OCCUPIED"
  | "CLASSROOM_LECTURE"
  | "CLASSROOM_PRACTICAL"
  | "LOCKED"
  | "UNAVAILABLE"
  | "CONFLICT";
type SortField =
  | "room_code"
  | "utilization_pct"
  | "occupied_hours"
  | "free_hours"
  | "available_hours"
  | "free_periods_count";

interface InspectedSlotState {
  room: RoomUtilizationRoom;
  cell: RoomSlotHeatCell;
}

function fmtHours(val: number): string {
  const rounded = Math.round(val * 100) / 100;
  return Number.isInteger(rounded) ? `${rounded}h` : `${rounded.toFixed(2).replace(/0$/, "")}h`;
}

function formatSessionTypeLabel(rawType: string): string {
  switch ((rawType || "").toUpperCase()) {
    case "THEORY":
      return "Lecture";
    case "PRACTICAL":
      return "Practical";
    case "TUTORIAL":
      return "Tutorial";
    case "PROJECT":
      return "Project";
    case "TRAINING":
      return "Training";
    case "SPECIAL":
      return "Special";
    default:
      return rawType || "Academic";
  }
}

function getSummaryTier(pct: number): {
  label: string;
  badgeClass: string;
  textClass: string;
  barClass: string;
  cellClass: string;
} {
  if (pct <= 0) {
    return {
      label: "Free / Unoccupied",
      badgeClass: "border-slate-300 bg-slate-100 text-slate-700",
      textClass: "text-slate-600",
      barClass: "bg-slate-400",
      cellClass: "border-dashed border-slate-300 bg-slate-50 text-slate-600",
    };
  }
  if (pct >= 80) {
    return {
      label: "High Occupancy (Valid)",
      badgeClass: "border-rose-300 bg-rose-100 text-rose-900",
      textClass: "text-rose-700",
      barClass: "bg-rose-600",
      cellClass: "border-rose-300 bg-rose-100 text-rose-950",
    };
  }
  if (pct >= 35) {
    return {
      label: "Well-Utilized",
      badgeClass: "border-emerald-300 bg-emerald-100 text-emerald-900",
      textClass: "text-emerald-700",
      barClass: "bg-emerald-600",
      cellClass: "border-emerald-300 bg-emerald-100 text-emerald-950",
    };
  }
  return {
    label: "Moderate / Available Capacity",
    badgeClass: "border-amber-300 bg-amber-100 text-amber-950",
    textClass: "text-amber-700",
    barClass: "bg-amber-500",
    cellClass: "border-amber-300 bg-amber-100 text-amber-950",
  };
}

function getRoomSlotVisual(
  room: RoomUtilizationRoom,
  cell: RoomSlotHeatCell,
  dayPct: number,
): {
  tier: "FREE" | "UNAVAILABLE" | "GREEN" | "YELLOW" | "RED" | "CONFLICT";
  className: string;
  shortTag: string;
} {
  if (cell.has_conflict) {
    return {
      tier: "CONFLICT",
      className:
        "border-rose-600 bg-rose-100 text-rose-950 ring-2 ring-rose-500/40 hover:bg-rose-200",
      shortTag: "CLASH",
    };
  }
  if (!cell.is_available) {
    return {
      tier: "UNAVAILABLE",
      className:
        "border-slate-300 bg-slate-200/80 text-slate-600 hover:border-slate-500",
      shortTag: "BLOCKED",
    };
  }
  if (!cell.occupied) {
    return {
      tier: "FREE",
      className:
        "border-dashed border-slate-300 bg-slate-50 text-slate-600 hover:border-[#1E3A5F] hover:bg-slate-100",
      shortTag: cell.is_p7 && cell.p7_activity_title ? "ACT / FREE" : "FREE",
    };
  }
  if (cell.usage_category === "CLASSROOM_PRACTICAL") {
    return {
      tier: "YELLOW",
      className:
        "border-amber-400 bg-amber-100 text-amber-950 hover:border-amber-600 hover:bg-amber-200/80",
      shortTag: "CLS PR",
    };
  }
  if (dayPct >= 80 || room.utilization_pct >= 80 || cell.is_p7) {
    return {
      tier: "RED",
      className:
        "border-rose-300 bg-rose-100 text-rose-950 hover:border-rose-500 hover:bg-rose-200/80",
      shortTag:
        cell.session_type === "PRACTICAL"
          ? "LAB PR"
          : cell.is_p7
            ? "P7 OCC"
            : "LEC",
    };
  }
  if (room.utilization_pct < 35) {
    return {
      tier: "YELLOW",
      className:
        "border-amber-300 bg-amber-50 text-amber-950 hover:border-amber-500 hover:bg-amber-100",
      shortTag: cell.session_type === "PRACTICAL" ? "PR" : "LEC",
    };
  }
  return {
    tier: "GREEN",
    className:
      "border-emerald-400 bg-emerald-100 text-emerald-950 hover:border-emerald-600 hover:bg-emerald-200/80",
    shortTag:
      cell.session_type === "PRACTICAL"
        ? room.room_type === "LAB"
          ? "LAB PR"
          : "PR"
        : formatSessionTypeLabel(cell.session_type).slice(0, 3).toUpperCase(),
  };
}

function matchesUsageFilter(cell: RoomSlotHeatCell, filter: UsageFilter): boolean {
  switch (filter) {
    case "ALL":
      return true;
    case "FREE":
      return cell.is_available && !cell.occupied;
    case "OCCUPIED":
      return cell.occupied;
    case "CLASSROOM_LECTURE":
      return cell.usage_category === "CLASSROOM_LECTURE";
    case "CLASSROOM_PRACTICAL":
      return cell.usage_category === "CLASSROOM_PRACTICAL";
    case "LOCKED":
      return cell.is_locked;
    case "UNAVAILABLE":
      return !cell.is_available;
    case "CONFLICT":
      return cell.has_conflict;
    default:
      return true;
  }
}

export function RoomUtilizationHeatmap({
  roomUtilization,
  breaks,
  onSelectSession,
  onFocusClassPeriod,
  onJumpToTimetable,
}: RoomUtilizationHeatmapProps) {
  const rooms = useMemo(
    () => (roomUtilization?.rooms ?? []).filter((r) => (r.room_type || "").toUpperCase() === "CLASSROOM"),
    [roomUtilization],
  );

  const [viewMode, setViewMode] = useState<ViewMode>("ROOM");
  const [granularity, setGranularity] = useState<TimeGranularity>("WEEKLY");
  const [selectedDay, setSelectedDay] = useState<number>(0);
  const [usageFilter, setUsageFilter] = useState<UsageFilter>("ALL");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedRoomId, setSelectedRoomId] = useState<number>(0);

  // Comparison sorting
  const [sortField, setSortField] = useState<SortField>("utilization_pct");
  const [sortDesc, setSortDesc] = useState<boolean>(true);

  // Live slot availability finder (Day + Period)
  const [finderDay, setFinderDay] = useState<number>(0);
  const [finderPeriod, setFinderPeriod] = useState<number>(1);

  // Accessible native <dialog> slot detail inspector
  const [inspectedSlot, setInspectedSlot] = useState<InspectedSlotState | null>(null);
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  const tabBaseId = useId();
  const roomMatrixCaptionId = useId();
  const allRoomsCaptionId = useId();
  const compareCaptionId = useId();
  const dialogTitleId = useId();

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (inspectedSlot) {
      if (!dlg.open) dlg.showModal();
    } else if (dlg.open) {
      dlg.close();
    }
  }, [inspectedSlot]);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg || "closedBy" in HTMLDialogElement.prototype) return;
    let pressedOutside = false;
    const isOutside = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    const onDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e)) setInspectedSlot(null);
    };
    dlg.addEventListener("pointerdown", onDown);
    dlg.addEventListener("pointerup", onUp);
    return () => {
      dlg.removeEventListener("pointerdown", onDown);
      dlg.removeEventListener("pointerup", onUp);
    };
  }, []);

  const filteredRooms = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return rooms.filter((r) => {
      if (usageFilter !== "ALL" && !r.heatmap.some((c) => matchesUsageFilter(c, usageFilter))) return false;
      if (!q) return true;
      if (
        r.room_code.toLowerCase().includes(q) ||
        r.room_name.toLowerCase().includes(q) ||
        (r.home_division_name || "").toLowerCase().includes(q) ||
        r.room_type.toLowerCase().includes(q)
      ) {
        return true;
      }
      return r.heatmap.some(
        (c) =>
          c.occupied &&
          (c.division_name.toLowerCase().includes(q) ||
            c.subject_name.toLowerCase().includes(q) ||
            c.subject_short_name.toLowerCase().includes(q) ||
            c.faculty_code.toLowerCase().includes(q) ||
            c.faculty_name.toLowerCase().includes(q) ||
            c.usage_classification.toLowerCase().includes(q)),
      );
    });
  }, [rooms, usageFilter, searchQuery]);

  const activeRoom: RoomUtilizationRoom | undefined = useMemo(() => {
    const byId = filteredRooms.find((r) => r.room_id === selectedRoomId);
    if (byId) return byId;
    return filteredRooms[0] || rooms[0];
  }, [filteredRooms, rooms, selectedRoomId]);

  const periodHeaders = useMemo(() => {
    const src = activeRoom || rooms[0];
    if (!src) return [];
    const seen = new Map<
      number,
      { period_no: number; start_time: string; end_time: string; time_range_label: string; duration_minutes: number }
    >();
    src.heatmap.forEach((cell) => {
      if (!seen.has(cell.period_no)) {
        seen.set(cell.period_no, {
          period_no: cell.period_no,
          start_time: cell.start_time,
          end_time: cell.end_time,
          time_range_label: cell.time_range_label || `${cell.start_time}–${cell.end_time}`,
          duration_minutes: cell.duration_minutes,
        });
      }
    });
    return Array.from(seen.values()).sort((a, b) => a.period_no - b.period_no);
  }, [activeRoom, rooms]);

  const effectiveBreaks = useMemo(() => {
    const src = breaks && breaks.length > 0 ? breaks : roomUtilization?.excluded_breaks || [];
    return src.map((b) => ({
      label: b.label,
      after_period: b.after_period ?? (b.label.toUpperCase().includes("LONG") ? 2 : 4),
      duration_minutes: b.duration_minutes ?? (b.label.toUpperCase().includes("LONG") ? 45 : 15),
      start_time: b.start_time || "",
      end_time: b.end_time || "",
    }));
  }, [breaks, roomUtilization?.excluded_breaks]);

  const breakAfterPeriod = useMemo(
    () => new Map(effectiveBreaks.map((b) => [b.after_period, b])),
    [effectiveBreaks],
  );

  const daysList = useMemo(() => {
    const src = activeRoom || rooms[0];
    if (!src) {
      return [
        { day_of_week: 0, day_name: "MON", day_label: "Monday" },
        { day_of_week: 1, day_name: "TUE", day_label: "Tuesday" },
        { day_of_week: 2, day_name: "WED", day_label: "Wednesday" },
        { day_of_week: 3, day_name: "THU", day_label: "Thursday" },
        { day_of_week: 4, day_name: "FRI", day_label: "Friday" },
      ];
    }
    return src.daily_summary.map((d) => ({
      day_of_week: d.day_of_week,
      day_name: d.day_name,
      day_label: d.day_label,
    }));
  }, [activeRoom, rooms]);

  const visibleDays = useMemo(
    () => (granularity === "DAILY" ? daysList.filter((d) => d.day_of_week === selectedDay) : daysList),
    [daysList, granularity, selectedDay],
  );

  const sortedComparisonRooms = useMemo(() => {
    const copy = [...filteredRooms];
    copy.sort((a, b) => {
      if (sortField === "room_code") {
        const cmp = a.room_code.localeCompare(b.room_code, undefined, { numeric: true });
        return sortDesc ? -cmp : cmp;
      }
      const va = a[sortField];
      const vb = b[sortField];
      if (va !== vb) return sortDesc ? vb - va : va - vb;
      return a.room_code.localeCompare(b.room_code, undefined, { numeric: true });
    });
    return copy;
  }, [filteredRooms, sortField, sortDesc]);

  // Live slot availability explorer across ALL configured rooms
  const slotExplorer = useMemo(() => {
    const freeClassrooms: { room: RoomUtilizationRoom; cell: RoomSlotHeatCell }[] = [];
    const freeLabs: { room: RoomUtilizationRoom; cell: RoomSlotHeatCell }[] = [];
    const freeOther: { room: RoomUtilizationRoom; cell: RoomSlotHeatCell }[] = [];
    const busyOrBlocked: { room: RoomUtilizationRoom; cell: RoomSlotHeatCell }[] = [];

    for (const rm of rooms) {
      const cell = rm.heatmap.find((c) => c.day_of_week === finderDay && c.period_no === finderPeriod);
      if (!cell) continue;
      if (cell.is_available && !cell.occupied) {
        const rt = rm.room_type.toUpperCase();
        if (rt === "CLASSROOM") freeClassrooms.push({ room: rm, cell });
        else if (rt === "LAB") freeLabs.push({ room: rm, cell });
        else freeOther.push({ room: rm, cell });
      } else {
        busyOrBlocked.push({ room: rm, cell });
      }
    }
    return { freeClassrooms, freeLabs, freeOther, busyOrBlocked };
  }, [rooms, finderDay, finderPeriod]);

  // Cross-room availability at the currently inspected cell's (day, period)
  const inspectedSlotPeers = useMemo(() => {
    if (!inspectedSlot) return { freeRooms: [] as RoomUtilizationRoom[], totalFree: 0 };
    const freeRooms = rooms.filter((rm) => {
      if (rm.room_id === inspectedSlot.room.room_id) return false;
      const peer = rm.heatmap.find(
        (c) => c.day_of_week === inspectedSlot.cell.day_of_week && c.period_no === inspectedSlot.cell.period_no,
      );
      return Boolean(peer && peer.is_available && !peer.occupied);
    });
    return { freeRooms, totalFree: freeRooms.length };
  }, [inspectedSlot, rooms]);

  if (!roomUtilization || rooms.length === 0 || !activeRoom) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-6 text-center text-xs text-slate-500 shadow-xs">
        No configured rooms or timetable data available for room-wise utilization analysis.
      </div>
    );
  }

  const totalHoursForTypeShare = roomUtilization.total_lecture_hours + roomUtilization.total_practical_hours;
  const lecSharePct =
    totalHoursForTypeShare > 0
      ? Math.round((roomUtilization.total_lecture_hours / totalHoursForTypeShare) * 100)
      : 0;
  const pracSharePct = totalHoursForTypeShare > 0 ? 100 - lecSharePct : 0;

  const activeRoomTier = getSummaryTier(activeRoom.utilization_pct);

  const handleSortClick = (field: SortField) => {
    if (sortField === field) {
      setSortDesc((v) => !v);
    } else {
      setSortField(field);
      setSortDesc(field !== "room_code");
    }
  };

  const handleModeKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const order: ViewMode[] = ["ROOM", "ALL_ROOMS", "COMPARE"];
    const idx = order.indexOf(viewMode);
    if (e.key === "ArrowRight") {
      e.preventDefault();
      setViewMode(order[(idx + 1) % order.length]);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      setViewMode(order[(idx - 1 + order.length) % order.length]);
    }
  };

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
        {/* Header & Availability Baseline */}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="text-sm font-bold text-[#1E3A5F] flex items-center gap-2">
              <Gauge className="h-4 w-4" /> Classroom Utilization Analytics &amp; Heatmap (Classrooms Only)
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Calculated from classroom allocations only:{" "}
              <span className="font-mono font-semibold text-[#1E3A5F]">
                {rooms.length} classrooms × ({fmtHours(6)} P1–P6 + {roomUtilization.p7_duration_minutes}m P7 ={" "}
                {fmtHours(roomUtilization.hours_per_room_week)}/classroom)
              </span>
              {effectiveBreaks.length > 0 && (
                <>
                  {" · Excluded Breaks: "}
                  <span className="font-semibold text-slate-700">
                    {effectiveBreaks.map((b) => `${b.label} (${b.duration_minutes}m)`).join(", ")}
                  </span>
                </>
              )}
            </p>
          </div>

          {/* Primary Navigation Tabs */}
          <div
            role="tablist"
            aria-label="Room utilization view modes"
            onKeyDown={handleModeKeyDown}
            className="flex flex-wrap border-b border-slate-200 text-xs"
          >
            {(
              [
                { id: "ROOM" as const, label: "Single Room Heatmap", icon: DoorOpen },
                { id: "ALL_ROOMS" as const, label: "All Rooms Overview", icon: Building2 },
                { id: "COMPARE" as const, label: "Compare & Availability", icon: Compass },
              ] as const
            ).map(({ id, label, icon: Icon }) => {
              const selected = viewMode === id;
              return (
                <button
                  key={id}
                  id={`${tabBaseId}-${id}`}
                  role="tab"
                  type="button"
                  aria-selected={selected}
                  tabIndex={selected ? 0 : -1}
                  onClick={() => setViewMode(id)}
                  className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 font-semibold transition ${
                    selected
                      ? "border-[#1E3A5F] text-[#1E3A5F]"
                      : "border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-800"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" /> {label}
                </button>
              );
            })}
          </div>
        </div>

        {/* 4 Summary KPI Cards */}
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-slate-500 font-medium">Department Room Utilization</div>
            <div className="mt-1 text-xl font-bold font-mono text-[#1E3A5F]">
              {roomUtilization.overall_utilization_pct}%
            </div>
            <div className="mt-0.5 text-[11px] text-slate-600 font-mono">
              {fmtHours(roomUtilization.occupied_hours)} occupied / {fmtHours(roomUtilization.total_available_hours)} avail
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-slate-500 font-medium">Classroom Practical Sessions</div>
            <div className="mt-1 flex items-baseline gap-2 font-mono text-sm font-bold text-[#1E3A5F]">
              <span>Cls Occ: {roomUtilization.classroom_utilization_pct}%</span>
              <span className="text-slate-400">·</span>
              <span>{rooms.length} Classrooms</span>
            </div>
            <div className="mt-1 text-[11px] text-slate-600">
              Classroom Practicals:{" "}
              <strong className="font-mono text-amber-800">
                {fmtHours(roomUtilization.classroom_practical_hours)}
              </strong>{" "}
              <span className="text-emerald-700 font-semibold">(Valid)</span>
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-slate-500 font-medium">Lectures vs Practicals Split</div>
            <div className="mt-1 text-sm font-bold font-mono text-[#1E3A5F]">
              Lec {fmtHours(roomUtilization.total_lecture_hours)} ({lecSharePct}%) · PR{" "}
              {fmtHours(roomUtilization.total_practical_hours)} ({pracSharePct}%)
            </div>
            <div className="mt-1.5 flex h-2 w-full overflow-hidden rounded-full bg-slate-200">
              <div className="bg-emerald-600" style={{ width: `${lecSharePct}%` }} title={`Lectures ${lecSharePct}%`} />
              <div className="bg-amber-500" style={{ width: `${pracSharePct}%` }} title={`Practicals ${pracSharePct}%`} />
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-slate-500 font-medium">Available Free Room Capacity</div>
            <div className="mt-1 text-xl font-bold font-mono text-emerald-700">
              {fmtHours(roomUtilization.free_hours)}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-600">
              {roomUtilization.total_free_periods} open periods · Most Free:{" "}
              <strong className="font-mono text-[#1E3A5F]">
                {roomUtilization.most_free_periods_rooms.join(", ") || "None"}
              </strong>
            </div>
          </div>
        </div>

        {/* Dynamic Search + Room Type + Usage Type + Granularity Filter Bar */}
        <search>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative min-w-52">
                <input
                  type="search"
                  aria-label="Filter rooms by code, class, faculty, or subject"
                  placeholder="Search room, class, subject, faculty..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                />
              </div>

              <label className="inline-flex items-center gap-1.5 font-semibold text-slate-700">
                <SlidersHorizontal className="h-3.5 w-3.5 text-[#1E3A5F]" /> Usage:
                <select
                  aria-label="Filter by classroom usage type"
                  value={usageFilter}
                  onChange={(e) => setUsageFilter(e.target.value as UsageFilter)}
                  className="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs font-medium"
                >
                  <option value="ALL">All Slots</option>
                  <option value="FREE">Free / Available Only</option>
                  <option value="OCCUPIED">Occupied Only</option>
                  <option value="CLASSROOM_LECTURE">Classroom Used for Lecture</option>
                  <option value="CLASSROOM_PRACTICAL">Classroom Used for Practical</option>
                  <option value="LOCKED">Locked Sessions</option>
                  <option value="UNAVAILABLE">Restricted / Unavailable</option>
                  <option value="CONFLICT">Genuine Classroom Double-Booking</option>
                </select>
              </label>
            </div>

            {viewMode !== "COMPARE" && (
              <div className="flex flex-wrap items-center gap-2">
                <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5">
                  {(["WEEKLY", "DAILY"] as const).map((g) => (
                    <button
                      key={g}
                      type="button"
                      onClick={() => setGranularity(g)}
                      className={`rounded-md px-2.5 py-1 text-[11px] font-bold transition ${
                        granularity === g ? "bg-[#1E3A5F] text-white" : "text-slate-600 hover:bg-slate-100"
                      }`}
                    >
                      {g === "WEEKLY" ? "Weekly View" : "Daily View"}
                    </button>
                  ))}
                </div>

                {granularity === "DAILY" && (
                  <div className="flex flex-wrap items-center gap-1">
                    {daysList.map((d) => (
                      <button
                        key={d.day_of_week}
                        type="button"
                        onClick={() => setSelectedDay(d.day_of_week)}
                        className={`rounded-md px-2 py-1 text-[11px] font-semibold ${
                          selectedDay === d.day_of_week
                            ? "bg-indigo-700 text-white"
                            : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
                        }`}
                      >
                        {d.day_name}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </search>

        {/* Consistent Color Legend */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px]">
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-bold text-slate-700">Colour Legend:</span>
            <span className="inline-flex items-center gap-1.5 font-medium text-emerald-900">
              <span className="h-3 w-3 rounded border border-emerald-500 bg-emerald-200" />
              Green: Well-Utilized (35%–79% / Lectures &amp; Labs)
            </span>
            <span className="inline-flex items-center gap-1.5 font-medium text-amber-950">
              <span className="h-3 w-3 rounded border border-amber-500 bg-amber-200" />
              Yellow: Moderate Capacity OR Classroom Used for Practical (Valid)
            </span>
            <span className="inline-flex items-center gap-1.5 font-medium text-rose-900">
              <span className="h-3 w-3 rounded border border-rose-400 bg-rose-200" />
              Red: High Occupancy (≥80% / Peak Slot — Informational Only)
            </span>
            <span className="inline-flex items-center gap-1.5 font-medium text-slate-700">
              <span className="h-3 w-3 rounded border border-dashed border-slate-400 bg-slate-100" />
              Free: Available Room Slot
            </span>
            <span className="inline-flex items-center gap-1.5 font-medium text-slate-600">
              <span className="h-3 w-3 rounded border border-slate-400 bg-slate-300" />
              Blocked: Configured Restriction
            </span>
          </div>
          <span className="inline-flex items-center gap-1 text-slate-600 font-medium">
            <MousePointerClick className="h-3.5 w-3.5 text-[#1E3A5F]" />
            Click any cell to inspect details or jump to timetable
          </span>
        </div>

        {/* ================================================================= */}
        {/* TAB 1: SINGLE ROOM HEATMAP (Days across X-axis, Periods on Y-axis) */}
        {/* ================================================================= */}
        {viewMode === "ROOM" && (
          <div className="space-y-4">
            {/* Dynamic Room Selector (Classrooms + Labs + Other) */}
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50/50 p-3 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <label htmlFor="room-heatmap-select" className="font-bold text-[#1E3A5F]">
                  Select Classroom:
                </label>
                <select
                  id="room-heatmap-select"
                  value={activeRoom.room_id}
                  onChange={(e) => setSelectedRoomId(Number(e.target.value))}
                  className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 font-semibold text-[#1E3A5F]"
                >
                  {filteredRooms.map((rm) => (
                    <option key={rm.room_id} value={rm.room_id}>
                      Classroom {rm.room_code} — {rm.room_name} ({rm.utilization_pct}% · {rm.free_periods_count} free)
                    </option>
                  ))}
                </select>
              </div>

              {/* Selected Room Quick Pills */}
              <div className="flex flex-wrap gap-1.5">
                {filteredRooms.map((rm) => {
                  const isSel = rm.room_id === activeRoom.room_id;
                  const rt = rm.room_type.toUpperCase();
                  return (
                    <button
                      key={rm.room_id}
                      type="button"
                      onClick={() => setSelectedRoomId(rm.room_id)}
                      className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold transition ${
                        isSel
                          ? "bg-[#1E3A5F] text-white"
                          : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
                      }`}
                    >
                      {rt === "LAB" ? <FlaskConical className="h-3 w-3" /> : <School className="h-3 w-3" />}
                      <span>{rm.room_code}</span>
                      <span className={`font-mono text-[10px] ${isSel ? "text-sky-200" : "text-slate-500"}`}>
                        {rm.utilization_pct}%
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Selected Room Summary Strip */}
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3 text-xs">
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="font-mono text-sm font-bold text-[#1E3A5F]">
                  Room {activeRoom.room_code}
                </span>
                <span className="text-slate-700 font-medium">{activeRoom.room_name}</span>
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-bold uppercase text-slate-700">
                  {activeRoom.room_type}
                </span>
                {activeRoom.home_division_name && (
                  <span className="rounded-full bg-sky-50 border border-sky-200 px-2 py-0.5 text-[10px] font-semibold text-[#1E3A5F]">
                    Home Room: {activeRoom.home_division_name}
                  </span>
                )}
                {activeRoom.capacity !== null && (
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-mono text-slate-700">
                    Cap: {activeRoom.capacity}
                  </span>
                )}
                <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${activeRoomTier.badgeClass}`}>
                  {activeRoomTier.label}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-4 font-mono text-[11px] text-slate-700">
                <span>
                  Occ: <strong className="text-[#1E3A5F]">{fmtHours(activeRoom.occupied_hours)}</strong> /{" "}
                  {fmtHours(activeRoom.available_hours)} ({activeRoom.utilization_pct}%)
                </span>
                <span>
                  Free: <strong className="text-emerald-700">{fmtHours(activeRoom.free_hours)}</strong> (
                  {activeRoom.free_periods_count} slots)
                </span>
                <span>
                  Lec: <strong>{fmtHours(activeRoom.lecture_hours)}</strong> · PR:{" "}
                  <strong>{fmtHours(activeRoom.practical_hours)}</strong>
                  {activeRoom.classroom_practical_hours > 0 && (
                    <span className="ml-1 text-amber-800">
                      (Cls PR: {fmtHours(activeRoom.classroom_practical_hours)})
                    </span>
                  )}
                </span>
              </div>
            </div>

            {/* Heatmap Grid: Horizontal = Days of the week, Vertical = Periods & Time Intervals */}
            <div
              tabIndex={0}
              role="region"
              aria-labelledby={roomMatrixCaptionId}
              className="table-wrapper overflow-x-auto rounded-lg border border-slate-200"
            >
              <table className="w-full min-w-[780px] border-separate border-spacing-0 text-left text-[11px]">
                <caption id={roomMatrixCaptionId} className="sr-only">
                  Room {activeRoom.room_code} period-by-day occupancy heatmap showing occupied and free intervals
                </caption>
                <thead className="sticky top-0 z-10 bg-slate-100">
                  <tr>
                    <th
                      scope="col"
                      className="sticky left-0 z-20 w-44 border-b border-r border-slate-200 bg-slate-100 px-3 py-2.5 font-bold text-[#1E3A5F]"
                    >
                      Period &amp; Time Interval
                    </th>
                    {visibleDays.map((d) => {
                      const dSummary = activeRoom.daily_summary.find((x) => x.day_of_week === d.day_of_week);
                      const dPct = dSummary?.utilization_pct ?? 0;
                      const dTier = getSummaryTier(dPct);
                      return (
                        <th
                          key={d.day_of_week}
                          scope="col"
                          className="min-w-[140px] border-b border-r border-slate-200 px-2.5 py-2 text-center last:border-r-0"
                        >
                          <div className="font-bold text-[#1E3A5F]">{d.day_label}</div>
                          {dSummary && (
                            <div className={`mt-0.5 font-mono text-[10px] font-semibold ${dTier.textClass}`}>
                              {fmtHours(dSummary.occupied_hours)} / {fmtHours(dSummary.available_hours)} ({dPct}%) ·{" "}
                              {dSummary.free_periods_count} free
                            </div>
                          )}
                        </th>
                      );
                    })}
                  </tr>
                </thead>
                <tbody>
                  {periodHeaders.map((ph) => {
                    const brk = breakAfterPeriod.get(ph.period_no);
                    return (
                      <FragmentRows
                        key={ph.period_no}
                        ph={ph}
                        brk={brk}
                        visibleDays={visibleDays}
                        activeRoom={activeRoom}
                        usageFilter={usageFilter}
                        onInspect={(room, cell) => setInspectedSlot({ room, cell })}
                      />
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* ================================================================= */}
        {/* TAB 2: ALL ROOMS OVERVIEW MATRIX + DAILY SIDE-BY-SIDE EXPLORER    */}
        {/* ================================================================= */}
        {viewMode === "ALL_ROOMS" && (
          <div className="space-y-4">
            <div
              tabIndex={0}
              role="region"
              aria-labelledby={allRoomsCaptionId}
              className="table-wrapper overflow-x-auto rounded-lg border border-slate-200"
            >
              <table className="w-full min-w-[960px] border-separate border-spacing-0 text-left text-[11px]">
                <caption id={allRoomsCaptionId} className="sr-only">
                  All configured rooms weekly or daily period-by-period occupancy heatmap
                </caption>
                <thead className="sticky top-0 z-10 bg-slate-100">
                  <tr>
                    <th
                      scope="col"
                      className="sticky left-0 z-20 border-b border-r border-slate-200 bg-slate-100 px-3 py-2 font-bold text-[#1E3A5F]"
                    >
                      Room
                    </th>
                    <th scope="col" className="border-b border-r border-slate-200 px-3 py-2 font-bold">
                      Type / Home
                    </th>
                    <th scope="col" className="border-b border-r border-slate-200 px-3 py-2 font-bold">
                      Weekly % (Occ / Free)
                    </th>
                    {visibleDays.map((d) => (
                      <th
                        key={d.day_of_week}
                        scope="col"
                        className="border-b border-r border-slate-200 px-2 py-2 text-center font-bold last:border-r-0"
                      >
                        {d.day_name} (P1–P{roomUtilization.working_periods_per_day})
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {filteredRooms.map((rm) => {
                    const tier = getSummaryTier(rm.utilization_pct);
                    return (
                      <tr key={rm.room_id} className="hover:bg-slate-50/70">
                        <th
                          scope="row"
                          className="sticky left-0 z-10 border-b border-r border-slate-200 bg-white px-3 py-2 font-mono font-bold text-[#1E3A5F]"
                        >
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedRoomId(rm.room_id);
                              setViewMode("ROOM");
                            }}
                            className="inline-flex items-center gap-1.5 hover:underline text-left"
                            title={`Inspect Room ${rm.room_code} full heatmap`}
                          >
                            {rm.room_type.toUpperCase() === "LAB" ? (
                              <FlaskConical className="h-3.5 w-3.5 shrink-0" />
                            ) : (
                              <School className="h-3.5 w-3.5 shrink-0" />
                            )}
                            <span>{rm.room_code}</span>
                          </button>
                        </th>
                        <td className="border-b border-r border-slate-200 px-3 py-2">
                          <div className="font-semibold text-slate-800">{rm.room_type}</div>
                          <div className="text-[10px] text-slate-500">
                            {rm.home_division_name ? `Home: ${rm.home_division_name}` : rm.floor || rm.room_name}
                          </div>
                        </td>
                        <td className="border-b border-r border-slate-200 px-3 py-2">
                          <div className="flex items-center justify-between gap-2 font-mono font-semibold">
                            <span className={tier.textClass}>{rm.utilization_pct}%</span>
                            <span className="text-[10px] text-slate-500">
                              {fmtHours(rm.occupied_hours)} / Free {fmtHours(rm.free_hours)}
                            </span>
                          </div>
                          <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                            <div
                              className={`h-full ${tier.barClass}`}
                              style={{ width: `${Math.min(100, rm.utilization_pct)}%` }}
                            />
                          </div>
                          {rm.classroom_practical_hours > 0 && (
                            <div className="mt-0.5 text-[9px] font-semibold text-amber-800">
                              +{fmtHours(rm.classroom_practical_hours)} Classroom Practical
                            </div>
                          )}
                        </td>
                        {visibleDays.map((d) => {
                          const dSum = rm.daily_summary.find((x) => x.day_of_week === d.day_of_week);
                          const dPct = dSum?.utilization_pct ?? 0;
                          const dayCells = rm.heatmap
                            .filter((c) => c.day_of_week === d.day_of_week)
                            .sort((a, b) => a.period_no - b.period_no);
                          return (
                            <td
                              key={d.day_of_week}
                              className="border-b border-r border-slate-200 p-1.5 align-top last:border-r-0"
                            >
                              <div className="flex items-center gap-0.5">
                                {dayCells.map((cell) => {
                                  const vis = getRoomSlotVisual(rm, cell, dPct);
                                  const matched = matchesUsageFilter(cell, usageFilter);
                                  return (
                                    <button
                                      key={cell.period_no}
                                      type="button"
                                      onClick={() => setInspectedSlot({ room: rm, cell })}
                                      title={
                                        cell.occupied
                                          ? `Room ${rm.room_code} · ${d.day_label} P${cell.period_no} (${cell.time_range_label}): ${cell.division_name} ${cell.subject_short_name} (${cell.faculty_code}) [${cell.usage_classification}]`
                                          : cell.is_available
                                            ? `Room ${rm.room_code} · ${d.day_label} P${cell.period_no} (${cell.time_range_label}): FREE / Available`
                                            : `Room ${rm.room_code} · ${d.day_label} P${cell.period_no}: Unavailable`
                                      }
                                      className={`flex h-7 flex-1 flex-col items-center justify-center rounded border px-0.5 text-[9px] font-bold transition ${
                                        vis.className
                                      } ${matched ? "" : "opacity-30"}`}
                                    >
                                      <span className="truncate max-w-full leading-none">
                                        {cell.occupied
                                          ? cell.division_name.replace("-", "")
                                          : cell.is_available
                                            ? `P${cell.period_no}`
                                            : "×"}
                                      </span>
                                      <span className="text-[8px] font-normal opacity-80 leading-none mt-0.5">
                                        {cell.occupied
                                          ? cell.usage_category === "CLASSROOM_PRACTICAL"
                                            ? "PR*"
                                            : cell.subject_short_name.slice(0, 4)
                                          : cell.is_p7
                                            ? "P7"
                                            : ""}
                                      </span>
                                    </button>
                                  );
                                })}
                              </div>
                              <div className="mt-0.5 text-center font-mono text-[9px] text-slate-500">
                                {dSum ? `${fmtHours(dSum.occupied_hours)}/${fmtHours(dSum.available_hours)} (${dPct}%)` : ""}
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* ================================================================= */}
        {/* TAB 3: COMPARE ROOMS, CLASSROOM VS LAB & AVAILABILITY FINDER      */}
        {/* ================================================================= */}
        {viewMode === "COMPARE" && (
          <div className="space-y-5">
            {/* Highlights & Classroom vs Lab Analytical Strip */}
            <div className="grid gap-3 md:grid-cols-3 text-xs">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 space-y-2">
                <div className="font-bold text-[#1E3A5F]">Highest &amp; Lowest Utilized Rooms</div>
                <div className="space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="text-slate-600">Highest Utilized:</span>
                    <span className="font-mono font-bold text-rose-700">
                      {roomUtilization.highest_utilized_rooms.join(", ") || "—"}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-slate-600">Lowest Utilized:</span>
                    <span className="font-mono font-bold text-amber-700">
                      {roomUtilization.lowest_utilized_rooms.join(", ") || "—"}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-slate-600">Maximum Free Periods:</span>
                    <span className="font-mono font-bold text-emerald-700">
                      {roomUtilization.most_free_periods_rooms.join(", ") || "—"}
                    </span>
                  </div>
                </div>
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 space-y-2">
                <div className="font-bold text-[#1E3A5F]">Classrooms vs Dedicated Laboratories</div>
                <div className="space-y-1.5">
                  <div>
                    <div className="flex justify-between text-[11px]">
                      <span>Classrooms ({roomUtilization.classroom_count})</span>
                      <span className="font-mono font-bold">
                        {fmtHours(roomUtilization.classroom_occupied_hours)} /{" "}
                        {fmtHours(roomUtilization.classroom_available_hours)} (
                        {roomUtilization.classroom_utilization_pct}%)
                      </span>
                    </div>
                    <div className="mt-0.5 h-1.5 w-full rounded-full bg-slate-200 overflow-hidden">
                      <div
                        className="h-full bg-[#1E3A5F]"
                        style={{ width: `${Math.min(100, roomUtilization.classroom_utilization_pct)}%` }}
                      />
                    </div>
                  </div>
                  <div>
                    <div className="flex justify-between text-[11px]">
                      <span>Laboratories ({roomUtilization.lab_count})</span>
                      <span className="font-mono font-bold">
                        {fmtHours(roomUtilization.lab_occupied_hours)} /{" "}
                        {fmtHours(roomUtilization.lab_available_hours)} ({roomUtilization.lab_utilization_pct}%)
                      </span>
                    </div>
                    <div className="mt-0.5 h-1.5 w-full rounded-full bg-slate-200 overflow-hidden">
                      <div
                        className="h-full bg-emerald-600"
                        style={{ width: `${Math.min(100, roomUtilization.lab_utilization_pct)}%` }}
                      />
                    </div>
                  </div>
                </div>
              </div>

              <div className="rounded-lg border border-amber-200 bg-amber-50/50 p-3.5 space-y-1.5">
                <div className="font-bold text-amber-950 flex items-center gap-1.5">
                  <CheckCircle2 className="h-4 w-4 text-emerald-700" />
                  Classroom Practicals (Valid Allocations)
                </div>
                <p className="text-[11px] text-slate-700">
                  {roomUtilization.classroom_practical_hours > 0 ? (
                    <>
                      <strong className="font-mono text-amber-950">
                        {fmtHours(roomUtilization.classroom_practical_hours)}
                      </strong>{" "}
                      of practical work is currently running validly inside classroom(s):{" "}
                      <strong className="font-mono">
                        {roomUtilization.rooms_with_classroom_practicals.join(", ")}
                      </strong>
                      .
                    </>
                  ) : (
                    "No practicals are currently overflowing into classrooms; free classrooms remain available whenever labs are busy."
                  )}
                </p>
              </div>
            </div>

            {/* Live Day + Period Room Availability Finder */}
            <div className="rounded-xl border border-[#1E3A5F]/20 bg-slate-50/70 p-4 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="font-bold text-[#1E3A5F] flex items-center gap-1.5">
                    <CalendarDays className="h-4 w-4" /> Find Available Rooms for a Target Day &amp; Period
                  </h3>
                  <p className="text-[11px] text-slate-600">
                    Quickly check free classrooms and laboratories before moving a lecture or practical.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Availability finder day"
                    value={finderDay}
                    onChange={(e) => setFinderDay(Number(e.target.value))}
                    className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 font-semibold text-[#1E3A5F]"
                  >
                    {daysList.map((d) => (
                      <option key={d.day_of_week} value={d.day_of_week}>
                        {d.day_label}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="Availability finder period"
                    value={finderPeriod}
                    onChange={(e) => setFinderPeriod(Number(e.target.value))}
                    className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 font-semibold text-[#1E3A5F]"
                  >
                    {periodHeaders.map((ph) => (
                      <option key={ph.period_no} value={ph.period_no}>
                        P{ph.period_no} ({ph.time_range_label})
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid gap-3 md:grid-cols-2">
                <div className="rounded-lg border border-emerald-200 bg-white p-3 space-y-2">
                  <div className="font-bold text-emerald-800">
                    Free &amp; Available Rooms ({slotExplorer.freeClassrooms.length + slotExplorer.freeLabs.length + slotExplorer.freeOther.length})
                  </div>
                  <div className="space-y-1.5">
                    <div>
                      <div className="text-[10px] font-bold uppercase text-slate-500">
                        Classrooms — Valid for Lectures &amp; Practicals ({slotExplorer.freeClassrooms.length})
                      </div>
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        {slotExplorer.freeClassrooms.length === 0 ? (
                          <span className="text-[11px] text-slate-400">None free</span>
                        ) : (
                          slotExplorer.freeClassrooms.map(({ room, cell }) => (
                            <button
                              key={room.room_id}
                              type="button"
                              onClick={() => setInspectedSlot({ room, cell })}
                              className="rounded-md border border-emerald-300 bg-emerald-50 px-2 py-1 font-mono font-bold text-emerald-900 hover:bg-emerald-100"
                            >
                              {room.room_code}
                              {room.home_division_name ? ` (${room.home_division_name})` : ""}
                            </button>
                          ))
                        )}
                      </div>
                    </div>

                    <div>
                      <div className="text-[10px] font-bold uppercase text-slate-500">
                        Laboratories ({slotExplorer.freeLabs.length})
                      </div>
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        {slotExplorer.freeLabs.length === 0 ? (
                          <span className="text-[11px] text-slate-400">All labs busy</span>
                        ) : (
                          slotExplorer.freeLabs.map(({ room, cell }) => (
                            <button
                              key={room.room_id}
                              type="button"
                              onClick={() => setInspectedSlot({ room, cell })}
                              className="rounded-md border border-sky-300 bg-sky-50 px-2 py-1 font-mono font-bold text-[#1E3A5F] hover:bg-sky-100"
                            >
                              Lab {room.room_code}
                            </button>
                          ))
                        )}
                      </div>
                    </div>

                    {slotExplorer.freeOther.length > 0 && (
                      <div>
                        <div className="text-[10px] font-bold uppercase text-slate-500">
                          Other Configured Rooms ({slotExplorer.freeOther.length})
                        </div>
                        <div className="mt-1 flex flex-wrap gap-1.5">
                          {slotExplorer.freeOther.map(({ room, cell }) => (
                            <button
                              key={room.room_id}
                              type="button"
                              onClick={() => setInspectedSlot({ room, cell })}
                              className="rounded-md border border-slate-300 bg-slate-50 px-2 py-1 font-mono font-bold text-slate-800"
                            >
                              {room.room_code} ({room.room_type})
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                </div>

                <div className="rounded-lg border border-slate-200 bg-white p-3 space-y-1.5">
                  <div className="font-bold text-slate-800">
                    Currently Occupied / Restricted ({slotExplorer.busyOrBlocked.length})
                  </div>
                  <div className="max-h-44 overflow-y-auto space-y-1 pr-1">
                    {slotExplorer.busyOrBlocked.map(({ room, cell }) => (
                      <button
                        key={room.room_id}
                        type="button"
                        onClick={() => setInspectedSlot({ room, cell })}
                        className="flex w-full items-center justify-between gap-2 rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-left text-[11px] hover:border-[#1E3A5F]"
                      >
                        <span className="font-mono font-bold text-[#1E3A5F]">{room.room_code}</span>
                        <span className="flex-1 truncate text-slate-700">
                          {cell.occupied
                            ? `${cell.division_name} · ${cell.subject_short_name} (${cell.faculty_code})${cell.batch_name ? ` [${cell.batch_name}]` : ""}`
                            : cell.usage_classification}
                        </span>
                        <span className="shrink-0 rounded bg-slate-200 px-1.5 py-0.5 text-[9px] font-bold text-slate-700">
                          {cell.is_locked ? "LOCKED" : cell.usage_category === "CLASSROOM_PRACTICAL" ? "CLS PR" : formatSessionTypeLabel(cell.session_type)}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            </div>

            {/* Sortable Room Comparison Table */}
            <div
              tabIndex={0}
              role="region"
              aria-labelledby={compareCaptionId}
              className="table-wrapper overflow-x-auto rounded-lg border border-slate-200"
            >
              <table className="w-full min-w-[900px] border-separate border-spacing-0 text-left text-xs">
                <caption id={compareCaptionId} className="sr-only">
                  Sortable comparison of all configured rooms across occupied hours, free hours, and session usage
                </caption>
                <thead className="sticky top-0 bg-slate-100 text-[11px]">
                  <tr>
                    <th scope="col" className="border-b border-r border-slate-200 px-3 py-2 font-bold">
                      <button
                        type="button"
                        onClick={() => handleSortClick("room_code")}
                        className="inline-flex items-center gap-1 text-[#1E3A5F] hover:underline"
                      >
                        Room <ArrowUpDown className="h-3 w-3" />
                      </button>
                    </th>
                    <th scope="col" className="border-b border-r border-slate-200 px-3 py-2 font-bold">
                      Type / Home
                    </th>
                    <th scope="col" className="border-b border-r border-slate-200 px-3 py-2 font-bold">
                      <button
                        type="button"
                        onClick={() => handleSortClick("occupied_hours")}
                        className="inline-flex items-center gap-1 hover:underline"
                      >
                        Occupied <ArrowUpDown className="h-3 w-3" />
                      </button>
                    </th>
                    <th scope="col" className="border-b border-r border-slate-200 px-3 py-2 font-bold">
                      <button
                        type="button"
                        onClick={() => handleSortClick("available_hours")}
                        className="inline-flex items-center gap-1 hover:underline"
                      >
                        Available <ArrowUpDown className="h-3 w-3" />
                      </button>
                    </th>
                    <th scope="col" className="border-b border-r border-slate-200 px-3 py-2 font-bold">
                      <button
                        type="button"
                        onClick={() => handleSortClick("free_hours")}
                        className="inline-flex items-center gap-1 hover:underline"
                      >
                        Free Hrs <ArrowUpDown className="h-3 w-3" />
                      </button>
                    </th>
                    <th scope="col" className="border-b border-r border-slate-200 px-3 py-2 font-bold">
                      <button
                        type="button"
                        onClick={() => handleSortClick("free_periods_count")}
                        className="inline-flex items-center gap-1 hover:underline"
                      >
                        Free Slots <ArrowUpDown className="h-3 w-3" />
                      </button>
                    </th>
                    <th scope="col" className="border-b border-r border-slate-200 px-3 py-2 font-bold">
                      Lectures / Practicals
                    </th>
                    <th scope="col" className="border-b border-slate-200 px-3 py-2 font-bold">
                      <button
                        type="button"
                        onClick={() => handleSortClick("utilization_pct")}
                        className="inline-flex items-center gap-1 hover:underline"
                      >
                        Utilization % <ArrowUpDown className="h-3 w-3" />
                      </button>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {sortedComparisonRooms.map((rm) => {
                    const tier = getSummaryTier(rm.utilization_pct);
                    return (
                      <tr key={rm.room_id} className="hover:bg-slate-50/70">
                        <th scope="row" className="border-b border-r border-slate-200 px-3 py-2 font-mono font-bold text-[#1E3A5F]">
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedRoomId(rm.room_id);
                              setViewMode("ROOM");
                            }}
                            className="hover:underline"
                          >
                            Room {rm.room_code}
                          </button>
                        </th>
                        <td className="border-b border-r border-slate-200 px-3 py-2 text-[11px]">
                          <div className="font-semibold">{rm.room_type}</div>
                          <div className="text-slate-500">{rm.home_division_name || rm.room_name}</div>
                        </td>
                        <td className="border-b border-r border-slate-200 px-3 py-2 font-mono font-semibold">
                          {fmtHours(rm.occupied_hours)}
                        </td>
                        <td className="border-b border-r border-slate-200 px-3 py-2 font-mono">
                          {fmtHours(rm.available_hours)}
                        </td>
                        <td className="border-b border-r border-slate-200 px-3 py-2 font-mono text-emerald-700 font-semibold">
                          {fmtHours(rm.free_hours)}
                        </td>
                        <td className="border-b border-r border-slate-200 px-3 py-2 font-mono">
                          {rm.free_periods_count}
                        </td>
                        <td className="border-b border-r border-slate-200 px-3 py-2 font-mono text-[11px]">
                          <span>Lec: {fmtHours(rm.lecture_hours)}</span>
                          {" · "}
                          <span>PR: {fmtHours(rm.practical_hours)}</span>
                          {rm.classroom_practical_hours > 0 && (
                            <span className="ml-1 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-900">
                              Cls PR {fmtHours(rm.classroom_practical_hours)}
                            </span>
                          )}
                        </td>
                        <td className="border-b border-slate-200 px-3 py-2">
                          <div className="flex items-center gap-2">
                            <span className={`font-mono font-bold ${tier.textClass}`}>{rm.utilization_pct}%</span>
                            <div className="h-1.5 flex-1 rounded-full bg-slate-200 overflow-hidden">
                              <div
                                className={`h-full ${tier.barClass}`}
                                style={{ width: `${Math.min(100, rm.utilization_pct)}%` }}
                              />
                            </div>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {/* Native <dialog> Inspector for Any Clicked Heatmap Cell */}
      <dialog
        ref={dialogRef}
        {...({ closedby: "any" } as any)}
        aria-labelledby={dialogTitleId}
        onCancel={(e) => {
          e.preventDefault();
          setInspectedSlot(null);
        }}
        className="m-auto w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-0 text-slate-900 shadow-2xl"
      >
        {inspectedSlot && (
          <div className="p-5 space-y-4 text-xs">
            <div className="flex items-start justify-between gap-3 border-b border-slate-100 pb-3">
              <div>
                <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  {inspectedSlot.room.room_type} · {inspectedSlot.cell.day_label}, P{inspectedSlot.cell.period_no} (
                  {inspectedSlot.cell.time_range_label})
                </div>
                <h3 id={dialogTitleId} className="text-base font-bold text-[#1E3A5F]">
                  Room {inspectedSlot.room.room_code} — {inspectedSlot.room.room_name}
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setInspectedSlot(null)}
                aria-label="Close room slot inspector"
                className="rounded-lg border border-slate-200 p-1.5 text-slate-500 hover:bg-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {inspectedSlot.cell.has_conflict && (
              <div className="rounded-lg border border-rose-300 bg-rose-50 p-3 text-rose-900 flex items-start gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0 text-rose-700 mt-0.5" />
                <div>
                  <div className="font-bold">Genuine Room Conflict Detected</div>
                  <p className="text-[11px] mt-0.5">
                    Multiple overlapping sessions are assigned to Room {inspectedSlot.room.room_code} at this interval.
                  </p>
                </div>
              </div>
            )}

            {inspectedSlot.cell.occupied ? (
              <div className="space-y-3">
                {(inspectedSlot.cell.sessions.length > 0
                  ? inspectedSlot.cell.sessions
                  : [
                      {
                        session_id: inspectedSlot.cell.session_ids[0] ?? null,
                        division_id: 0,
                        division_name: inspectedSlot.cell.division_name,
                        subject_id: null,
                        subject_name: inspectedSlot.cell.subject_name,
                        subject_short_name: inspectedSlot.cell.subject_short_name,
                        faculty_id: null,
                        faculty_code: inspectedSlot.cell.faculty_code,
                        faculty_name: inspectedSlot.cell.faculty_name,
                        practical_group_name: inspectedSlot.cell.batch_name,
                        session_type: inspectedSlot.cell.session_type,
                        is_locked: inspectedSlot.cell.is_locked,
                        usage_category: inspectedSlot.cell.usage_category,
                        usage_classification: inspectedSlot.cell.usage_classification,
                      } as RoomCellSessionDetail,
                    ]
                ).map((det, idx) => (
                  <div
                    key={idx}
                    className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold ${
                          det.usage_category === "CLASSROOM_PRACTICAL"
                            ? "border border-amber-300 bg-amber-100 text-amber-950"
                            : "border border-emerald-300 bg-emerald-100 text-emerald-900"
                        }`}
                      >
                        Usage: {det.usage_classification}
                      </span>
                      {det.is_locked && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-900">
                          <Lock className="h-3 w-3" /> LOCKED
                        </span>
                      )}
                    </div>

                    <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-[11px]">
                      <div>
                        <dt className="text-slate-500">Class</dt>
                        <dd className="font-bold text-[#1E3A5F]">{det.division_name}</dd>
                      </div>
                      <div>
                        <dt className="text-slate-500">Session Type</dt>
                        <dd className="font-semibold text-slate-900">
                          {formatSessionTypeLabel(det.session_type)}
                        </dd>
                      </div>
                      <div className="col-span-2">
                        <dt className="text-slate-500">Subject</dt>
                        <dd className="font-bold text-slate-900">
                          {det.subject_name}{" "}
                          <span className="font-mono text-[#1E3A5F]">({det.subject_short_name})</span>
                        </dd>
                      </div>
                      <div>
                        <dt className="text-slate-500">Faculty</dt>
                        <dd className="font-semibold text-slate-900">
                          {det.faculty_name || det.faculty_code || "None / External"}{" "}
                          {det.faculty_code && det.faculty_code !== "NONE" ? (
                            <span className="font-mono text-slate-500">({det.faculty_code})</span>
                          ) : null}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-slate-500">Batch</dt>
                        <dd className="font-semibold text-slate-900">
                          {det.practical_group_name || "Whole Class"}
                        </dd>
                      </div>
                    </dl>

                    {det.session_id !== null && (
                      <div className="flex flex-wrap gap-2 pt-1.5 border-t border-slate-200">
                        {onSelectSession && (
                          <button
                            type="button"
                            onClick={() => {
                              const sid = det.session_id!;
                              const dname = det.division_name;
                              setInspectedSlot(null);
                              onSelectSession(sid, dname);
                            }}
                            className="rounded-lg bg-[#1E3A5F] px-3 py-1.5 font-semibold text-white hover:bg-[#152943]"
                          >
                            Inspect / Edit Session &amp; Change Room
                          </button>
                        )}
                        {onFocusClassPeriod && (
                          <button
                            type="button"
                            onClick={() => {
                              const sid = det.session_id!;
                              const dname = det.division_name;
                              const dow = inspectedSlot.cell.day_of_week;
                              const pno = inspectedSlot.cell.period_no;
                              setInspectedSlot(null);
                              onFocusClassPeriod(dname, dow, pno, [sid]);
                            }}
                            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-[#1E3A5F] hover:bg-slate-100"
                          >
                            Highlight in {det.division_name} Timetable
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                ))}

                {inspectedSlotPeers.totalFree > 0 && (
                  <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-2.5 text-[11px]">
                    <span className="font-bold text-emerald-900">
                      Other Free Rooms at {inspectedSlot.cell.day_name} P{inspectedSlot.cell.period_no}:
                    </span>{" "}
                    <span className="font-mono text-emerald-800">
                      {inspectedSlotPeers.freeRooms.map((r) => r.room_code).join(", ")}
                    </span>
                  </div>
                )}
              </div>
            ) : !inspectedSlot.cell.is_available ? (
              <div className="rounded-xl border border-slate-300 bg-slate-100 p-4 space-y-1.5">
                <div className="font-bold text-slate-900">Room Restricted / Unavailable</div>
                <p className="text-slate-700">
                  Room {inspectedSlot.room.room_code} is explicitly configured as unavailable during{" "}
                  {inspectedSlot.cell.day_label} P{inspectedSlot.cell.period_no} ({inspectedSlot.cell.time_range_label}).
                </p>
              </div>
            ) : (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-4 space-y-2.5">
                <div className="flex items-center gap-2 font-bold text-emerald-900">
                  <CheckCircle2 className="h-4 w-4 text-emerald-700" />
                  Room Available for Scheduling
                </div>
                <p className="text-slate-700">
                  Room <strong>{inspectedSlot.room.room_code}</strong> ({inspectedSlot.room.room_type}) is{" "}
                  <strong>FREE</strong> on{" "}
                  <strong>
                    {inspectedSlot.cell.day_label} P{inspectedSlot.cell.period_no}
                  </strong>{" "}
                  ({inspectedSlot.cell.time_range_label} · {inspectedSlot.cell.duration_minutes} min).
                  {inspectedSlot.room.room_type.toUpperCase() === "CLASSROOM" &&
                    " Available for both whole-class lectures and classroom-based practicals."}
                </p>
                {inspectedSlot.cell.is_p7 && inspectedSlot.cell.p7_activity_title && (
                  <div className="rounded bg-white/80 px-2.5 py-1.5 text-[11px] text-slate-700 border border-emerald-200">
                    Scheduled P7 Institution Activity Label: <strong>{inspectedSlot.cell.p7_activity_title}</strong>
                  </div>
                )}
                {onJumpToTimetable && (
                  <div className="pt-1">
                    <button
                      type="button"
                      onClick={() => {
                        setInspectedSlot(null);
                        onJumpToTimetable();
                      }}
                      className="rounded-lg bg-[#1E3A5F] px-3 py-1.5 font-semibold text-white hover:bg-[#152943]"
                    >
                      Open Class Timetable Grid
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </dialog>
    </div>
  );
}

function FragmentRows({
  ph,
  brk,
  visibleDays,
  activeRoom,
  usageFilter,
  onInspect,
}: {
  ph: { period_no: number; start_time: string; end_time: string; time_range_label: string; duration_minutes: number };
  brk?: { label: string; duration_minutes: number; start_time: string; end_time: string };
  visibleDays: { day_of_week: number; day_name: string; day_label: string }[];
  activeRoom: RoomUtilizationRoom;
  usageFilter: UsageFilter;
  onInspect: (room: RoomUtilizationRoom, cell: RoomSlotHeatCell) => void;
}) {
  return (
    <>
      <tr className="hover:bg-slate-50/40">
        <th
          scope="row"
          className="sticky left-0 z-10 border-b border-r border-slate-200 bg-slate-50 px-3 py-2 align-middle"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-xs font-bold text-[#1E3A5F]">P{ph.period_no}</span>
            <span className="rounded bg-slate-200/80 px-1.5 py-0.5 font-mono text-[9px] font-semibold text-slate-700">
              {ph.duration_minutes}m
            </span>
          </div>
          <div className="mt-0.5 font-mono text-[10px] text-slate-500">{ph.time_range_label}</div>
        </th>
        {visibleDays.map((d) => {
          const cell = activeRoom.heatmap.find(
            (c) => c.day_of_week === d.day_of_week && c.period_no === ph.period_no,
          );
          if (!cell) {
            return (
              <td
                key={d.day_of_week}
                className="border-b border-r border-slate-200 p-1.5 text-center text-slate-400 last:border-r-0"
              >
                —
              </td>
            );
          }
          const dPct = activeRoom.daily_utilization_pct[d.day_name] ?? 0;
          const vis = getRoomSlotVisual(activeRoom, cell, dPct);
          const matched = matchesUsageFilter(cell, usageFilter);
          return (
            <td key={d.day_of_week} className="border-b border-r border-slate-200 p-1.5 align-top last:border-r-0">
              <button
                type="button"
                onClick={() => onInspect(activeRoom, cell)}
                title={
                  cell.occupied
                    ? `Room ${activeRoom.room_code} · ${d.day_label} P${ph.period_no} (${cell.time_range_label}): ${cell.division_name} · ${cell.subject_name} (${cell.subject_short_name}) · Faculty: ${cell.faculty_name || cell.faculty_code}${cell.batch_name ? ` · Batch: ${cell.batch_name}` : ""} · ${cell.usage_classification}`
                    : cell.is_available
                      ? `Room ${activeRoom.room_code} · ${d.day_label} P${ph.period_no} (${cell.time_range_label}): FREE / Available`
                      : `Room ${activeRoom.room_code} · ${d.day_label} P${ph.period_no}: Unavailable (${cell.usage_classification})`
                }
                className={`flex min-h-[76px] w-full flex-col justify-between rounded-md border p-2 text-left transition ${
                  vis.className
                } ${matched ? "" : "opacity-30"}`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="rounded bg-white/80 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-tight">
                    {vis.shortTag}
                  </span>
                  <div className="flex items-center gap-1">
                    {cell.is_locked && <Lock className="h-3 w-3 text-amber-800" aria-label="Locked session" />}
                    {cell.has_conflict && (
                      <AlertTriangle className="h-3 w-3 text-rose-700" aria-label="Room double-booked" />
                    )}
                    <span className="font-mono text-[9px] opacity-75">
                      {cell.occupied ? cell.division_name : cell.is_available ? "Open" : "Off"}
                    </span>
                  </div>
                </div>

                {cell.occupied ? (
                  <div className="mt-1 space-y-0.5">
                    <div className="truncate font-bold text-slate-900">
                      {cell.subject_short_name}
                      {cell.batch_name ? (
                        <span className="ml-1 font-mono text-[10px] font-semibold text-[#1E3A5F]">
                          [{cell.batch_name}]
                        </span>
                      ) : null}
                    </div>
                    <div className="truncate text-[10px] font-medium text-slate-700">
                      {cell.faculty_name || cell.faculty_code || "None"}
                    </div>
                    <div className="truncate text-[9px] font-semibold opacity-80">
                      {cell.usage_classification}
                    </div>
                  </div>
                ) : !cell.is_available ? (
                  <div className="mt-1 text-[10px] font-semibold text-slate-600">Restricted / Unavailable</div>
                ) : (
                  <div className="mt-1 space-y-0.5">
                    <div className="text-[10px] font-semibold text-emerald-800">Available</div>
                    <div className="truncate text-[9px] text-slate-500">
                      {cell.is_p7 && cell.p7_activity_title
                        ? `Activity: ${cell.p7_activity_title}`
                        : `Free (${cell.duration_minutes}m)`}
                    </div>
                  </div>
                )}
              </button>
            </td>
          );
        })}
      </tr>

      {brk && (
        <tr className="bg-amber-50/70">
          <td
            colSpan={visibleDays.length + 1}
            className="border-b border-slate-200 px-3 py-1 text-center text-[10px] font-bold uppercase tracking-wider text-amber-900"
          >
            <span className="inline-flex items-center gap-1.5">
              <Clock className="h-3 w-3" />
              {brk.label} ({brk.start_time}–{brk.end_time}, {brk.duration_minutes}m) — Excluded from Room Available Hours
            </span>
          </td>
        </tr>
      )}
    </>
  );
}
