import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TimetableGrid } from "@/components/timetable/TimetableGrid";
import { UtilizationHeatmap } from "@/components/heatmaps/UtilizationHeatmap";
import ExportPage from "@/app/export/page";
import GeneratePage from "@/app/generate/page";
import type { ScheduledSessionItem } from "@/types/timetable";

const mockApiRequest = vi.fn();
const mockDownloadFile = vi.fn();

vi.mock("@/lib/api", () => ({
  apiRequest: (...args: unknown[]) => mockApiRequest(...args),
  downloadFile: (...args: unknown[]) => mockDownloadFile(...args),
  getAccessToken: () => "test-token",
  setAccessToken: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("V2 Frontend Components & Pages", () => {
  beforeEach(() => {
    mockApiRequest.mockImplementation((path: string) => {
      if (path.startsWith("/setup/terms")) return Promise.resolve([{ id: 1, name: "Term 1", is_active: true }]);
      if (path.startsWith("/timetable/versions")) {
        return Promise.resolve([
          { id: 10, name: "Published V2", status: "PUBLISHED", is_blank: false, created_at: "2026-12-10T00:00:00Z", published_at: "2026-12-10T00:00:00Z", session_count: 12 },
        ]);
      }
      if (path.startsWith("/setup/divisions")) return Promise.resolve([{ id: 1, name: "SE-A", year_level: "SE", home_room_id: 1, home_room_code: "326" }]);
      if (path.startsWith("/setup/rooms")) return Promise.resolve([{ id: 3, code: "202", name: "Lab 202", room_type: "LAB", active: true, notes: "" }]);
      if (path.startsWith("/setup/faculty")) return Promise.resolve([{ id: 2, code: "DDK", full_name: "Prof. D. D. Kulkarni", color_hex: "#2563EB", max_weekly_hours: 20, max_daily_hours: 4, is_external: false, active: true }]);
      if (path.startsWith("/setup/subjects")) return Promise.resolve([{ id: 1, code: "PCC-201", name: "Signals", short_name: "S&S", subject_kind: "REGULAR", is_compulsory: true, is_archived: false, batch_scheduling_mode: "COORDINATED" }]);
      if (path.startsWith("/setup/batches")) return Promise.resolve([{ id: 11, division_id: 1, division_name: "SE-A", name: "A1", group_type: "FIXED_BATCH" }]);
      return Promise.resolve([]);
    });
    mockDownloadFile.mockResolvedValue(undefined);
  });

  it("renders TimetableGrid with dynamic periods, breaks, and click-to-edit", () => {
    const onSelect = vi.fn();
    const sessions: ScheduledSessionItem[] = [
      {
        id: 1,
        version_id: 10,
        division_id: 1,
        division_name: "SE-A",
        subject_id: 1,
        subject_name: "Signals & Systems",
        subject_short_name: "S&S",
        faculty_id: 2,
        faculty_code: "DDK",
        faculty_color: "#2563EB",
        room_id: 1,
        room_code: "326",
        practical_group_id: null,
        practical_group_name: null,
        day_of_week: 0,
        start_period: 1,
        duration_periods: 1,
        session_type: "THEORY",
        is_locked: false,
        sync_group_id: null,
        split_group_id: null,
        custom_label: null,
      },
    ];

    render(
      <TimetableGrid
        days={["Monday", "Tuesday"]}
        periods={[
          { period_no: 1, label: "P1", start_time: "09:00", end_time: "10:00", duration_minutes: 60, is_p7: false, is_locked: false },
          { period_no: 2, label: "P2", start_time: "10:00", end_time: "11:00", duration_minutes: 60, is_p7: false, is_locked: false },
          { period_no: 3, label: "P3", start_time: "11:45", end_time: "12:45", duration_minutes: 60, is_p7: false, is_locked: false },
        ]}
        breaks={[{ id: "long", label: "LONG BREAK", after_period: 2, start_time: "11:00", end_time: "11:45", duration_minutes: 45 }]}
        sessions={sessions}
        editable={true}
        onSelectSession={onSelect}
      />
    );

    expect(screen.getByText("S&S")).toBeInTheDocument();
    expect(screen.getByText("45m")).toBeInTheDocument();
    fireEvent.click(screen.getByText("S&S"));
    expect(onSelect).toHaveBeenCalledTimes(1);
  });

  it("renders isolated UtilizationHeatmap for classrooms or labs", () => {
    render(
      <UtilizationHeatmap
        title="Laboratory Utilization Heatmap"
        subtitle="Dedicated lab view"
        days={["Monday"]}
        items={[
          {
            room_id: 3,
            room_code: "202",
            room_name: "Lab 202",
            room_type: "LAB",
            occupied_slots: 2,
            total_slots: 6,
            utilization_pct: 33.3,
            cells: [
              { day_of_week: 0, period_no: 1, occupied: true, division_name: "SE-A", subject_short_name: "AC", session_type: "PRACTICAL", faculty_code: "KDP", batch_name: "A1" },
            ],
          },
        ]}
      />
    );
    expect(screen.getByText("Laboratory Utilization Heatmap")).toBeInTheDocument();
    expect(screen.getByText("33.3% (2/6)")).toBeInTheDocument();
    expect(screen.getByText("SE-A")).toBeInTheDocument();
  });

  it("toggles footer checkboxes and triggers separated Excel downloads on /export", async () => {
    render(<ExportPage />);
    await waitFor(() => expect(screen.getByText("Export Centre")).toBeInTheDocument());

    const sigCheckbox = screen.getByLabelText("Signature Section") as HTMLInputElement;
    expect(sigCheckbox.checked).toBe(false);
    fireEvent.click(sigCheckbox);
    expect(sigCheckbox.checked).toBe(true);

    fireEvent.click(screen.getByText("Master Timetable (.xlsx)"));
    await waitFor(() => expect(mockDownloadFile).toHaveBeenCalled());
    const urlArg = mockDownloadFile.mock.calls[0][0] as string;
    expect(urlArg).toContain("mode=master");
    expect(urlArg).toContain("include_signature_section=true");
  });

  it("creates an entirely blank timetable version on /generate", async () => {
    mockApiRequest.mockImplementation((path: string, opts?: RequestInit) => {
      if (path === "/timetable/versions/blank" && opts?.method === "POST") {
        return Promise.resolve({ id: 99, name: "Manual Blank Timetable", status: "DRAFT", is_blank: true, created_at: "2026-12-10T00:00:00Z", published_at: null, session_count: 0 });
      }
      if (path.startsWith("/setup/terms")) return Promise.resolve([{ id: 1, name: "Term 1", is_active: true }]);
      if (path.startsWith("/timetable/versions")) return Promise.resolve([]);
      if (path.startsWith("/setup/divisions")) return Promise.resolve([{ id: 1, name: "SE-A", year_level: "SE", home_room_id: 1, home_room_code: "326" }]);
      if (path.startsWith("/setup/subjects")) return Promise.resolve([{ id: 1, code: "PCC-201", name: "Signals", short_name: "S&S", subject_kind: "REGULAR", is_compulsory: true, is_archived: false, batch_scheduling_mode: "COORDINATED" }]);
      if (path.startsWith("/setup/faculty")) return Promise.resolve([]);
      if (path.startsWith("/setup/rooms")) return Promise.resolve([]);
      if (path.startsWith("/setup/batches")) return Promise.resolve([]);
      return Promise.resolve([]);
    });

    render(<GeneratePage />);
    await waitFor(() => expect(screen.getByText("Create Blank Timetable")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Create Blank Timetable"));
    await waitFor(() => expect(screen.getByText(/Manual Session Placement \(Version #99\)/)).toBeInTheDocument());
  });
});
