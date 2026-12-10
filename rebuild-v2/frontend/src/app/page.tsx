export default function TimetablePage() {
  return (
    <section className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Weekly Timetable</h1>
          <p className="text-sm text-slate-600">
            View and edit Master, Class, Faculty, Classroom, and Laboratory schedules.
          </p>
        </div>
      </div>
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500 shadow-xs">
        Timetable grid module ready for Phase 4 implementation.
      </div>
    </section>
  );
}
