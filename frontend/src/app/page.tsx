"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  BarChart3,
  Blocks,
  BookOpen,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ClipboardCheck,
  Clock,
  Download,
  FileSpreadsheet,
  FlaskConical,
  GitCompare,
  GitPullRequest,
  History,
  Layers,
  LayoutDashboard,
  Lock,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Redo2,
  Rocket,
  Search,
  Settings,
  ShieldAlert,
  Sparkles,
  Undo2,
  Unlock,
  Upload,
  Users,
  X,
} from "lucide-react";
import {
  ChangeRequestsPanel,
  CommitmentsAndP7Panel,
  CorrectionsPanel,
  ExportsAndAuditPanel,
  GroupsPanel,
  LoadSheetPanel,
  RoomsPanel,
} from "@/components/AdminPanels";
import { AcademicVerificationPanel } from "@/components/AcademicVerificationPanel";
import { AdvancedTestModePanel } from "@/components/AdvancedTestModePanel";
import { CascadePreviewModal } from "@/components/CascadePreviewModal";
import { ExportCentrePanel } from "@/components/ExportCentrePanel";
import { FacultyManagementPanel } from "@/components/FacultyManagementPanel";
import { HandmadeImportPanel } from "@/components/HandmadeImportPanel";
import { LabUtilizationHeatmap } from "@/components/LabUtilizationHeatmap";
import { ManualBuilderPanel } from "@/components/ManualBuilderPanel";
import { P7ManagementModal } from "@/components/P7ManagementModal";
import { RegenerateModal } from "@/components/RegenerateModal";
import { RoomUtilizationHeatmap } from "@/components/RoomUtilizationHeatmap";
import { SessionModal } from "@/components/SessionModal";
import { StatusBadge } from "@/components/StatusBadge";
import { SubjectManagerPanel } from "@/components/SubjectManagerPanel";
import { GridRowSpec, TimetableGrid } from "@/components/TimetableGrid";
import { ValidationSidebar } from "@/components/ValidationSidebar";
import { VersionHistoryPanel } from "@/components/VersionHistoryPanel";
import { apiFetch, downloadBinary, getStoredToken, setStoredToken } from "@/lib/api";
import {
  AuthUser,
  CapacityImpact,
  CascadeAlternative,
  CurriculumVerificationState,
  MoveValidationResult,
  P7Activity,
  ScheduledSessionItem,
  SubjectManagerItem,
  ValidationNotification,
  VersionImpactSummary,
  VersionProjection,
  VersionSummary,
} from "@/types/timetable";

type NavKey =
  | "overview"
  | "master"
  | "classes"
  | "faculty"
  | "labs"
  | "builder"
  | "generator"
  | "importer"
  | "subjects"
  | "load_mgr"
  | "versions"
  | "exports"
  | "testmode"
  | "validation"
  | "settings";

type SettingsTab =
  | "loadsheet"
  | "corrections"
  | "groups"
  | "rooms"
  | "commitments"
  | "changes"
  | "exports";

type ValidationTab = "metrics" | "subjects" | "unscheduled" | "compare";

interface SidebarNavItem {
  id: string;
  nav: NavKey;
  label: string;
  icon: any;
  facultyTab?: "WORKLOAD" | "TIMETABLE";
  labTab?: "TIMETABLE" | "HEATMAP";
}

const SIDEBAR_GROUPS: { group: string; items: SidebarNavItem[] }[] = [
  {
    group: "DASHBOARD",
    items: [{ id: "overview", nav: "overview", label: "Overview", icon: LayoutDashboard }],
  },
  {
    group: "TIMETABLES",
    items: [
      { id: "master", nav: "master", label: "Master Timetable", icon: Calendar },
      { id: "classes", nav: "classes", label: "Class Timetables", icon: Layers },
      { id: "faculty_tt", nav: "faculty", label: "Faculty Timetables", icon: Users, facultyTab: "TIMETABLE" },
      { id: "lab_tt", nav: "labs", label: "Lab Timetables", icon: FlaskConical, labTab: "TIMETABLE" },
    ],
  },
  {
    group: "BUILD",
    items: [
      { id: "builder", nav: "builder", label: "Build From Scratch", icon: Blocks },
      { id: "generator", nav: "generator", label: "Auto Generate", icon: Sparkles },
      { id: "importer", nav: "importer", label: "Import Handmade", icon: Upload },
    ],
  },
  {
    group: "MANAGEMENT",
    items: [
      { id: "subjects", nav: "subjects", label: "Subjects & Curriculum", icon: BookOpen },
      { id: "faculty_mgr", nav: "faculty", label: "Faculty Management", icon: Users, facultyTab: "WORKLOAD" },
      { id: "lab_mgr", nav: "labs", label: "Lab Management", icon: FlaskConical, labTab: "HEATMAP" },
      { id: "load_mgr", nav: "load_mgr", label: "Load & Verification", icon: ClipboardCheck },
      { id: "versions", nav: "versions", label: "Version History", icon: History },
    ],
  },
  {
    group: "TOOLS",
    items: [
      { id: "exports", nav: "exports", label: "Export Centre", icon: Download },
      { id: "validation", nav: "validation", label: "Validation Diagnostics", icon: ShieldAlert },
      { id: "settings", nav: "settings", label: "Settings & Data", icon: Settings },
    ],
  },
];

