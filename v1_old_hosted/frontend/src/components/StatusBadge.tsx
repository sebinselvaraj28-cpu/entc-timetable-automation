"use client";

const BADGE_STYLES: Record<string, string> = {
  COMPLETE: "bg-emerald-50 text-emerald-700 border-emerald-200",
  VALID: "bg-emerald-50 text-emerald-700 border-emerald-200",
  GREEN: "bg-emerald-50 text-emerald-700 border-emerald-200",
  OPTIMAL: "bg-emerald-50 text-emerald-700 border-emerald-200",
  PUBLISHED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  PIPELINE: "bg-indigo-50 text-indigo-800 border-indigo-200",
  APPROVED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  CONFIRMED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  APPLIED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  HAS_AVAILABILITY: "bg-emerald-50 text-emerald-700 border-emerald-200",
  "PARTIALLY SCHEDULED": "bg-amber-50 text-amber-800 border-amber-200",
  WARNINGS: "bg-amber-50 text-amber-800 border-amber-200",
  YELLOW: "bg-amber-50 text-amber-800 border-amber-200",
  PARTIAL: "bg-amber-50 text-amber-800 border-amber-200",
  GENERATED: "bg-amber-50 text-amber-800 border-amber-200",
  EXPERIMENTAL: "bg-purple-100 text-purple-900 border-purple-300",
  STANDARD: "bg-slate-100 text-slate-800 border-slate-300",
  CASCADE_REQUIRED: "bg-indigo-50 text-indigo-800 border-indigo-300",
  UNEVEN_DISTRIBUTION: "bg-amber-50 text-amber-800 border-amber-200",
  EXCESS_DAILY_WORKLOAD: "bg-amber-50 text-amber-800 border-amber-200",
  EXCESS_WEEKLY_WORKLOAD: "bg-amber-50 text-amber-800 border-amber-200",
  EXCESSIVE_CONSECUTIVE: "bg-amber-50 text-amber-800 border-amber-200",
  DRAFT: "bg-sky-50 text-sky-700 border-sky-200",
  PROVISIONAL: "bg-sky-50 text-sky-700 border-sky-200",
  "PENDING VERIFICATION": "bg-purple-50 text-purple-700 border-purple-200",
  PENDING_VERIFICATION: "bg-purple-50 text-purple-700 border-purple-200",
  UNSCHEDULED: "bg-rose-50 text-rose-700 border-rose-200",
  INVALID: "bg-rose-50 text-rose-700 border-rose-200",
  RED: "bg-rose-50 text-rose-700 border-rose-200",
  REJECTED: "bg-rose-50 text-rose-700 border-rose-200",
  EXCLUDED: "bg-slate-100 text-slate-600 border-slate-300",
  ARCHIVED: "bg-slate-100 text-slate-600 border-slate-300",
};

export function StatusBadge({ status }: { status: string }) {
  const key = status.toUpperCase();
  const cls = BADGE_STYLES[key] || "bg-slate-100 text-slate-700 border-slate-200";
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold tracking-wide ${cls}`}>
      {status}
    </span>
  );
}