export default function HomePage() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [loginUser, setLoginUser] = useState("admin");
  const [loginPass, setLoginPass] = useState("");
  const [loginError, setLoginError] = useState("");

  const [activeNav, setActiveNav] = useState<NavKey>("overview");
  const [activeNavId, setActiveNavId] = useState<string>("overview");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>({});
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const mobileDrawerRef = useRef<HTMLDialogElement | null>(null);

  const [classTab, setClassTab] = useState<"TIMETABLE" | "HEATMAP">("TIMETABLE");
  const [facultyTab, setFacultyTab] = useState<"WORKLOAD" | "TIMETABLE">("WORKLOAD");
  const [labTab, setLabTab] = useState<"TIMETABLE" | "HEATMAP">("TIMETABLE");
  const [validationTab, setValidationTab] = useState<ValidationTab>("metrics");
  const [settingsTab, setSettingsTab] = useState<SettingsTab>("loadsheet");
  const [loadTab, setLoadTab] = useState<"verification" | "loadsheet" | "corrections" | "groups">("verification");
  const [p7ModalState, setP7ModalState] = useState<{ open: boolean; targetBlock: P7Activity | null }>({
    open: false,
    targetBlock: null,
  });

  const [toast, setToast] = useState<string>("");
  const [toastPaused, setToastPaused] = useState(false);
  const [saveStatus, setSaveStatus] = useState<"SAVED" | "VALIDATING" | "ERROR">("SAVED");
  const [busyUndoRedo, setBusyUndoRedo] = useState(false);
  const [lifecycleBusy, setLifecycleBusy] = useState(false);
  const [publishConfirmOpen, setPublishConfirmOpen] = useState(false);
  const [discardConfirmOpen, setDiscardConfirmOpen] = useState(false);
  const publishConfirmRef = useRef<HTMLDialogElement | null>(null);
  const discardConfirmRef = useRef<HTMLDialogElement | null>(null);
  const [showSidebar, setShowSidebar] = useState(true);
  const [regenModalOpen, setRegenModalOpen] = useState(false);

  const [versions, setVersions] = useState<VersionSummary[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState<number | null>(null);
  const [projection, setProjection] = useState<VersionProjection | null>(null);

  const [verificationState, setVerificationState] = useState<CurriculumVerificationState | null>(null);
  const [subjectsManagerList, setSubjectsManagerList] = useState<SubjectManagerItem[]>([]);
  const [capacityImpact, setCapacityImpact] = useState<CapacityImpact | null>(null);

  const [rawData, setRawData] = useState<any>(null);
  const [corrections, setCorrections] = useState<any[]>([]);
  const [requirements, setRequirements] = useState<any[]>([]);
  const [groupsData, setGroupsData] = useState<any>(null);
  const [roomsData, setRoomsData] = useState<any>({ rooms: [], preferences: [] });
  const [facultyData, setFacultyData] = useState<any[]>([]);
  const [settingsData, setSettingsData] = useState<any>(null);
  const [changeRequests, setChangeRequests] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);

  // Editor state & Filters
  const [masterDivFilter, setMasterDivFilter] = useState<string>("ALL");
  const [selectedClassDiv, setSelectedClassDiv] = useState<string>("SE-A");
  const [selectedFacultyId, setSelectedFacultyId] = useState<number>(0);
  const [selectedLabId, setSelectedLabId] = useState<number>(0);
  const [editingSession, setEditingSession] = useState<ScheduledSessionItem | null>(null);

  const [coordinatedMode, setCoordinatedMode] = useState(true);
  const [selectionMode, setSelectionMode] = useState(false);
  const [selectedSessionIds, setSelectedSessionIds] = useState<number[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [filterLocked, setFilterLocked] = useState<"ALL" | "LOCKED" | "UNLOCKED">("ALL");
  const [filterIssuesOnly, setFilterIssuesOnly] = useState(false);
  const [highlightedSessionIds, setHighlightedSessionIds] = useState<number[]>([]);
  const [highlightedSlot, setHighlightedSlot] = useState<{
    dayOfWeek: number;
    periodNo: number;
    divisionId?: number;
    tone?: "error" | "focus";
  } | null>(null);

  // Version comparison & impact state
  const [compareFromId, setCompareFromId] = useState<number>(0);
  const [compareToId, setCompareToId] = useState<number>(0);
  const [compareImpact, setCompareImpact] = useState<VersionImpactSummary | null>(null);

  // Cascading drag-and-drop & conflict-resolution preview modal state
  const [cascadeState, setCascadeState] = useState<{
    open: boolean;
    session: ScheduledSessionItem | null;
    targetDay: number;
    targetPeriod: number;
    validation: MoveValidationResult | null;
    busy: boolean;
    resolveSessionIds?: number[];
    resolveTitle?: string;
  }>({ open: false, session: null, targetDay: 0, targetPeriod: 1, validation: null, busy: false });

  const canEdit = user ? user.role === "ADMIN" : false;

  const notify = useCallback((msg: string) => {
    setToast(msg);
  }, []);

  useEffect(() => {
    if (!toast || toastPaused) return;
    const t = setTimeout(() => setToast(""), 5500);
    return () => clearTimeout(t);
  }, [toast, toastPaused]);

  useEffect(() => {
    const dlg = publishConfirmRef.current;
    if (!dlg) return;
    if (publishConfirmOpen && !dlg.open) dlg.showModal();
    if (!publishConfirmOpen && dlg.open) dlg.close();
  }, [publishConfirmOpen]);

  useEffect(() => {
    const dlg = discardConfirmRef.current;
    if (!dlg) return;
    if (discardConfirmOpen && !dlg.open) dlg.showModal();
    if (!discardConfirmOpen && dlg.open) dlg.close();
  }, [discardConfirmOpen]);

  const loadWorkspaceData = useCallback(
    async (preferredVersionId?: number) => {
      const [
        versRes,
        rawRes,
        corrRes,
        reqRes,
        grpRes,
        rmRes,
        facRes,
        setRes,
        crRes,
        audRes,
        verifRes,
        subjRes,
      ] = await Promise.all([
        apiFetch<{ versions: VersionSummary[] }>("/timetable/versions"),
        apiFetch("/loadsheet/raw"),
        apiFetch<{ corrections: any[] }>("/loadsheet/corrections"),
        apiFetch<{ requirements: any[] }>("/loadsheet/requirements"),
        apiFetch("/groups"),
        apiFetch("/rooms"),
        apiFetch<{ faculty: any[] }>("/faculty"),
        apiFetch("/settings"),
        apiFetch<{ change_requests: any[] }>("/timetable/change-requests"),
        apiFetch<{ logs: any[] }>("/audit?limit=50"),
        apiFetch<CurriculumVerificationState>("/curriculum/verification").catch(() => null),
        apiFetch<{ subjects: SubjectManagerItem[]; capacity_impact: CapacityImpact }>(
          "/curriculum/subjects?include_archived=true",
        ).catch(() => null),
      ]);

      setVersions(versRes.versions);
      setRawData(rawRes);
      setCorrections(corrRes.corrections);
      setRequirements(reqRes.requirements);
      setGroupsData(grpRes);
      setRoomsData(rmRes);
      setFacultyData(facRes.faculty);
      setSettingsData(setRes);
      setChangeRequests(crRes.change_requests);
      setAuditLogs(audRes.logs);
      if (verifRes) setVerificationState(verifRes);
      if (subjRes) {
        setSubjectsManagerList(subjRes.subjects);
        setCapacityImpact(subjRes.capacity_impact);
      }

      if (facRes.faculty.length > 0 && selectedFacultyId === 0) {
        setSelectedFacultyId(facRes.faculty[0].id);
      }

      if (versRes.versions.length >= 2 && compareFromId === 0) {
        setCompareFromId(versRes.versions[1].id);
        setCompareToId(versRes.versions[0].id);
      }

      const published = versRes.versions.find((v) => v.status === "PUBLISHED");
      const targetId =
        preferredVersionId || selectedVersionId || published?.id || versRes.versions[0]?.id || null;
      if (targetId) {
        setSelectedVersionId(targetId);
        const proj = await apiFetch<VersionProjection>(`/timetable/versions/${targetId}`);
        setProjection(proj);
        if (proj.labs.length > 0 && selectedLabId === 0) {
          setSelectedLabId(proj.labs[0].id);
        }
      } else {
        setProjection(null);
      }
    },
    [selectedFacultyId, selectedLabId, selectedVersionId, compareFromId],
  );

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setAuthChecking(false);
      return;
    }
    apiFetch<AuthUser>("/auth/me")
      .then(async (u) => {
        setUser(u);
        await loadWorkspaceData();
      })
      .catch(() => {
        setStoredToken(null);
        setUser(null);
      })
      .finally(() => setAuthChecking(false));
  }, [loadWorkspaceData]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginError("");
    try {
      const res = await apiFetch<AuthUser & { access_token: string }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ username: loginUser, password: loginPass }),
      });
      setStoredToken(res.access_token);
      setUser({
        username: res.username,
        full_name: res.full_name,
        role: res.role,
        faculty_id: res.faculty_id,
      });
      await loadWorkspaceData();
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Login failed");
    }
  };

  const handleLogout = async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST" });
    } catch {
      // Clear local session cleanly even if backend token already expired
    }
    setStoredToken(null);
    setUser(null);
    setProjection(null);
  };

  useEffect(() => {
    const dlg = mobileDrawerRef.current;
    if (!dlg) return;
    if (mobileDrawerOpen && !dlg.open) dlg.showModal();
    if (!mobileDrawerOpen && dlg.open) dlg.close();
  }, [mobileDrawerOpen]);

  const navigateTo = (nav: NavKey, navId?: string) => {
    setActiveNav(nav);
    setActiveNavId(navId || nav);
    setMobileDrawerOpen(false);
  };

  const handleSelectSidebarItem = (item: SidebarNavItem) => {
    if (item.facultyTab) setFacultyTab(item.facultyTab);
    if (item.labTab) setLabTab(item.labTab);
    navigateTo(item.nav, item.id);
  };

  const handleVersionSwitch = async (id: number) => {
    setSelectedVersionId(id);
    setHighlightedSessionIds([]);
    setHighlightedSlot(null);
    const proj = await apiFetch<VersionProjection>(`/timetable/versions/${id}`);
    setProjection(proj);
  };

  const handleProjectionUpdated = useCallback((updatedProj: VersionProjection, msg: string) => {
    setProjection(updatedProj);
    setSelectedVersionId(updatedProj.version.id);
    setSaveStatus("SAVED");
    setToast(msg);
  }, []);

  const handleDeleteSession = async (sessionId: number) => {
    setSaveStatus("VALIDATING");
    try {
      const updatedProj = await apiFetch<VersionProjection>(`/timetable/sessions/${sessionId}`, {
        method: "DELETE",
      });
      setProjection(updatedProj);
      setSaveStatus("SAVED");
      notify("Session deleted cleanly from Master Timetable.");
    } catch (err) {
      setSaveStatus("ERROR");
      throw err;
    }
  };

  const handleValidateDragTarget = useCallback(
    async (dragSession: ScheduledSessionItem, targetDay: number, targetPeriod: number) => {
      if (!selectedVersionId) return null;
      try {
        const res = await apiFetch<{ validation: MoveValidationResult }>(
          `/timetable/versions/${selectedVersionId}/move`,
          {
            method: "POST",
            body: JSON.stringify({
              session_id: dragSession.id,
              day_of_week: targetDay,
              start_period: targetPeriod,
              move_coordinated: coordinatedMode,
              dry_run: true,
            }),
          },
        );
        return res.validation;
      } catch {
        return null;
      }
    },
    [selectedVersionId, coordinatedMode],
  );

  const handleDropMove = useCallback(
    async (dragSession: ScheduledSessionItem, targetDay: number, targetPeriod: number) => {
      if (!selectedVersionId) return;
      if (dragSession.day_of_week === targetDay && dragSession.start_period === targetPeriod) return;
      setSaveStatus("VALIDATING");
      try {
        // 1. Check direct or cascading feasibility in dry_run first so user gets Cascade Preview cleanly!
        const probe = await apiFetch<{ validation: MoveValidationResult; coordinated_count: number }>(
          `/timetable/versions/${selectedVersionId}/move`,
          {
            method: "POST",
            body: JSON.stringify({
              session_id: dragSession.id,
              day_of_week: targetDay,
              start_period: targetPeriod,
              move_coordinated: coordinatedMode,
              allow_cascade: true,
              dry_run: true,
            }),
          },
        );
        const val = probe.validation;

        if (val.category === "DIRECT_VALID" && val.allowed) {
          const applied = await apiFetch<{
            validation: MoveValidationResult;
            coordinated_count: number;
            projection: VersionProjection;
          }>(`/timetable/versions/${selectedVersionId}/move`, {
            method: "POST",
            body: JSON.stringify({
              session_id: dragSession.id,
              day_of_week: targetDay,
              start_period: targetPeriod,
              move_coordinated: coordinatedMode,
              allow_cascade: false,
              dry_run: false,
            }),
          });
          setProjection(applied.projection);
          setSaveStatus("SAVED");
          notify(
            `Moved ${applied.coordinated_count} block(s) in Local Edit Mode (${applied.validation.status}). Synced across all views.`,
          );
          return;
        }

        if (val.category === "CASCADE_REQUIRED" || (val.alternatives && val.alternatives.length > 0)) {
          setSaveStatus("SAVED");
          setCascadeState({
            open: true,
            session: dragSession,
            targetDay,
            targetPeriod,
            validation: val,
            busy: false,
          });
          throw new Error("PREVIEW_SHOWN");
        }

        // Completely impossible (e.g. locked block protection)
        setSaveStatus("ERROR");
        notify(`Move blocked & restored: ${val.summary_message}`);
        throw new Error(val.summary_message);
      } catch (err) {
        if (err instanceof Error && err.message === "PREVIEW_SHOWN") {
          throw err;
        }
        setSaveStatus("ERROR");
        notify(
          `Move rejected & rolled back: ${err instanceof Error ? err.message : "Hard constraint violation"}`,
        );
        throw err;
      }
    },
    [selectedVersionId, coordinatedMode, notify],
  );

  const handleResolveConflictIds = async (sessionIds: number[], title: string) => {
    if (!selectedVersionId || sessionIds.length === 0) return;
    setSaveStatus("VALIDATING");
    try {
      const res = await apiFetch<{ validation: MoveValidationResult }>(
        `/timetable/versions/${selectedVersionId}/resolve-conflict`,
        {
          method: "POST",
          body: JSON.stringify({
            session_ids: sessionIds,
            dry_run: true,
          }),
        },
      );
      setSaveStatus("SAVED");
      setCascadeState({
        open: true,
        session: null,
        targetDay: 0,
        targetPeriod: 1,
        validation: res.validation,
        busy: false,
        resolveSessionIds: sessionIds,
        resolveTitle: title,
      });
    } catch (err) {
      setSaveStatus("ERROR");
      notify(err instanceof Error ? err.message : "Unable to analyze conflict resolution");
    }
  };

  const handleApplyCascade = async () => {
    if (!selectedVersionId) return;
    if (cascadeState.resolveSessionIds && cascadeState.resolveSessionIds.length > 0) {
      setCascadeState((p) => ({ ...p, busy: true }));
      setSaveStatus("VALIDATING");
      try {
        const res = await apiFetch<{
          validation: MoveValidationResult;
          moved_session_ids: number[];
          projection: VersionProjection;
        }>(`/timetable/versions/${selectedVersionId}/resolve-conflict`, {
          method: "POST",
          body: JSON.stringify({
            session_ids: cascadeState.resolveSessionIds,
            dry_run: false,
          }),
        });
        setProjection(res.projection);
        setSaveStatus("SAVED");
        setCascadeState({ open: false, session: null, targetDay: 0, targetPeriod: 1, validation: null, busy: false });
        notify(res.validation.summary_message);
      } catch (err) {
        setSaveStatus("ERROR");
        setCascadeState((p) => ({ ...p, busy: false }));
        notify(err instanceof Error ? err.message : "Conflict resolution failed");
      }
      return;
    }

    if (!cascadeState.session) return;
    setCascadeState((p) => ({ ...p, busy: true }));
    setSaveStatus("VALIDATING");
    try {
      const res = await apiFetch<{
        validation: MoveValidationResult;
        moved_session_ids: number[];
        projection: VersionProjection;
      }>(`/timetable/versions/${selectedVersionId}/move`, {
        method: "POST",
        body: JSON.stringify({
          session_id: cascadeState.session.id,
          day_of_week: cascadeState.targetDay,
          start_period: cascadeState.targetPeriod,
          move_coordinated: coordinatedMode,
          allow_cascade: true,
          dry_run: false,
        }),
      });
      setProjection(res.projection);
      setSaveStatus("SAVED");
      setCascadeState({ open: false, session: null, targetDay: 0, targetPeriod: 1, validation: null, busy: false });
      notify(
        `Applied intelligent cascading rearrangement (${res.validation.cascade_moved_count || res.moved_session_ids.length} block(s) synchronized).`,
      );
    } catch (err) {
      setSaveStatus("ERROR");
      setCascadeState((p) => ({ ...p, busy: false }));
      notify(err instanceof Error ? err.message : "Cascade application failed");
    }
  };

  const handleSelectAlternative = async (alt: CascadeAlternative) => {
    if (!selectedVersionId || !cascadeState.session) return;
    setCascadeState((p) => ({ ...p, busy: true }));
    try {
      const probe = await apiFetch<{ validation: MoveValidationResult }>(
        `/timetable/versions/${selectedVersionId}/move`,
        {
          method: "POST",
          body: JSON.stringify({
            session_id: cascadeState.session.id,
            day_of_week: alt.day_of_week,
            start_period: alt.start_period,
            move_coordinated: coordinatedMode,
            allow_cascade: true,
            dry_run: true,
          }),
        },
      );
      if (probe.validation.category === "DIRECT_VALID" && probe.validation.allowed) {
        const applied = await apiFetch<{ projection: VersionProjection }>(
          `/timetable/versions/${selectedVersionId}/move`,
          {
            method: "POST",
            body: JSON.stringify({
              session_id: cascadeState.session.id,
              day_of_week: alt.day_of_week,
              start_period: alt.start_period,
              move_coordinated: coordinatedMode,
              allow_cascade: false,
              dry_run: false,
            }),
          },
        );
        setProjection(applied.projection);
        setCascadeState({ open: false, session: null, targetDay: 0, targetPeriod: 1, validation: null, busy: false });
        notify(`Applied alternate slot ${alt.day_name} P${alt.start_period} directly.`);
      } else {
        setCascadeState((p) => ({
          ...p,
          targetDay: alt.day_of_week,
          targetPeriod: alt.start_period,
          validation: probe.validation,
          busy: false,
        }));
      }
    } catch (err) {
      setCascadeState((p) => ({ ...p, busy: false }));
      notify(err instanceof Error ? err.message : "Alternate check failed");
    }
  };

  const handleQuickToggleLock = useCallback(
    async (sess: ScheduledSessionItem) => {
      if (!selectedVersionId || !canEdit) return;
      setSaveStatus("VALIDATING");
      try {
        const res = await apiFetch<{ updated_ids: number[]; locked: boolean; projection: VersionProjection }>(
          `/timetable/versions/${selectedVersionId}/lock`,
          {
            method: "POST",
            body: JSON.stringify({
              session_ids: [sess.id],
              locked: !sess.is_locked,
              include_coordinated: coordinatedMode,
            }),
          },
        );
        setProjection(res.projection);
        setSaveStatus("SAVED");
        notify(`${res.locked ? "Locked" : "Unlocked"} ${res.updated_ids.length} block(s).`);
      } catch (err) {
        setSaveStatus("ERROR");
        notify(err instanceof Error ? err.message : "Failed to toggle lock");
      }
    },
    [selectedVersionId, canEdit, coordinatedMode, notify],
  );

  const handleBatchLock = async (locked: boolean) => {
    if (!selectedVersionId || selectedSessionIds.length === 0) return;
    setSaveStatus("VALIDATING");
    try {
      const res = await apiFetch<{ updated_ids: number[]; projection: VersionProjection }>(
        `/timetable/versions/${selectedVersionId}/lock`,
        {
          method: "POST",
          body: JSON.stringify({
            session_ids: selectedSessionIds,
            locked,
            include_coordinated: coordinatedMode,
          }),
        },
      );
      setProjection(res.projection);
      setSelectedSessionIds([]);
      setSelectionMode(false);
      setSaveStatus("SAVED");
      notify(`${locked ? "Locked" : "Unlocked"} ${res.updated_ids.length} selected session(s).`);
    } catch (err) {
      setSaveStatus("ERROR");
      notify(err instanceof Error ? err.message : "Batch lock failed");
    }
  };

  const handleUndo = async () => {
    if (!selectedVersionId) return;
    setBusyUndoRedo(true);
    try {
      const res = await apiFetch<{ summary: string; projection: VersionProjection }>(
        `/timetable/versions/${selectedVersionId}/undo`,
        { method: "POST" },
      );
      setProjection(res.projection);
      setSaveStatus("SAVED");
      notify(`Undid: ${res.summary}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Undo failed");
    } finally {
      setBusyUndoRedo(false);
    }
  };

  const handleRedo = async () => {
    if (!selectedVersionId) return;
    setBusyUndoRedo(true);
    try {
      const res = await apiFetch<{ summary: string; projection: VersionProjection }>(
        `/timetable/versions/${selectedVersionId}/redo`,
        { method: "POST" },
      );
      setProjection(res.projection);
      setSaveStatus("SAVED");
      notify(`Redid: ${res.summary}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Redo failed");
    } finally {
      setBusyUndoRedo(false);
    }
  };

  const handleFocusNotification = (n: ValidationNotification) => {
    setHighlightedSessionIds(n.affected_session_ids || []);
    if (n.day_of_week !== null && n.start_period !== null) {
      const divObj = projection?.divisions.find((d) => d.name === n.division_name);
      setHighlightedSlot({
        dayOfWeek: n.day_of_week,
        periodNo: n.start_period,
        divisionId: divObj?.id,
        tone: "error",
      });
    } else {
      setHighlightedSlot(null);
    }
    if (n.division_name) {
      setClassTab("TIMETABLE");
      if (activeNav === "classes") {
        setSelectedClassDiv(n.division_name);
      } else {
        setActiveNav("classes");
        setSelectedClassDiv(n.division_name);
      }
    } else {
      setActiveNav("master");
    }
  };

  const handleFocusSessionId = (sessionId: number, divisionName: string) => {
    setHighlightedSessionIds([sessionId]);
    setHighlightedSlot(null);
    if (divisionName) {
      setClassTab("TIMETABLE");
      setActiveNav("classes");
      setSelectedClassDiv(divisionName);
    } else {
      setActiveNav("master");
    }
  };

  const handleToggleEntireP7Lock = useCallback(async () => {
    if (!projection || !canEdit) return;
    const currentlyLocked = Boolean(projection.p7_config?.entire_p7_locked);
    try {
      await apiFetch("/settings/p7/lock-slot", {
        method: "POST",
        body: JSON.stringify({
          locked: !currentlyLocked,
          version_id: selectedVersionId,
          sync_sessions: true,
        }),
      });
      await loadWorkspaceData();
      notify(currentlyLocked ? "Unlocked Entire P7 Period." : "Locked Entire P7 Period (Option A).");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to toggle Entire P7 lock");
    }
  }, [projection, canEdit, selectedVersionId, loadWorkspaceData, notify]);

  const handleToggleP7BlockLock = useCallback(
    async (act: P7Activity) => {
      if (!selectedVersionId || !canEdit) return;
      try {
        const res = await apiFetch<{ projection: VersionProjection }>(
          `/timetable/versions/${selectedVersionId}/p7/lock-block`,
          {
            method: "POST",
            body: JSON.stringify({
              division_id: act.division_id,
              day_of_week: act.day_of_week,
              locked: !act.individual_locked,
            }),
          },
        );
        if (res.projection) {
          setProjection(res.projection);
        } else {
          await loadWorkspaceData();
        }
        notify(`${act.individual_locked ? "Unlocked" : "Locked"} ${act.division_name} ${act.day_name} P7 block.`);
      } catch (err) {
        notify(err instanceof Error ? err.message : "Failed to toggle P7 block lock");
      }
    },
    [selectedVersionId, canEdit, loadWorkspaceData, notify],
  );

  const handleRunCompare = async () => {
    if (!compareFromId || !compareToId) return;
    try {
      const res = await apiFetch<VersionImpactSummary>(
        `/timetable/versions/${compareFromId}/impact/${compareToId}`,
      );
      setCompareImpact(res);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Comparison failed");
    }
  };

  const invalidOrWarningIds = useMemo(() => {
    if (!filterIssuesOnly || !projection?.cross_check.notifications) return undefined;
    const ids = new Set<number>();
    projection.cross_check.notifications.forEach((n) => {
      n.affected_session_ids.forEach((id) => ids.add(id));
    });
    return Array.from(ids);
  }, [filterIssuesOnly, projection]);

  const marathiMode = useMemo(() => {
    const req = requirements.find(
      (r) => r.division_name === "SE-A" && r.subject_name === "Marathi" && r.session_type === "THEORY",
    );
    return req?.display_faculty_code || "VMJ / PG";
  }, [requirements]);

  // Derived grid rows carrying divisionId & dayOfWeek for precise drag-and-drop
  const masterRows: GridRowSpec[] = useMemo(() => {
    if (!projection) return [];
    const p7Map = new Map(projection.p7_activities.map((a) => [`${a.division_id}-${a.day_of_week}`, a]));
    const divs =
      masterDivFilter === "ALL"
        ? projection.divisions
        : projection.divisions.filter((d) => d.name === masterDivFilter);
    const rows: GridRowSpec[] = [];
    projection.days.forEach((dName, dIdx) => {
      divs.forEach((div) => {
        const p7Act = p7Map.get(`${div.id}-${dIdx}`);
        rows.push({
          key: `m-${dIdx}-${div.id}`,
          title: `${dName.slice(0, 3)} · ${div.name}`,
          subtitle: `Room ${div.home_room_code || "-"}`,
          divisionId: div.id,
          dayOfWeek: dIdx,
          sessions: projection.sessions.filter((s) => s.day_of_week === dIdx && s.division_id === div.id),
          p7Title: p7Act?.title,
          p7Activity: p7Act,
        });
      });
    });
    return rows;
  }, [projection, masterDivFilter]);

  const classRows: GridRowSpec[] = useMemo(() => {
    if (!projection) return [];
    const div = projection.divisions.find((d) => d.name === selectedClassDiv) || projection.divisions[0];
    if (!div) return [];
    const p7Map = new Map(projection.p7_activities.map((a) => [`${a.division_id}-${a.day_of_week}`, a]));
    return projection.days.map((dName, dIdx) => {
      const p7Act = p7Map.get(`${div.id}-${dIdx}`);
      return {
        key: `c-${div.id}-${dIdx}`,
        title: dName,
        subtitle: `${div.name} · Room ${div.home_room_code || "-"}`,
        divisionId: div.id,
        dayOfWeek: dIdx,
        sessions: projection.sessions.filter((s) => s.division_id === div.id && s.day_of_week === dIdx),
        p7Title: p7Act?.title,
        p7Activity: p7Act,
      };
    });
  }, [projection, selectedClassDiv]);

  const facultyRows: GridRowSpec[] = useMemo(() => {
    if (!projection) return [];
    const fid = selectedFacultyId || projection.faculty[0]?.id;
    const facObj = projection.faculty.find((f) => f.id === fid);
    return projection.days.map((dName, dIdx) => ({
      key: `f-${fid}-${dIdx}`,
      title: dName,
      subtitle: facObj?.code || "Faculty",
      dayOfWeek: dIdx,
      sessions: projection.sessions.filter(
        (s) => s.day_of_week === dIdx && (s.faculty_id === fid || s.secondary_faculty_id === fid),
      ),
    }));
  }, [projection, selectedFacultyId]);

  const labRows: GridRowSpec[] = useMemo(() => {
    if (!projection) return [];
    const lid = selectedLabId || projection.labs[0]?.id;
    const labObj = projection.labs.find((l) => l.id === lid);
    return projection.days.map((dName, dIdx) => ({
      key: `l-${lid}-${dIdx}`,
      title: dName,
      subtitle: labObj ? `Lab ${labObj.code}` : "Lab",
      dayOfWeek: dIdx,
      sessions: projection.sessions.filter((s) => s.day_of_week === dIdx && s.room_id === lid),
    }));
  }, [projection, selectedLabId]);

  const liveInstitutionMeta = useMemo(() => {
    const base = projection?.institution_meta;
    if (!base) return undefined;
    const sigRow = (settingsData?.settings || []).find(
      (s: { key: string; value_json?: string }) => s.key === "export_signatories",
    );
    if (!sigRow?.value_json) return base;
    try {
      const parsed = JSON.parse(sigRow.value_json);
      return {
        ...base,
        wef_date: (parsed.wef_date ?? base.wef_date ?? "").trim(),
        tt_incharge: (parsed.tt_incharge ?? base.tt_incharge ?? "").trim(),
        hod: (parsed.hod ?? base.hod ?? "").trim(),
        dean_academics: (parsed.dean_academics ?? base.dean_academics ?? "").trim(),
      };
    } catch {
      return base;
    }
  }, [projection, settingsData]);

  if (authChecking) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm font-medium text-slate-600">
        Loading ENTC Smart Timetable Management System...
      </div>
    );
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-100 p-4">
        <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-lg ui-panel-enter">
          <div className="flex items-start gap-3.5 border-b border-slate-100 pb-4">
            <img
              src="/trinity-logo.png"
              alt="KJEI Trinity Academy of Engineering Logo"
              className="h-14 w-14 shrink-0 rounded-lg object-contain"
            />
            <div>
              <span className="text-[11px] font-bold uppercase tracking-wider text-[#1E3A5F]">
                KJEI&apos;s Trinity Academy of Engineering, Pune
              </span>
              <h1 className="mt-0.5 text-xl font-bold text-slate-900">
                ENTC Smart Timetable Workbench
              </h1>
              <p className="mt-0.5 text-xs text-slate-500">
                A.Y. 2026-27 Term-II · Administrator Sign In
              </p>
            </div>
          </div>

          <form onSubmit={handleLogin} className="mt-5 space-y-4">
            {loginError && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                {loginError}
              </div>
            )}
            <label className="block text-xs">
              <span className="font-semibold text-slate-700">Administrator Username</span>
              <input
                type="text"
                autoComplete="username"
                value={loginUser}
                onChange={(e) => setLoginUser(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                required
              />
            </label>
            <label className="block text-xs">
              <span className="font-semibold text-slate-700">Password</span>
              <input
                type="password"
                autoComplete="current-password"
                value={loginPass}
                onChange={(e) => setLoginPass(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                required
              />
            </label>
            <button
              type="submit"
              className="w-full rounded-lg bg-[#1E3A5F] py-2.5 text-sm font-semibold text-white transition hover:bg-[#152943]"
            >
              Sign In as Administrator
            </button>
          </form>
        </div>
      </div>
    );
  }

  const showSidebarOnView =
    projection && !["settings", "builder", "subjects", "load_mgr", "importer", "versions"].includes(activeNav);

  const activePublishedVersion = versions.find((v) => v.status === "PUBLISHED") || null;

  const handleLifecycleAction = async (action: "SAVE_DRAFT" | "PIPELINE" | "RESUME" | "PUBLISH" | "DISCARD") => {
    if (!projection) return;
    const vid = projection.version.id;
    setLifecycleBusy(true);
    try {
      if (action === "SAVE_DRAFT") {
        const res = await apiFetch<VersionProjection>(`/timetable/versions/${vid}/save-draft`, {
          method: "POST",
          body: JSON.stringify({}),
        });
        handleProjectionUpdated(res, `Saved Draft checkpoint for "${res.version.name}".`);
      } else if (action === "PIPELINE") {
        const res = await apiFetch<VersionProjection>(`/timetable/versions/${vid}/move-to-pipeline`, {
          method: "POST",
        });
        handleProjectionUpdated(res, `Moved "${res.version.name}" to Pipeline for validation & preview.`);
      } else if (action === "RESUME") {
        const res = await apiFetch<VersionProjection>(`/timetable/versions/${vid}/resume-draft`, {
          method: "POST",
        });
        handleProjectionUpdated(res, `Returned "${res.version.name}" to Draft editing mode.`);
      } else if (action === "PUBLISH") {
        await apiFetch(`/timetable/versions/${vid}/publish`, {
          method: "POST",
          body: JSON.stringify({ confirm: true, notes: "Published via workspace confirmation" }),
        });
        setPublishConfirmOpen(false);
        await loadWorkspaceData(vid);
        notify(`Published "${projection.version.name}" (v${projection.version.version_number}) as active timetable.`);
      } else if (action === "DISCARD") {
        await apiFetch(`/timetable/versions/${vid}`, { method: "DELETE" });
        setDiscardConfirmOpen(false);
        const fallbackId = activePublishedVersion && activePublishedVersion.id !== vid ? activePublishedVersion.id : undefined;
        await loadWorkspaceData(fallbackId);
        notify(`Discarded working version "${projection.version.name}".`);
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : "Lifecycle action failed");
    } finally {
      setLifecycleBusy(false);
    }
  };

  const renderSidebarNavContent = (compact: boolean) => (
    <div className="flex h-full flex-col">
      {/* Sidebar Header / Brand */}
      <div className="flex items-center justify-between border-b border-slate-200 px-3 py-3">
        <div className={`flex items-center gap-2.5 min-w-0 ${compact ? "mx-auto" : ""}`}>
          <img
            src="/trinity-logo.png"
            alt="Trinity Emblem"
            className="h-8 w-8 shrink-0 rounded object-contain"
          />
          {!compact && (
            <div className="min-w-0">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                ENTC Dept · Term-II
              </div>
              <div className="truncate text-sm font-bold text-[#1E3A5F]">Smart Timetable</div>
            </div>
          )}
        </div>
        <button
          type="button"
          onClick={() => setSidebarCollapsed((v) => !v)}
          aria-label={compact ? "Expand navigation sidebar" : "Collapse navigation sidebar"}
          className="hidden lg:inline-flex rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
        >
          {compact ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
        </button>
        <button
          type="button"
          onClick={() => setMobileDrawerOpen(false)}
          aria-label="Close navigation menu"
          className="lg:hidden rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Grouped Collapsible Navigation Sections */}
      <nav aria-label="Primary Navigation" className="flex-1 overflow-y-auto px-2.5 py-3 space-y-3">
        {SIDEBAR_GROUPS.map((grp) => {
          const isGroupCollapsed = Boolean(collapsedGroups[grp.group]);
          return (
            <div key={grp.group}>
              {!compact && (
                <button
                  type="button"
                  aria-expanded={!isGroupCollapsed}
                  onClick={() =>
                    setCollapsedGroups((prev) => ({ ...prev, [grp.group]: !prev[grp.group] }))
                  }
                  className="mb-1 flex w-full items-center justify-between px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-slate-400 hover:text-slate-600"
                >
                  <span>{grp.group}</span>
                  {isGroupCollapsed ? (
                    <ChevronRight className="h-3 w-3" />
                  ) : (
                    <ChevronDown className="h-3 w-3" />
                  )}
                </button>
              )}
              {(!isGroupCollapsed || compact) && (
                <div className="space-y-0.5">
                  {grp.items.map((item) => {
                    const Icon = item.icon;
                    const isActive =
                      activeNavId === item.id ||
                      (activeNav === item.nav && !item.facultyTab && !item.labTab && activeNavId === item.nav);
                    const pendingVerif =
                      item.id === "load_mgr" && verificationState?.verification.status !== "APPROVED";
                    const conflictCount =
                      item.id === "validation" && projection ? projection.version.hard_conflicts_count : 0;

                    return (
                      <button
                        key={item.id}
                        type="button"
                        aria-current={isActive ? "page" : undefined}
                        title={compact ? item.label : undefined}
                        onClick={() => handleSelectSidebarItem(item)}
                        className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-semibold transition-colors ${
                          compact ? "justify-center" : ""
                        } ${
                          isActive
                            ? "bg-[#1E3A5F] text-white shadow-2xs"
                            : "text-slate-700 hover:bg-slate-100 hover:text-[#1E3A5F]"
                        }`}
                      >
                        <Icon className="h-4 w-4 shrink-0" />
                        {!compact && <span className="flex-1 truncate text-left">{item.label}</span>}
                        {!compact && conflictCount > 0 && (
                          <span className="rounded-full bg-rose-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                            {conflictCount}
                          </span>
                        )}
                        {!compact && pendingVerif && (
                          <span className="rounded-full bg-amber-500 px-1.5 py-0.5 text-[9px] font-bold text-white">
                            Review
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </nav>

      {/* Persistent Bottom User Account Panel */}
      <div className="mt-auto border-t border-slate-200 bg-slate-50/80 p-3">
        {compact ? (
          <div className="flex flex-col items-center gap-2">
            <div
              title={`${user.full_name} (${user.username} · ${user.role})`}
              className="flex h-8 w-8 items-center justify-center rounded-full bg-[#1E3A5F] text-xs font-bold text-white"
            >
              {(user.full_name || user.username).slice(0, 2).toUpperCase()}
            </div>
            <button
              type="button"
              onClick={handleLogout}
              title="Sign Out"
              aria-label="Sign Out"
              className="rounded-lg p-1.5 text-slate-600 hover:bg-rose-100 hover:text-rose-700"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        ) : (
          <div className="space-y-2.5">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#1E3A5F] text-xs font-bold text-white">
                {(user.full_name || user.username).slice(0, 2).toUpperCase()}
              </div>
              <div className="min-w-0 flex-1">
                <div className="truncate text-xs font-bold text-slate-900">{user.full_name}</div>
                <div className="truncate text-[10px] font-mono text-slate-500">
                  @{user.username} · {user.role}
                </div>
              </div>
            </div>
            <div className="flex gap-1.5">
              <button
                type="button"
                onClick={() => navigateTo("settings", "settings")}
                className="flex-1 inline-flex items-center justify-center gap-1 rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
              >
                <Settings className="h-3 w-3" /> Account &amp; Data
              </button>
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
              >
                <LogOut className="h-3 w-3" /> Sign Out
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-50">
      {/* Desktop Persistent Collapsible Sidebar */}
      <aside
        className={`hidden lg:flex lg:flex-col lg:sticky lg:top-0 lg:h-screen lg:shrink-0 border-r border-slate-200 bg-white transition-[width] duration-200 ${
          sidebarCollapsed ? "lg:w-16" : "lg:w-64"
        }`}
      >
        {renderSidebarNavContent(sidebarCollapsed)}
      </aside>

      {/* Mobile Drawer Dialog */}
      <dialog
        ref={mobileDrawerRef}
        onClose={() => setMobileDrawerOpen(false)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setMobileDrawerOpen(false);
        }}
        className="drawer-dialog w-72 bg-white shadow-2xl lg:hidden"
      >
        {renderSidebarNavContent(false)}
      </dialog>

      {/* Right Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Streamlined Top Toolbar Header */}
        <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur shadow-2xs">
          <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-2.5">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setMobileDrawerOpen(true)}
                aria-label="Open navigation menu"
                className="lg:hidden rounded-lg border border-slate-200 p-1.5 text-slate-700 hover:bg-slate-100"
              >
                <Menu className="h-4 w-4" />
              </button>

              <div className="flex flex-col">
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  ENTC Smart Timetable System
                </span>
                <h1 className="text-sm font-bold text-[#1E3A5F]">
                  {SIDEBAR_GROUPS.flatMap((g) => g.items).find((i) => i.id === activeNavId)?.label ||
                    "Smart Timetable Dashboard"}
                </h1>
              </div>

              {projection && (
                <div className="hidden items-center gap-1.5 sm:flex">
                  <StatusBadge status={projection.version.status} />
                  <StatusBadge status={projection.cross_check.health || "VALID"} />
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      saveStatus === "SAVED"
                        ? "bg-emerald-50 text-emerald-700"
                        : saveStatus === "VALIDATING"
                          ? "bg-sky-50 text-sky-700"
                          : "bg-rose-50 text-rose-700"
                    }`}
                  >
                    {saveStatus === "SAVED"
                      ? "Synced"
                      : saveStatus === "VALIDATING"
                        ? "Validating..."
                        : "Constraint Rejected"}
                  </span>
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              {canEdit && projection && (
                <>
                  <button
                    type="button"
                    disabled={busyUndoRedo || !projection.history?.can_undo}
                    onClick={handleUndo}
                    title="Undo last timetable edit"
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                  >
                    <Undo2 className="h-3.5 w-3.5" /> Undo
                  </button>
                  <button
                    type="button"
                    disabled={busyUndoRedo || !projection.history?.can_redo}
                    onClick={handleRedo}
                    title="Redo undone timetable edit"
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                  >
                    <Redo2 className="h-3.5 w-3.5" /> Redo
                  </button>
                </>
              )}

              {versions.length > 0 && (
                <select
                  aria-label="Schedule Version"
                  value={selectedVersionId || ""}
                  onChange={(e) => handleVersionSwitch(Number(e.target.value))}
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 font-medium"
                >
                  {versions.map((v) => (
                    <option key={v.id} value={v.id}>
                      v{v.version_number} — {v.name} ({v.status})
                    </option>
                  ))}
                </select>
              )}

              {canEdit && (
                <button
                  type="button"
                  onClick={() => setRegenModalOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E3A5F] px-3.5 py-1.5 font-semibold text-white hover:bg-[#152943]"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  Regenerate / Optimize...
                </button>
              )}

              {showSidebarOnView && (
                <button
                  type="button"
                  onClick={() => setShowSidebar((v) => !v)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-50"
                  title={showSidebar ? "Hide Validation Panel" : "Show Validation Panel"}
                >
                  {showSidebar ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />}
                </button>
              )}
            </div>
          </div>
        </header>

      {toast && (
        <div
          role="region"
          aria-label="Notifications"
          onMouseEnter={() => setToastPaused(true)}
          onMouseLeave={() => setToastPaused(false)}
          onFocus={() => setToastPaused(true)}
          onBlur={() => setToastPaused(false)}
          className="mx-5 mt-3 flex items-center justify-between rounded-lg border border-sky-200 bg-sky-50 px-4 py-2 text-xs text-sky-900 shadow-2xs ui-panel-enter"
        >
          <span aria-live="polite">{toast}</span>
          <button
            type="button"
            onClick={() => setToast("")}
            className="ml-3 rounded px-2 py-0.5 font-semibold hover:bg-sky-100"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Lifecycle Workflow Status & Transition Strip */}
      {projection && (
        <div className="mx-5 mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs shadow-2xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-bold text-[#1E3A5F]">Lifecycle Stage:</span>
            <div className="flex items-center gap-1 text-[11px] font-semibold">
              <span
                className={`rounded-full px-2.5 py-0.5 ${
                  projection.version.status === "DRAFT" || projection.version.status === "EXPERIMENTAL"
                    ? "bg-[#1E3A5F] text-white"
                    : "bg-slate-100 text-slate-600"
                }`}
              >
                1. Draft
              </span>
              <span className="text-slate-400">→</span>
              <span
                className={`rounded-full px-2.5 py-0.5 ${
                  projection.version.status === "PIPELINE" || projection.version.status === "APPROVED"
                    ? "bg-indigo-700 text-white"
                    : "bg-slate-100 text-slate-600"
                }`}
              >
                2. In Pipeline
              </span>
              <span className="text-slate-400">→</span>
              <span
                className={`rounded-full px-2.5 py-0.5 ${
                  projection.version.status === "PUBLISHED"
                    ? "bg-emerald-700 text-white"
                    : "bg-slate-100 text-slate-600"
                }`}
              >
                3. Published
              </span>
              {projection.version.status === "ARCHIVED" && (
                <span className="ml-1 rounded-full bg-slate-200 px-2 py-0.5 text-[10px] font-bold text-slate-700">
                  ARCHIVED
                </span>
              )}
            </div>
          </div>

          {canEdit && (
            <div className="flex flex-wrap items-center gap-1.5">
              {projection.version.status === "DRAFT" && (
                <>
                  <button
                    type="button"
                    disabled={lifecycleBusy}
                    onClick={() => void handleLifecycleAction("SAVE_DRAFT")}
                    className="rounded-md border border-sky-300 bg-sky-50 px-2.5 py-1 font-semibold text-sky-900 hover:bg-sky-100"
                  >
                    Save Draft
                  </button>
                  <button
                    type="button"
                    disabled={lifecycleBusy}
                    onClick={() => void handleLifecycleAction("PIPELINE")}
                    className="rounded-md border border-indigo-300 bg-indigo-50 px-2.5 py-1 font-semibold text-indigo-900 hover:bg-indigo-100"
                  >
                    Move to Pipeline
                  </button>
                </>
              )}
              {(projection.version.status === "PIPELINE" || projection.version.status === "APPROVED") && (
                <button
                  type="button"
                  disabled={lifecycleBusy}
                  onClick={() => void handleLifecycleAction("RESUME")}
                  className="rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1 font-semibold text-amber-900 hover:bg-amber-100"
                >
                  Resume Editing
                </button>
              )}
              {projection.version.status !== "PUBLISHED" && (
                <>
                  <button
                    type="button"
                    disabled={lifecycleBusy || projection.version.hard_conflicts_count > 0}
                    onClick={() => setPublishConfirmOpen(true)}
                    className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-3 py-1 font-semibold text-white hover:bg-emerald-700 disabled:opacity-45"
                  >
                    <Rocket className="h-3 w-3" /> Publish Timetable
                  </button>
                  <button
                    type="button"
                    disabled={lifecycleBusy}
                    onClick={() => setDiscardConfirmOpen(true)}
                    className="rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1 font-semibold text-rose-700 hover:bg-rose-100"
                  >
                    Discard Draft
                  </button>
                </>
              )}
            </div>
          )}
        </div>
      )}

      {projection && (projection.version.version_type === "EXPERIMENTAL" || projection.version.status === "EXPERIMENTAL") && (
        <div className="mx-5 mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-purple-300 bg-purple-50 px-4 py-2.5 text-xs text-purple-950">
          <span>
            <strong>EXPERIMENTAL TEST SANDBOX ACTIVE (v{projection.version.version_number}):</strong>{" "}
            Your approved production timetable remains safely untouched.
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setActiveNav("testmode")}
              className="rounded-md bg-purple-800 px-3 py-1 font-semibold text-white hover:bg-purple-900"
            >
              Review &amp; Approve in Test Mode
            </button>
            {versions.find((v) => v.status === "PUBLISHED") && (
              <button
                type="button"
                onClick={() => {
                  const pub = versions.find((v) => v.status === "PUBLISHED");
                  if (pub) handleVersionSwitch(pub.id);
                }}
                className="rounded-md border border-purple-300 bg-white px-3 py-1 font-semibold text-purple-900 hover:bg-purple-100"
              >
                Switch to Approved Timetable
              </button>
            )}
          </div>
        </div>
      )}

      {/* Workspace Container: Main Left + Persistent Validation Sidebar Right */}
      <div className="flex flex-1 flex-col gap-5 p-5 xl:flex-row xl:items-start">
        <main className="min-w-0 flex-1 space-y-5">
          {!projection && activeNav !== "settings" && (
            <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center">
              <h2 className="text-base font-bold text-[#1E3A5F]">No Master Timetable Version Selected</h2>
              <p className="mt-1 text-xs text-slate-500">
                Click &quot;Regenerate / Optimize...&quot; above to run a Global or Scoped optimization candidate.
              </p>
            </div>
          )}

          {/* 1. OVERVIEW DASHBOARD */}
          {activeNav === "overview" && projection && (
            <div className="space-y-6">
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                  <div className="text-xs font-medium text-slate-500">Hard Scheduling Conflicts</div>
                  <div
                    className={`mt-1 flex items-center gap-2 text-2xl font-bold ${
                      projection.version.hard_conflicts_count === 0 ? "text-emerald-700" : "text-rose-700"
                    }`}
                  >
                    {projection.version.hard_conflicts_count}
                    <CheckCircle2 className="h-5 w-5" />
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    Live Engine: {projection.cross_check.passed ? "Zero Hard Clashes" : "Action Needed"}
                  </div>
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                  <div className="text-xs font-medium text-slate-500">Division Hours Scheduled (P1–P6)</div>
                  <div className="mt-1 text-2xl font-bold text-[#1E3A5F]">
                    {projection.version.total_scheduled_hours} / {projection.version.total_required_hours}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500">P7 (45m) fixed outside solver scope</div>
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                  <div className="text-xs font-medium text-slate-500">Locked / Pinned Sessions</div>
                  <div className="mt-1 flex items-center gap-2 text-2xl font-bold text-amber-700">
                    {projection.sessions.filter((s) => s.is_locked).length}
                    <Lock className="h-5 w-5" />
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    Protected across drag, edit &amp; regeneration
                  </div>
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                  <div className="text-xs font-medium text-slate-500">Explicit Unscheduled Overflow</div>
                  <div className="mt-1 text-2xl font-bold text-purple-700">
                    {projection.version.total_unscheduled_hours}h
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    Marathi: {marathiMode} · SE-A/B structural cap
                  </div>
                </div>
              </div>

              {/* Quick Actions Banner */}
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-indigo-200 bg-indigo-50/60 px-5 py-3.5 text-xs">
                <div>
                  <div className="font-bold text-[#1E3A5F]">
                    Manual Timetable Builder &amp; Interactive Scheduling Ready
                  </div>
                  <p className="text-slate-600">
                    Curriculum Verification:{" "}
                    <strong className={verificationState?.verification.status === "APPROVED" ? "text-emerald-700" : "text-amber-700"}>
                      {verificationState?.verification.status || "PENDING_REVIEW"}
                    </strong>{" "}
                    · Drag blocks from scratch, import handmade workbooks, or optimize existing drafts.
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => navigateTo("load_mgr", "load_mgr")}
                    className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 font-semibold text-amber-900 hover:bg-amber-100"
                  >
                    Academic Verification
                  </button>
                  <button
                    type="button"
                    onClick={() => navigateTo("builder", "builder")}
                    className="rounded-lg bg-[#1E3A5F] px-3.5 py-2 font-semibold text-white hover:bg-[#152943]"
                  >
                    Build From Scratch
                  </button>
                  <button
                    type="button"
                    onClick={() => navigateTo("importer", "importer")}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-semibold text-slate-800 hover:bg-slate-50"
                  >
                    Import Handmade
                  </button>
                  <button
                    type="button"
                    onClick={() => navigateTo("master", "master")}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-semibold text-slate-800 hover:bg-slate-50"
                  >
                    Master View
                  </button>
                </div>
              </div>

              {projection.weekly_summary && projection.weekly_summary.length > 0 && (
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                  <h2 className="mb-1 text-sm font-bold text-[#1E3A5F]">
                    Weekly Rules 1–3 &amp; Practical/Theory Balance Summary
                  </h2>
                  <p className="mb-3 text-xs text-slate-500">
                    Enforces max 2 practical slots/day, minimum 3 lecture-only mornings (P1 &amp; P2 lectures), and morning practicals only on the remaining 2 days.
                  </p>
                  <div
                    className="table-wrapper rounded-lg border border-slate-200"
                    tabIndex={0}
                    role="region"
                    aria-label="Weekly practical and theory summary"
                  >
                    <table className="w-full border-separate border-spacing-0 text-left text-xs">
                      <thead className="sticky top-0 bg-slate-100">
                        <tr>
                          {[
                            "Division",
                            "Max PR/Day (<=2)",
                            "Daily PR Slots (M-F)",
                            "Lecture Mornings (>=3)",
                            "Morning PR Days (<=2)",
                            "Theory / PR Hrs",
                            "Gaps",
                            "Status",
                            "Notes",
                          ].map((h) => (
                            <th key={h} className="border-b border-slate-200 px-3 py-2 font-semibold">
                              {h}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {projection.weekly_summary.map((w) => (
                          <tr key={w.division_id} className="hover:bg-slate-50">
                            <td className="border-b border-slate-100 px-3 py-2 font-bold text-[#1E3A5F]">
                              {w.division_name}
                            </td>
                            <td className="border-b border-slate-100 px-3 py-2 font-mono font-semibold">
                              {w.max_daily_practical_slots ?? 0}
                            </td>
                            <td className="border-b border-slate-100 px-3 py-2 font-mono">
                              {w.daily_practical_slots ? Object.values(w.daily_practical_slots).join("-") : "-"}
                            </td>
                            <td className="border-b border-slate-100 px-3 py-2">
                              {w.lecture_only_mornings ?? 0} ({(w.lecture_morning_day_names || []).join(", ") || "-"})
                            </td>
                            <td className="border-b border-slate-100 px-3 py-2">
                              {w.morning_p1_p2_practical_days} ({(w.morning_practical_day_names || []).join(", ") || "None"})
                            </td>
                            <td className="border-b border-slate-100 px-3 py-2 font-mono">
                              {w.theory_hours_scheduled}h / {w.practical_hours_scheduled}h
                            </td>
                            <td className="border-b border-slate-100 px-3 py-2 font-mono">
                              {Object.values(w.daily_gap_periods).reduce((a, b) => a + b, 0)}
                            </td>
                            <td className="border-b border-slate-100 px-3 py-2">
                              <StatusBadge status={w.preferred_two_day_achieved ? "COMPLETE" : "PARTIALLY SCHEDULED"} />
                            </td>
                            <td className="border-b border-slate-100 px-3 py-2 text-[11px] text-slate-600">
                              {w.practical_distribution_note}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              <div className="grid gap-6 lg:grid-cols-2">
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                  <h2 className="mb-3 text-sm font-bold text-[#1E3A5F]">
                    5-Division Occupancy vs P1–P6 Capacity (30 Slots)
                  </h2>
                  <div className="space-y-3">
                    {projection.occupancy.division_metrics.map((d) => (
                      <div key={d.division_id} className="rounded-lg border border-slate-100 bg-slate-50/70 p-3 text-xs">
                        <div className="flex items-center justify-between font-semibold">
                          <span>{d.division_name}</span>
                          <div className="flex items-center gap-2">
                            <span>
                              {d.scheduled_hours} / {d.required_hours} hrs
                            </span>
                            <StatusBadge status={d.status} />
                          </div>
                        </div>
                        <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-slate-200">
                          <div
                            className={`h-full ${d.unscheduled_hours === 0 ? "bg-emerald-600" : "bg-amber-500"}`}
                            style={{ width: `${Math.min(100, (d.scheduled_hours / 30) * 100)}%` }}
                          />
                        </div>
                        <div className="mt-1 text-[11px] text-slate-500">
                          Theory: {d.theory_hours}h · Parallel Practical Windows: {d.practical_occupancy_hours}h
                          {d.unscheduled_hours > 0 ? ` · Unscheduled Overflow: ${d.unscheduled_hours}h` : ""}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                  <div className="mb-3 flex items-center justify-between">
                    <h2 className="text-sm font-bold text-[#1E3A5F]">Official Workbooks &amp; Validation</h2>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => setActiveNav("exports")}
                        className="rounded bg-[#1E3A5F] px-2.5 py-1 text-xs font-semibold text-white hover:bg-[#152943]"
                      >
                        Open Export Centre
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          downloadBinary(
                            `/timetable/versions/${projection.version.id}/export/master`,
                            "ENTC_Master_Timetable.xlsx",
                          )
                        }
                        className="rounded border border-slate-300 px-2.5 py-1 text-xs font-semibold hover:bg-slate-50"
                      >
                        Master (.xlsx)
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          downloadBinary(
                            `/timetable/versions/${projection.version.id}/export/pdf`,
                            `ENTC_Term2_Master_v${projection.version.version_number}.pdf`,
                          )
                        }
                        className="rounded border border-slate-300 px-2.5 py-1 text-xs font-semibold hover:bg-slate-50"
                      >
                        PDF (.pdf)
                      </button>
                    </div>
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2 text-xs">
                    {Object.entries(projection.cross_check.checks).map(([k, ok]) => (
                      <div key={k} className="flex items-center justify-between rounded border border-slate-100 px-3 py-2">
                        <span className="font-mono text-[11px] text-slate-700">{k}</span>
                        <span className={`font-bold ${ok ? "text-emerald-700" : "text-rose-700"}`}>
                          {ok ? "PASS" : "FAIL"}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* CLASS TIMETABLES SUB-NAVIGATION (Timetable Grid vs Class Utilization Heatmap) */}
          {activeNav === "classes" && projection && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-3 shadow-xs text-xs">
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setClassTab("TIMETABLE")}
                  className={`rounded-lg px-4 py-2 font-semibold ${
                    classTab === "TIMETABLE"
                      ? "bg-[#1E3A5F] text-white"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  Class Timetable Grid
                </button>
                <button
                  type="button"
                  onClick={() => setClassTab("HEATMAP")}
                  className={`rounded-lg px-4 py-2 font-semibold ${
                    classTab === "HEATMAP"
                      ? "bg-[#1E3A5F] text-white"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  Classroom Utilization Heatmap ({projection.occupancy.room_utilization?.classroom_utilization_pct ?? projection.occupancy.room_utilization?.overall_utilization_pct ?? 0}%)
                </button>
              </div>
              {projection.occupancy.room_utilization && (
                <div className="text-[11px] font-mono text-slate-600">
                  Classrooms Only: {projection.occupancy.room_utilization.classroom_count} · Schedule: P1–P6 (60m) + P7 ({projection.occupancy.room_utilization.p7_duration_minutes}m) ={" "}
                  <strong className="text-[#1E3A5F]">
                    {projection.occupancy.room_utilization.hours_per_room_week}h/classroom
                  </strong>
                </div>
              )}
            </div>
          )}

          {/* INTERACTIVE TOOLBAR FOR MASTER & CLASS TIMETABLE GRID VIEWS */}
          {(activeNav === "master" || (activeNav === "classes" && classTab === "TIMETABLE")) && projection && (
            <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
              <div className="flex flex-wrap items-center justify-between gap-3">
                {activeNav === "master" ? (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-semibold text-slate-700">Class Filter:</span>
                    {["ALL", ...projection.divisions.map((d) => d.name)].map((divName) => (
                      <button
                        key={divName}
                        type="button"
                        onClick={() => setMasterDivFilter(divName)}
                        className={`rounded-md px-2.5 py-1 font-semibold ${
                          masterDivFilter === divName
                            ? "bg-[#1E3A5F] text-white"
                            : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                        }`}
                      >
                        {divName}
                      </button>
                    ))}
                  </div>
                ) : (
                  <div className="flex flex-wrap items-center gap-1.5">
                    {projection.divisions.map((div) => (
                      <button
                        key={div.id}
                        type="button"
                        onClick={() => setSelectedClassDiv(div.name)}
                        className={`rounded-lg px-3.5 py-1.5 font-semibold ${
                          selectedClassDiv === div.name
                            ? "bg-[#1E3A5F] text-white"
                            : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                        }`}
                      >
                        {div.name} (Room {div.home_room_code || "-"})
                      </button>
                    ))}
                  </div>
                )}

                {canEdit && (
                  <div className="flex flex-wrap items-center gap-2">
                    <label className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 font-semibold text-indigo-900">
                      <input
                        type="checkbox"
                        checked={coordinatedMode}
                        onChange={(e) => setCoordinatedMode(e.target.checked)}
                        className="h-3.5 w-3.5 rounded text-indigo-700"
                      />
                      Coordinated Lab Moves
                    </label>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectionMode((v) => !v);
                        setSelectedSessionIds([]);
                      }}
                      className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 font-semibold ${
                        selectionMode
                          ? "border-[#1E3A5F] bg-[#1E3A5F] text-white"
                          : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      <Lock className="h-3 w-3" /> {selectionMode ? "Exit Batch Lock" : "Multi-Select Locks"}
                    </button>
                    {selectionMode && selectedSessionIds.length > 0 && (
                      <>
                        <button
                          type="button"
                          onClick={() => handleBatchLock(true)}
                          className="inline-flex items-center gap-1 rounded-lg bg-amber-600 px-2.5 py-1 font-semibold text-white hover:bg-amber-700"
                        >
                          <Lock className="h-3 w-3" /> Lock ({selectedSessionIds.length})
                        </button>
                        <button
                          type="button"
                          onClick={() => handleBatchLock(false)}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 font-semibold text-slate-700 hover:bg-slate-50"
                        >
                          <Unlock className="h-3 w-3" /> Unlock
                        </button>
                      </>
                    )}
                  </div>
                )}
              </div>

              {/* Search & Filter Bar */}
              <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 pt-2.5">
                <div className="relative flex-1 min-w-52">
                  <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
                  <input
                    type="search"
                    placeholder="Filter by subject, faculty code (e.g. VMJ), lab (e.g. 202), or batch..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 pl-8 pr-3 py-1.5 text-xs"
                  />
                </div>
                <select
                  aria-label="Lock filter"
                  value={filterLocked}
                  onChange={(e) => setFilterLocked(e.target.value as any)}
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium"
                >
                  <option value="ALL">All Locks</option>
                  <option value="LOCKED">Locked Blocks Only</option>
                  <option value="UNLOCKED">Unlocked Blocks Only</option>
                </select>
                <label className="inline-flex items-center gap-1.5 font-medium text-slate-700">
                  <input
                    type="checkbox"
                    checked={filterIssuesOnly}
                    onChange={(e) => setFilterIssuesOnly(e.target.checked)}
                    className="h-3.5 w-3.5 rounded border-slate-300 text-rose-600"
                  />
                  Alerts / Warnings Only
                </label>
                {(highlightedSessionIds.length > 0 || highlightedSlot) && (
                  <button
                    type="button"
                    onClick={() => {
                      setHighlightedSessionIds([]);
                      setHighlightedSlot(null);
                    }}
                    className="rounded border border-rose-200 bg-rose-50 px-2 py-1 font-semibold text-rose-700"
                  >
                    Clear Highlight
                  </button>
                )}
              </div>
            </div>
          )}

          {/* 2. MASTER TIMETABLE */}
          {activeNav === "master" && projection && (
            <TimetableGrid
              caption="Master Timetable (Single Source of Truth)"
              sheetHeading={masterDivFilter === "ALL" ? "MASTER TIME TABLE" : `${masterDivFilter.replace("-", " ")} TIME TABLE`}
              institutionMeta={liveInstitutionMeta}
              subjectsCatalog={projection.subjects}
              facultyCatalog={projection.faculty}
              periods={projection.periods}
              breaks={projection.breaks}
              p7Config={projection.p7_config}
              rows={masterRows}
              editable={canEdit}
              coordinatedMode={coordinatedMode}
              selectionMode={selectionMode}
              selectedSessionIds={selectedSessionIds}
              highlightedSessionIds={highlightedSessionIds}
              highlightedSlot={highlightedSlot}
              searchQuery={searchQuery}
              filterLocked={filterLocked}
              filterInvalidSessionIds={invalidOrWarningIds}
              onToggleSelectSession={(id) =>
                setSelectedSessionIds((prev) =>
                  prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
                )
              }
              onQuickToggleLock={handleQuickToggleLock}
              onValidateDragTarget={handleValidateDragTarget}
              onDropMove={handleDropMove}
              onSelectSession={(s) => setEditingSession(s)}
              onToggleEntireP7Lock={handleToggleEntireP7Lock}
              onToggleP7BlockLock={handleToggleP7BlockLock}
              onOpenP7Manager={(act) => setP7ModalState({ open: true, targetBlock: act || null })}
            />
          )}

          {/* 3. CLASS TIMETABLES & ROOM-WISE UTILIZATION HEATMAP */}
          {activeNav === "classes" && projection && (
            classTab === "HEATMAP" ? (
              <RoomUtilizationHeatmap
                roomUtilization={projection.occupancy.room_utilization}
                breaks={projection.breaks}
                roomsCatalog={projection.rooms}
                onSelectSession={(sessionId, divName) => {
                  const found = projection.sessions.find((s) => s.id === sessionId);
                  if (divName) setSelectedClassDiv(divName);
                  if (found) setEditingSession(found);
                }}
                onFocusClassPeriod={(divName, dayOfWeek, periodNo, sessionIds) => {
                  const matchedDiv = projection.divisions.find((d) => d.name === divName);
                  setSelectedClassDiv(divName);
                  if (matchedDiv) {
                    setHighlightedSlot({ dayOfWeek, periodNo, divisionId: matchedDiv.id, tone: "focus" });
                  }
                  setHighlightedSessionIds(sessionIds);
                  setClassTab("TIMETABLE");
                }}
                onJumpToTimetable={() => setClassTab("TIMETABLE")}
              />
            ) : (
              <div className="space-y-3">
                {/* Live Room Utilization Strip & Heatmap Jump */}
                {(() => {
                  const ru = projection.occupancy.room_utilization;
                  if (!ru && !highlightedSlot) return null;
                  return (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs shadow-2xs">
                      {ru ? (
                        <div className="flex flex-wrap items-center gap-3">
                          <span className="font-bold text-[#1E3A5F]">
                            Classroom Occupancy:
                          </span>
                          <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono font-bold text-[#1E3A5F]">
                            {ru.classroom_utilization_pct}% ({ru.occupied_hours}h / {ru.total_available_hours}h across {ru.classroom_count} classrooms)
                          </span>
                          <span className="text-slate-600">
                            Free: <strong className="font-mono text-emerald-700">{ru.free_hours}h</strong> ({ru.total_free_periods} slots)
                            {ru.classroom_practical_hours > 0 && (
                              <>
                                {" · "}Classroom Practicals: <strong className="font-mono text-amber-800">{ru.classroom_practical_hours}h (Valid)</strong>
                              </>
                            )}
                          </span>
                        </div>
                      ) : <span />}

                      <div className="flex flex-wrap items-center gap-2">
                        {highlightedSlot && highlightedSlot.tone === "focus" && (
                          <span className="rounded-md border border-sky-300 bg-sky-50 px-2.5 py-1 font-semibold text-[#1E3A5F]">
                            Highlighted: {selectedClassDiv} {["MON", "TUE", "WED", "THU", "FRI"][highlightedSlot.dayOfWeek]} P{highlightedSlot.periodNo}
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() => setClassTab("HEATMAP")}
                          className="rounded-lg border border-[#1E3A5F] bg-[#1E3A5F]/5 px-3 py-1 font-semibold text-[#1E3A5F] hover:bg-[#1E3A5F] hover:text-white transition"
                        >
                          Open Classroom Utilization Heatmap
                        </button>
                      </div>
                    </div>
                  );
                })()}

                <TimetableGrid
                  caption={`Class Timetable — ${selectedClassDiv}`}
                  sheetHeading={`${selectedClassDiv.replace("-", " ")} TIME TABLE`}
                  institutionMeta={liveInstitutionMeta}
                  subjectsCatalog={projection.subjects}
                  facultyCatalog={projection.faculty}
                  periods={projection.periods}
                  breaks={projection.breaks}
                  p7Config={projection.p7_config}
                  rows={classRows}
                  editable={canEdit}
                  coordinatedMode={coordinatedMode}
                  selectionMode={selectionMode}
                  selectedSessionIds={selectedSessionIds}
                  highlightedSessionIds={highlightedSessionIds}
                  highlightedSlot={highlightedSlot}
                  searchQuery={searchQuery}
                  filterLocked={filterLocked}
                  filterInvalidSessionIds={invalidOrWarningIds}
                  onToggleSelectSession={(id) =>
                    setSelectedSessionIds((prev) =>
                      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
                    )
                  }
                  onQuickToggleLock={handleQuickToggleLock}
                  onValidateDragTarget={handleValidateDragTarget}
                  onDropMove={handleDropMove}
                  onSelectSession={(s) => setEditingSession(s)}
                  onToggleEntireP7Lock={handleToggleEntireP7Lock}
                  onToggleP7BlockLock={handleToggleP7BlockLock}
                  onOpenP7Manager={(act) => setP7ModalState({ open: true, targetBlock: act || null })}
                />
              </div>
            )
          )}

          {/* 4. FACULTY MANAGEMENT (Workload Dashboard, Absences & Replacements + Faculty Timetable Grid) */}
          {activeNav === "faculty" && projection && (
            <div className="space-y-4">
              <div className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-white p-3 shadow-xs text-xs">
                <button
                  type="button"
                  onClick={() => setFacultyTab("WORKLOAD")}
                  className={`rounded-lg px-4 py-2 font-semibold ${
                    facultyTab === "WORKLOAD"
                      ? "bg-[#1E3A5F] text-white"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  Workload, Colours, Absences &amp; Substitutions
                </button>
                <button
                  type="button"
                  onClick={() => setFacultyTab("TIMETABLE")}
                  className={`rounded-lg px-4 py-2 font-semibold ${
                    facultyTab === "TIMETABLE"
                      ? "bg-[#1E3A5F] text-white"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  Individual Faculty Timetable Grid
                </button>
              </div>

              {facultyTab === "WORKLOAD" ? (
                <FacultyManagementPanel
                  versionId={selectedVersionId}
                  days={projection.days}
                  canEdit={canEdit}
                  onNotify={notify}
                  onProjectionUpdated={handleProjectionUpdated}
                />
              ) : (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
                    <div className="flex items-center gap-3">
                      <span className="font-semibold text-slate-700">Select Faculty:</span>
                      <select
                        value={selectedFacultyId}
                        onChange={(e) => setSelectedFacultyId(Number(e.target.value))}
                        className="rounded-md border border-slate-300 px-3 py-1.5 font-medium"
                      >
                        {projection.faculty.map((f) => (
                          <option key={f.id} value={f.id}>
                            {f.code} — {f.full_name}
                          </option>
                        ))}
                      </select>
                    </div>
                    {(() => {
                      const fm = projection.occupancy.faculty_metrics.find(
                        (m) => m.faculty_id === selectedFacultyId,
                      );
                      if (!fm) return null;
                      return (
                        <div className="flex flex-wrap gap-4 font-medium text-slate-700">
                          <span>
                            Scheduled Teach: <strong>{fm.scheduled_teaching_hours}h</strong>
                          </span>
                          <span>
                            Distinct Slots: <strong>{fm.slot_occupancy_hours}h</strong>
                          </span>
                          <span>
                            Proj/Sem (Non-TT): <strong>{fm.project_seminar_hours}h</strong>
                          </span>
                          <span>
                            Load Sheet Teach: <strong>{fm.reported_teaching_hours}h</strong>
                          </span>
                        </div>
                      );
                    })()}
                  </div>
                  <TimetableGrid
                    caption="Faculty Timetable"
                    sheetHeading={(() => {
                      const f = projection.faculty.find((x) => x.id === selectedFacultyId) || projection.faculty[0];
                      return f ? `FACULTY: ${f.full_name} (${f.code})` : "FACULTY TIME TABLE";
                    })()}
                    institutionMeta={liveInstitutionMeta}
                    subjectsCatalog={projection.subjects}
                    facultyCatalog={projection.faculty}
                    periods={projection.periods}
                    breaks={projection.breaks}
                    p7Config={projection.p7_config}
                    rows={facultyRows}
                    editable={canEdit}
                    viewMode="FACULTY"
                    coordinatedMode={coordinatedMode}
                    onSelectSession={(s) => setEditingSession(s)}
                  />
                </div>
              )}
            </div>
          )}

          {/* 5. LABORATORY MANAGEMENT */}
          {activeNav === "labs" && projection && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-3 shadow-xs text-xs">
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => setLabTab("TIMETABLE")}
                    className={`rounded-lg px-4 py-2 font-semibold ${
                      labTab === "TIMETABLE"
                        ? "bg-[#1E3A5F] text-white"
                        : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                    }`}
                  >
                    Lab Schedules Grid
                  </button>
                  <button
                    type="button"
                    onClick={() => setLabTab("HEATMAP")}
                    className={`rounded-lg px-4 py-2 font-semibold ${
                      labTab === "HEATMAP"
                        ? "bg-[#1E3A5F] text-white"
                        : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                    }`}
                  >
                    Utilization &amp; Heatmap ({projection.occupancy.lab_utilization?.overall_utilization_pct ?? 0}%)
                  </button>
                </div>
              </div>

              {labTab === "TIMETABLE" ? (
                <div className="space-y-4">
                  <div className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
                    {projection.labs.map((lab) => (
                      <button
                        key={lab.id}
                        type="button"
                        onClick={() => setSelectedLabId(lab.id)}
                        className={`rounded-lg px-3.5 py-2 font-semibold ${
                          selectedLabId === lab.id
                            ? "bg-[#1E3A5F] text-white"
                            : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                        }`}
                      >
                        Lab {lab.code}
                      </button>
                    ))}
                  </div>
                  <TimetableGrid
                    caption="Laboratory Timetable"
                    sheetHeading={(() => {
                      const lb = projection.labs.find((x) => x.id === selectedLabId) || projection.labs[0];
                      return lb ? `LAB ${lb.code} TIME TABLE` : "LABORATORY TIME TABLE";
                    })()}
                    institutionMeta={liveInstitutionMeta}
                    subjectsCatalog={projection.subjects}
                    facultyCatalog={projection.faculty}
                    periods={projection.periods}
                    breaks={projection.breaks}
                    p7Config={projection.p7_config}
                    rows={labRows}
                    editable={canEdit}
                    viewMode="LAB"
                    coordinatedMode={coordinatedMode}
                    onSelectSession={(s) => setEditingSession(s)}
                  />
                </div>
              ) : (
                <LabUtilizationHeatmap
                  labUtilization={projection.occupancy.lab_utilization}
                  canEdit={canEdit}
                  onNotify={notify}
                  onRefresh={() => loadWorkspaceData()}
                />
              )}
            </div>
          )}

          {/* 5B. DEDICATED EXPORT CENTRE */}
          {activeNav === "exports" && (
            <ExportCentrePanel
              projection={projection}
              versions={versions}
              settingsData={settingsData}
              canEdit={canEdit}
              onNotify={notify}
              onRefresh={() => loadWorkspaceData()}
            />
          )}

          {/* 5C. ADVANCED TEST MODE / AUTO GENERATOR */}
          {(activeNav === "testmode" || activeNav === "generator") && (
            <div className="space-y-4">
              {canEdit && activeNav === "generator" && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-indigo-200 bg-indigo-50/60 p-4 text-xs">
                  <div>
                    <div className="font-bold text-[#1E3A5F]">Scoped &amp; Full Timetable Solver Optimization</div>
                    <p className="text-slate-600">
                      Run a global or scoped solver preserving pinned locks, or test experimental conflict resolution safely without mutating the live timetable.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setRegenModalOpen(true)}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E3A5F] px-4 py-2 font-semibold text-white hover:bg-[#152943]"
                  >
                    <Sparkles className="h-3.5 w-3.5" /> Launch Scoped Generator
                  </button>
                </div>
              )}
              <AdvancedTestModePanel
                projection={projection}
                versions={versions}
                canEdit={canEdit}
                onNotify={notify}
                onVersionSelected={handleVersionSwitch}
                onRefresh={() => loadWorkspaceData()}
              />
            </div>
          )}

          {/* 5D. MANUAL TIMETABLE BUILDER (FROM SCRATCH / ASSISTED PLACEMENT) */}
          {activeNav === "builder" && (
            <ManualBuilderPanel
              projection={projection}
              versions={versions}
              verificationState={verificationState}
              canEdit={canEdit}
              onNotify={notify}
              onVersionSelected={handleVersionSwitch}
              onProjectionUpdated={(p) => handleProjectionUpdated(p, "Builder synchronized.")}
              onRefresh={() => loadWorkspaceData()}
              onSelectSession={(s) => setEditingSession(s)}
              onValidateDragTarget={handleValidateDragTarget}
              onDropMove={handleDropMove}
              onQuickToggleLock={handleQuickToggleLock}
              onUndo={handleUndo}
              onRedo={handleRedo}
              onOpenVerification={() => navigateTo("load_mgr", "load_mgr")}
              onOpenSubjects={() => navigateTo("subjects", "subjects")}
            />
          )}

          {/* 5E. IMPORT & REPLICATE HANDMADE TIMETABLE */}
          {activeNav === "importer" && (
            <HandmadeImportPanel
              subjects={subjectsManagerList}
              canEdit={canEdit}
              onNotify={notify}
              onImportedVersion={handleVersionSwitch}
              onRefresh={() => loadWorkspaceData()}
            />
          )}

          {/* 5F. SUBJECT & CURRICULUM MANAGER */}
          {activeNav === "subjects" && (
            <SubjectManagerPanel
              subjects={subjectsManagerList}
              capacityImpact={capacityImpact}
              divisions={projection?.divisions || []}
              faculty={facultyData}
              rooms={roomsData.rooms || []}
              canEdit={canEdit}
              onNotify={notify}
              onRefresh={() => loadWorkspaceData()}
            />
          )}

          {/* 5G. ACADEMIC LOAD VERIFICATION & DATA INTAKE */}
          {activeNav === "load_mgr" && (
            <div className="space-y-4">
              <div className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-white p-3 shadow-xs text-xs">
                {[
                  { key: "verification" as const, label: "Academic Load & Curriculum Verification" },
                  { key: "loadsheet" as const, label: "Raw Load Sheet Upload" },
                  { key: "corrections" as const, label: "Faculty Corrections (VMJ / PG)" },
                  { key: "groups" as const, label: "Practical Batches & BE Groups" },
                ].map((t) => (
                  <button
                    key={t.key}
                    type="button"
                    onClick={() => setLoadTab(t.key)}
                    className={`rounded-lg px-3.5 py-2 font-semibold ${
                      loadTab === t.key
                        ? "bg-[#1E3A5F] text-white"
                        : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
              {loadTab === "verification" && (
                <AcademicVerificationPanel
                  verificationState={verificationState}
                  canEdit={canEdit}
                  onNotify={notify}
                  onRefresh={() => loadWorkspaceData()}
                  onOpenBuilder={() => navigateTo("builder", "builder")}
                />
              )}
              {loadTab === "loadsheet" && (
                <LoadSheetPanel
                  rawData={rawData}
                  canEdit={canEdit}
                  onNotify={notify}
                  onRefresh={() => loadWorkspaceData()}
                />
              )}
              {loadTab === "corrections" && (
                <CorrectionsPanel
                  corrections={corrections}
                  marathiMode={marathiMode}
                  canEdit={canEdit}
                  onNotify={notify}
                  onRefresh={() => loadWorkspaceData()}
                />
              )}
              {loadTab === "groups" && (
                <GroupsPanel
                  groupsData={groupsData}
                  canEdit={canEdit}
                  onNotify={notify}
                  onRefresh={() => loadWorkspaceData()}
                />
              )}
            </div>
          )}

          {/* 5H. VERSION HISTORY & PUBLISHING PROTECTION */}
          {activeNav === "versions" && (
            <VersionHistoryPanel
              versions={versions}
              activeVersionId={selectedVersionId || 0}
              verificationApproved={verificationState?.verification.status === "APPROVED"}
              canEdit={canEdit}
              onNotify={notify}
              onSelectVersion={handleVersionSwitch}
              onCompareVersions={(fromId, toId) => {
                setCompareFromId(fromId);
                setCompareToId(toId);
                setValidationTab("compare");
                navigateTo("validation", "validation");
              }}
              onRefresh={() => loadWorkspaceData()}
            />
          )}

          {/* 6. VALIDATION CENTRE */}
          {activeNav === "validation" && projection && (
            <div className="space-y-5">
              <div className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-white p-3 shadow-xs text-xs">
                {[
                  { key: "metrics" as const, label: "4-Metric Occupancy & Rules 1–3", icon: BarChart3 },
                  { key: "subjects" as const, label: "Subject Hours Report", icon: BookOpen },
                  { key: "unscheduled" as const, label: "Unscheduled Overflow Report", icon: AlertTriangle },
                  { key: "compare" as const, label: "Version Diff Comparison", icon: GitCompare },
                ].map((t) => {
                  const Icon = t.icon;
                  return (
                    <button
                      key={t.key}
                      type="button"
                      onClick={() => setValidationTab(t.key)}
                      className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 font-semibold ${
                        validationTab === t.key
                          ? "bg-[#1E3A5F] text-white"
                          : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                      }`}
                    >
                      <Icon className="h-3.5 w-3.5" /> {t.label}
                    </button>
                  );
                })}
              </div>

              {validationTab === "metrics" && (
                <div className="space-y-6">
                  <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                    <h2 className="mb-3 text-sm font-bold text-[#1E3A5F]">
                      Metric 1 &amp; 2: Faculty Workload vs Distinct Slot Occupancy
                    </h2>
                    <div
                      className="table-wrapper rounded-lg border border-slate-200"
                      tabIndex={0}
                      role="region"
                      aria-label="Faculty occupancy table"
                    >
                      <table className="w-full border-separate border-spacing-0 text-left text-xs">
                        <thead className="sticky top-0 bg-slate-100">
                          <tr>
                            {[
                              "Code",
                              "Faculty Name",
                              "Req Teach",
                              "Sched Teach",
                              "Distinct Slots",
                              "Proj/Sem",
                              "Ext Reserved",
                              "Total Workload",
                              "Load Sheet Teach",
                            ].map((h) => (
                              <th key={h} className="border-b border-slate-200 px-3 py-2 font-semibold">
                                {h}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {projection.occupancy.faculty_metrics.map((m) => (
                            <tr key={m.faculty_id} className="hover:bg-slate-50">
                              <td className="border-b border-slate-100 px-3 py-1.5 font-mono font-bold text-[#1E3A5F]">
                                {m.code}
                              </td>
                              <td className="border-b border-slate-100 px-3 py-1.5">{m.full_name}</td>
                              <td className="border-b border-slate-100 px-3 py-1.5">{m.required_teaching_hours}</td>
                              <td className="border-b border-slate-100 px-3 py-1.5 font-semibold">
                                {m.scheduled_teaching_hours}
                              </td>
                              <td className="border-b border-slate-100 px-3 py-1.5">{m.slot_occupancy_hours}</td>
                              <td className="border-b border-slate-100 px-3 py-1.5">{m.project_seminar_hours}</td>
                              <td className="border-b border-slate-100 px-3 py-1.5">{m.external_reserved_hours}</td>
                              <td className="border-b border-slate-100 px-3 py-1.5 font-bold">
                                {m.total_workload_hours}
                              </td>
                              <td className="border-b border-slate-100 px-3 py-1.5 text-slate-500">
                                {m.reported_teaching_hours}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  <div className="grid gap-6 lg:grid-cols-2">
                    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                      <h3 className="mb-3 text-sm font-bold text-[#1E3A5F]">
                        Metric 3: Practical Batch / BE Group Occupancy
                      </h3>
                      <div
                        className="table-wrapper rounded-lg border border-slate-200"
                        tabIndex={0}
                        role="region"
                        aria-label="Group occupancy"
                      >
                        <table className="w-full border-separate border-spacing-0 text-left text-xs">
                          <thead className="sticky top-0 bg-slate-100">
                            <tr>
                              <th className="border-b border-slate-200 px-3 py-2">Division</th>
                              <th className="border-b border-slate-200 px-3 py-2">Group</th>
                              <th className="border-b border-slate-200 px-3 py-2">Type</th>
                              <th className="border-b border-slate-200 px-3 py-2">Sched / Req</th>
                            </tr>
                          </thead>
                          <tbody>
                            {projection.occupancy.group_metrics.map((g) => (
                              <tr key={g.group_id} className="hover:bg-slate-50">
                                <td className="border-b border-slate-100 px-3 py-1.5">{g.division_name}</td>
                                <td className="border-b border-slate-100 px-3 py-1.5 font-semibold">{g.group_name}</td>
                                <td className="border-b border-slate-100 px-3 py-1.5 text-[11px]">{g.group_type}</td>
                                <td className="border-b border-slate-100 px-3 py-1.5 font-mono">
                                  {g.scheduled_hours} / {g.required_hours}h
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>

                    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                      <h3 className="mb-3 text-sm font-bold text-[#1E3A5F]">
                        Metric 4: Room &amp; Lab Occupancy (30 P1–P6 Slots)
                      </h3>
                      <div
                        className="table-wrapper rounded-lg border border-slate-200"
                        tabIndex={0}
                        role="region"
                        aria-label="Room occupancy"
                      >
                        <table className="w-full border-separate border-spacing-0 text-left text-xs">
                          <thead className="sticky top-0 bg-slate-100">
                            <tr>
                              <th className="border-b border-slate-200 px-3 py-2">Room</th>
                              <th className="border-b border-slate-200 px-3 py-2">Type</th>
                              <th className="border-b border-slate-200 px-3 py-2">Scheduled</th>
                              <th className="border-b border-slate-200 px-3 py-2">Utilization</th>
                            </tr>
                          </thead>
                          <tbody>
                            {projection.occupancy.room_metrics.map((r) => (
                              <tr key={r.room_id} className="hover:bg-slate-50">
                                <td className="border-b border-slate-100 px-3 py-1.5 font-mono font-bold text-[#1E3A5F]">
                                  {r.room_code}
                                </td>
                                <td className="border-b border-slate-100 px-3 py-1.5">
                                  <StatusBadge status={r.room_type} />
                                </td>
                                <td className="border-b border-slate-100 px-3 py-1.5">
                                  {r.scheduled_hours} / {r.available_hours}h
                                </td>
                                <td className="border-b border-slate-100 px-3 py-1.5 font-semibold">
                                  {r.utilization_pct}%
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {validationTab === "subjects" && (
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                  <h2 className="mb-3 text-sm font-bold text-[#1E3A5F]">
                    Subject-Wise Scheduled Hours vs Load Sheet &amp; SPPU Syllabus
                  </h2>
                  <div
                    className="table-wrapper rounded-lg border border-slate-200"
                    tabIndex={0}
                    role="region"
                    aria-label="Subject hours report"
                  >
                    <table className="w-full border-separate border-spacing-0 text-left text-xs">
                      <thead className="sticky top-0 bg-slate-100">
                        <tr>
                          {[
                            "Div",
                            "Subject",
                            "Faculty",
                            "Type",
                            "Groups",
                            "Load",
                            "Sched",
                            "Rem",
                            "Syllabus",
                            "Status",
                            "Discrepancy / Notes",
                          ].map((h) => (
                            <th key={h} className="border-b border-slate-200 px-3 py-2 font-semibold">
                              {h}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {projection.subject_hours_report.map((r) => (
                          <tr key={r.requirement_id} className="hover:bg-slate-50">
                            <td className="border-b border-slate-100 px-3 py-1.5 font-semibold">{r.division_name}</td>
                            <td className="border-b border-slate-100 px-3 py-1.5 font-medium">{r.subject_name}</td>
                            <td className="border-b border-slate-100 px-3 py-1.5 font-mono">{r.faculty_display}</td>
                            <td className="border-b border-slate-100 px-3 py-1.5">{r.session_type}</td>
                            <td className="border-b border-slate-100 px-3 py-1.5">{r.target_groups}</td>
                            <td className="border-b border-slate-100 px-3 py-1.5 font-semibold">{r.approved_load_hours}</td>
                            <td className="border-b border-slate-100 px-3 py-1.5 font-semibold text-[#1E3A5F]">
                              {r.scheduled_hours}
                            </td>
                            <td className="border-b border-slate-100 px-3 py-1.5">{r.remaining_hours}</td>
                            <td className="border-b border-slate-100 px-3 py-1.5">{r.syllabus_hours ?? "-"}</td>
                            <td className="border-b border-slate-100 px-3 py-1.5">
                              <StatusBadge status={r.status} />
                            </td>
                            <td className="border-b border-slate-100 px-3 py-1.5 text-slate-500">
                              {r.syllabus_diff_note}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {validationTab === "unscheduled" && (
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                  <h2 className="mb-1 text-sm font-bold text-[#1E3A5F]">
                    Unscheduled Requirements Report (Zero Silent Reductions)
                  </h2>
                  <p className="mb-4 text-xs text-slate-500">
                    Every hour exceeding P1–P6 capacity (e.g. SE-A 33h vs 30, SE-B 34h vs 30) is explicitly tracked without altering approved load-sheet hours.
                  </p>
                  <div
                    className="table-wrapper rounded-lg border border-slate-200"
                    tabIndex={0}
                    role="region"
                    aria-label="Unscheduled requirements"
                  >
                    <table className="w-full border-separate border-spacing-0 text-left text-xs">
                      <thead className="sticky top-0 bg-slate-100">
                        <tr>
                          {[
                            "Division",
                            "Subject",
                            "Faculty",
                            "Type",
                            "Groups",
                            "Required",
                            "Scheduled",
                            "Remaining",
                            "Status",
                            "Reason",
                          ].map((h) => (
                            <th key={h} className="border-b border-slate-200 px-3 py-2 font-semibold">
                              {h}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {projection.unscheduled_report.map((u) => (
                          <tr key={u.requirement_id} className="hover:bg-slate-50">
                            <td className="border-b border-slate-100 px-3 py-2 font-semibold">{u.division_name}</td>
                            <td className="border-b border-slate-100 px-3 py-2 font-medium">{u.subject_name}</td>
                            <td className="border-b border-slate-100 px-3 py-2 font-mono">{u.faculty_display}</td>
                            <td className="border-b border-slate-100 px-3 py-2">{u.session_type}</td>
                            <td className="border-b border-slate-100 px-3 py-2">{u.target_group_labels}</td>
                            <td className="border-b border-slate-100 px-3 py-2">{u.required_hours}h</td>
                            <td className="border-b border-slate-100 px-3 py-2">{u.scheduled_hours}h</td>
                            <td className="border-b border-slate-100 px-3 py-2 font-bold text-amber-700">
                              {u.remaining_hours}h
                            </td>
                            <td className="border-b border-slate-100 px-3 py-2">
                              <StatusBadge status={u.status} />
                            </td>
                            <td className="border-b border-slate-100 px-3 py-2 text-slate-600">{u.reason}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {validationTab === "compare" && (
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h2 className="text-sm font-bold text-[#1E3A5F]">Version Diff &amp; Audit Comparison</h2>
                      <p className="text-xs text-slate-500">
                        Compare slot-by-slot differences between any two saved timetable versions.
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <select
                        aria-label="Baseline version"
                        value={compareFromId}
                        onChange={(e) => setCompareFromId(Number(e.target.value))}
                        className="rounded-md border border-slate-300 px-2.5 py-1.5"
                      >
                        {versions.map((v) => (
                          <option key={v.id} value={v.id}>
                            From v{v.version_number} ({v.status})
                          </option>
                        ))}
                      </select>
                      <span>→</span>
                      <select
                        aria-label="Target version"
                        value={compareToId}
                        onChange={(e) => setCompareToId(Number(e.target.value))}
                        className="rounded-md border border-slate-300 px-2.5 py-1.5"
                      >
                        {versions.map((v) => (
                          <option key={v.id} value={v.id}>
                            To v{v.version_number} ({v.status})
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={handleRunCompare}
                        className="rounded-lg bg-[#1E3A5F] px-3.5 py-1.5 font-semibold text-white hover:bg-[#152943]"
                      >
                        Compare Versions
                      </button>
                    </div>
                  </div>

                  {compareImpact && (
                    <div className="space-y-3">
                      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
                        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                          <div className="text-slate-500">Changed Blocks</div>
                          <div className="text-lg font-bold font-mono text-[#1E3A5F]">{compareImpact.changed_count}</div>
                          <div className="text-[11px] text-slate-500">Unchanged: {compareImpact.unchanged_count} · Locked: {compareImpact.locked_count}</div>
                        </div>
                        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                          <div className="text-slate-500">Affected Classes</div>
                          <div className="text-sm font-bold text-slate-900">{compareImpact.affected_classes.join(", ") || "None"}</div>
                        </div>
                        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                          <div className="text-slate-500">Resource Reassignments</div>
                          <div className="text-sm font-bold text-slate-900 font-mono">
                            Labs: {compareImpact.lab_changes_count} · Faculty: {compareImpact.faculty_changes_count}
                          </div>
                        </div>
                        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                          <div className="text-slate-500">Lab Utilization Delta</div>
                          <div className="text-lg font-bold font-mono text-indigo-700">
                            {compareImpact.utilization_diff.from_overall_pct}% → {compareImpact.utilization_diff.to_overall_pct}%
                          </div>
                          <div className="text-[11px] text-slate-500">
                            ({compareImpact.utilization_diff.delta_pct >= 0 ? "+" : ""}{compareImpact.utilization_diff.delta_pct}%)
                          </div>
                        </div>
                      </div>
                      <div className="table-wrapper rounded-lg border border-slate-200" tabIndex={0} role="region" aria-label="Version comparison table">
                        <table className="w-full border-separate border-spacing-0 text-left text-xs">
                          <thead className="sticky top-0 bg-slate-100">
                            <tr>
                              <th className="border-b border-slate-200 px-3 py-2">Change</th>
                              <th className="border-b border-slate-200 px-3 py-2">Class</th>
                              <th className="border-b border-slate-200 px-3 py-2">Subject</th>
                              <th className="border-b border-slate-200 px-3 py-2">Faculty</th>
                              <th className="border-b border-slate-200 px-3 py-2">From v{compareImpact.from_version.version_number}</th>
                              <th className="border-b border-slate-200 px-3 py-2">To v{compareImpact.to_version.version_number}</th>
                            </tr>
                          </thead>
                          <tbody>
                            {compareImpact.diff
                              .filter((d) => d.change_type !== "UNCHANGED")
                              .map((d, idx) => (
                                <tr key={idx} className="hover:bg-slate-50">
                                  <td className="border-b border-slate-100 px-3 py-1.5"><StatusBadge status={d.change_type} /></td>
                                  <td className="border-b border-slate-100 px-3 py-1.5 font-semibold">
                                    {d.division_name} {d.practical_group_name ? `(${d.practical_group_name})` : ""}
                                  </td>
                                  <td className="border-b border-slate-100 px-3 py-1.5">{d.subject_name}</td>
                                  <td className="border-b border-slate-100 px-3 py-1.5 font-mono">{d.faculty_display}</td>
                                  <td className="border-b border-slate-100 px-3 py-1.5 font-mono text-slate-500">{d.from_slot || "—"}</td>
                                  <td className="border-b border-slate-100 px-3 py-1.5 font-mono font-semibold">{d.to_slot || "—"}</td>
                                </tr>
                              ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* 7. SETTINGS, DATA RULES, EXPORTS & BACKUPS */}
          {activeNav === "settings" && (
            <div className="space-y-5">
              <div className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-white p-3 shadow-xs text-xs">
                {[
                  { key: "loadsheet" as const, label: "Load Sheet & Upload", icon: Upload },
                  { key: "corrections" as const, label: "Corrections & VMJ / PG", icon: ClipboardCheck },
                  { key: "groups" as const, label: "Batches & BE Groups", icon: Users },
                  { key: "rooms" as const, label: "Rooms & Availability", icon: Settings },
                  { key: "commitments" as const, label: "Commitments & P7", icon: Clock },
                  { key: "changes" as const, label: "Hours Change Requests", icon: GitPullRequest },
                  { key: "exports" as const, label: "Exports, Audit & Backups", icon: FileSpreadsheet },
                ].map((t) => {
                  const Icon = t.icon;
                  return (
                    <button
                      key={t.key}
                      type="button"
                      onClick={() => setSettingsTab(t.key)}
                      className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-2 font-semibold ${
                        settingsTab === t.key
                          ? "bg-[#1E3A5F] text-white"
                          : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                      }`}
                    >
                      <Icon className="h-3.5 w-3.5" /> {t.label}
                    </button>
                  );
                })}
              </div>

              {settingsTab === "loadsheet" && (
                <LoadSheetPanel
                  rawData={rawData}
                  canEdit={canEdit}
                  onNotify={notify}
                  onRefresh={() => loadWorkspaceData()}
                />
              )}
              {settingsTab === "corrections" && (
                <CorrectionsPanel
                  corrections={corrections}
                  marathiMode={marathiMode}
                  canEdit={canEdit}
                  onNotify={notify}
                  onRefresh={() => loadWorkspaceData()}
                />
              )}
              {settingsTab === "groups" && (
                <GroupsPanel
                  groupsData={groupsData}
                  canEdit={canEdit}
                  onNotify={notify}
                  onRefresh={() => loadWorkspaceData()}
                />
              )}
              {settingsTab === "rooms" && (
                <RoomsPanel
                  roomsData={roomsData}
                  canEdit={canEdit}
                  onNotify={notify}
                  onRefresh={() => loadWorkspaceData()}
                />
              )}
              {settingsTab === "commitments" && (
                <CommitmentsAndP7Panel
                  facultyList={facultyData}
                  p7List={settingsData?.p7_activities || projection?.p7_activities || []}
                  p7Config={projection?.p7_config || settingsData?.schedule_config?.p7_config}
                  canEdit={canEdit}
                  onNotify={notify}
                  onRefresh={() => loadWorkspaceData()}
                  onOpenP7Manager={(act) => setP7ModalState({ open: true, targetBlock: act || null })}
                />
              )}
              {settingsTab === "changes" && (
                <ChangeRequestsPanel
                  requirements={requirements}
                  changeRequests={changeRequests}
                  canEdit={canEdit}
                  onNotify={notify}
                  onRefresh={() => loadWorkspaceData()}
                  onPublishedVersion={async (verId) => {
                    await loadWorkspaceData(verId);
                  }}
                />
              )}
              {settingsTab === "exports" && (
                <ExportsAndAuditPanel
                  projection={projection}
                  auditLogs={auditLogs}
                  backups={settingsData?.backups || []}
                  canEdit={canEdit}
                  onNotify={notify}
                  onRefresh={() => loadWorkspaceData()}
                />
              )}
            </div>
          )}
        </main>

        {/* Right-Hand Side Validation & History Panel */}
        {showSidebarOnView && showSidebar && (
          <ValidationSidebar
            projection={projection}
            canEdit={canEdit}
            busyUndoRedo={busyUndoRedo}
            onUndo={handleUndo}
            onRedo={handleRedo}
            onFocusNotification={handleFocusNotification}
            onFocusSessionId={handleFocusSessionId}
            onResolveConflict={(n) => handleResolveConflictIds(n.affected_session_ids, n.explanation)}
          />
        )}
      </div>
      </div>

      {/* Block Inspector, Lock & Split 1+1 / Merge Drawer */}
      <SessionModal
        versionId={selectedVersionId}
        session={editingSession}
        rooms={projection?.rooms || roomsData.rooms || []}
        faculty={projection?.faculty || []}
        days={projection?.days || ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]}
        allSessions={projection?.sessions || []}
        onClose={() => setEditingSession(null)}
        onProjectionUpdated={handleProjectionUpdated}
        onDelete={handleDeleteSession}
        onAutoResolveConflict={(sess) =>
          handleResolveConflictIds([sess.id], `Resolve placement for ${sess.division_name}: ${sess.subject_short_name} (${sess.room_code})`)
        }
      />

      {/* Scoped Regeneration Preview Dialog (GLOBAL / CLASS / AREA) */}
      <RegenerateModal
        open={regenModalOpen}
        baseVersionId={selectedVersionId}
        divisions={projection?.divisions || []}
        faculty={projection?.faculty || []}
        rooms={projection?.rooms || roomsData.rooms || []}
        days={projection?.days || ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]}
        onClose={() => setRegenModalOpen(false)}
        onPublished={(newProj, msg) => {
          handleProjectionUpdated(newProj, msg);
          loadWorkspaceData(newProj.version.id);
        }}
      />

      {/* P7 Duration, Option A/B Locks & Option C Block Replacement Modal */}
      {projection?.p7_config && (
        <P7ManagementModal
          open={p7ModalState.open}
          versionId={selectedVersionId}
          p7Config={projection.p7_config}
          targetBlock={p7ModalState.targetBlock}
          faculty={projection.faculty}
          rooms={projection.rooms}
          subjects={subjectsManagerList}
          subjectHoursReport={projection.subject_hours_report}
          canEdit={canEdit}
          onClose={() => setP7ModalState({ open: false, targetBlock: null })}
          onUpdated={async (updatedProj, msg) => {
            if (updatedProj) {
              handleProjectionUpdated(updatedProj, msg || "Updated P7 allocation.");
            } else {
              await loadWorkspaceData();
              if (msg) notify(msg);
            }
          }}
        />
      )}

      {/* Dependency-Aware Cascading Move Preview Modal */}
      <CascadePreviewModal
        open={cascadeState.open}
        dragSession={cascadeState.session}
        targetDay={cascadeState.targetDay}
        targetPeriod={cascadeState.targetPeriod}
        days={projection?.days || ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]}
        validation={cascadeState.validation}
        busy={cascadeState.busy}
        resolveTitle={cascadeState.resolveTitle}
        onApplyCascade={handleApplyCascade}
        onSelectAlternative={handleSelectAlternative}
        onCancel={() => {
          setCascadeState({ open: false, session: null, targetDay: 0, targetPeriod: 1, validation: null, busy: false });
          setSaveStatus("SAVED");
        }}
      />

      {/* Publish Confirmation Dialog */}
      <dialog
        ref={publishConfirmRef}
        aria-labelledby="ws-pub-title"
        onClose={() => setPublishConfirmOpen(false)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setPublishConfirmOpen(false);
        }}
        className="w-full max-w-md rounded-2xl border border-emerald-300 bg-white p-6 shadow-2xl"
      >
        {projection && (
          <div className="space-y-4">
            <h1 id="ws-pub-title" className="text-base font-bold text-[#1E3A5F]">
              Confirm Publish Active Timetable
            </h1>
            <p className="text-xs text-slate-600">
              Publish <strong>{projection.version.name} (v{projection.version.version_number})</strong> as the department&apos;s live timetable?
              {activePublishedVersion && activePublishedVersion.id !== projection.version.id
                ? ` Existing published v${activePublishedVersion.version_number} (${activePublishedVersion.name}) will move to ARCHIVED history for instant rollback.`
                : ""}
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                autoFocus
                onClick={() => setPublishConfirmOpen(false)}
                className="rounded-lg border border-slate-300 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={lifecycleBusy}
                onClick={() => void handleLifecycleAction("PUBLISH")}
                className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
              >
                Confirm Publish
              </button>
            </div>
          </div>
        )}
      </dialog>

      {/* Discard Draft Confirmation Dialog */}
      <dialog
        ref={discardConfirmRef}
        aria-labelledby="ws-discard-title"
        onClose={() => setDiscardConfirmOpen(false)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setDiscardConfirmOpen(false);
        }}
        className="w-full max-w-sm rounded-2xl border border-rose-300 bg-white p-6 shadow-2xl"
      >
        {projection && (
          <div className="space-y-4">
            <h1 id="ws-discard-title" className="text-base font-bold text-rose-800">
              Discard Working Draft?
            </h1>
            <p className="text-xs text-slate-600">
              Permanently remove <strong>{projection.version.name} (v{projection.version.version_number})</strong>? Active published timetables remain untouched.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                autoFocus
                onClick={() => setDiscardConfirmOpen(false)}
                className="rounded-lg border border-slate-300 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Keep Draft
              </button>
              <button
                type="button"
                disabled={lifecycleBusy}
                onClick={() => void handleLifecycleAction("DISCARD")}
                className="rounded-lg bg-rose-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-700"
              >
                Discard Draft
              </button>
            </div>
          </div>
        )}
      </dialog>
    </div>
  );
}
