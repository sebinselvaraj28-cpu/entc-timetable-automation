"""Schedule validator and independent Classroom vs Laboratory utilization calculator."""
from __future__ import annotations

from collections import defaultdict

from app.engine.contracts import EngineDivision, EngineRoom, EngineSessionSnapshot, ValidationConflict
from app.engine.solver import PRACTICAL_TYPES


def validate_sessions(
    sessions: list[EngineSessionSnapshot],
    divisions: list[EngineDivision],
    rooms: list[EngineRoom],
) -> tuple[list[ValidationConflict], list[ValidationConflict]]:
    """Return (hard_conflicts, soft_warnings) for a list of scheduled sessions."""
    hard: list[ValidationConflict] = []
    soft: list[ValidationConflict] = []

    div_by_id = {d.id: d for d in divisions}
    room_by_id = {r.id: r for r in rooms}

    fac_slots: dict[tuple[int, int, int], list[EngineSessionSnapshot]] = defaultdict(list)
    room_slots: dict[tuple[int, int, int], list[EngineSessionSnapshot]] = defaultdict(list)
    div_whole_slots: dict[tuple[int, int, int], list[EngineSessionSnapshot]] = defaultdict(list)
    div_batch_slots: dict[tuple[int, int, int, int], list[EngineSessionSnapshot]] = defaultdict(list)
    prac_slots_by_div_day: dict[tuple[int, int], set[int]] = defaultdict(set)

    for s in sessions:
        for off in range(s.duration_periods):
            p = s.start_period + off
            if s.faculty_id is not None and not s.faculty_is_external:
                fac_slots[(s.faculty_id, s.day_of_week, p)].append(s)
            if s.room_id is not None:
                room_slots[(s.room_id, s.day_of_week, p)].append(s)
            if s.practical_group_id is None:
                div_whole_slots[(s.division_id, s.day_of_week, p)].append(s)
            else:
                div_batch_slots[(s.division_id, s.practical_group_id, s.day_of_week, p)].append(s)
            if s.session_type in PRACTICAL_TYPES:
                prac_slots_by_div_day[(s.division_id, s.day_of_week)].add(p)

    for (fid, d, p), items in fac_slots.items():
        if len(items) > 1:
            fcode = items[0].faculty_code or str(fid)
            hard.append(
                ValidationConflict(
                    code="FACULTY_CLASH",
                    severity="HARD",
                    message=f"Faculty {fcode} has {len(items)} overlapping sessions on day {d + 1} period {p}.",
                    day_of_week=d,
                    period_no=p,
                    faculty_code=fcode,
                )
            )

    for (rid, d, p), items in room_slots.items():
        if len(items) > 1:
            rcode = room_by_id[rid].code if rid in room_by_id else str(rid)
            hard.append(
                ValidationConflict(
                    code="ROOM_CLASH",
                    severity="HARD",
                    message=f"Room {rcode} is double-booked on day {d + 1} period {p}.",
                    day_of_week=d,
                    period_no=p,
                    room_code=rcode,
                )
            )

    for (div_id, d, p), items in div_whole_slots.items():
        div_name = div_by_id[div_id].name if div_id in div_by_id else str(div_id)
        if len(items) > 1:
            hard.append(
                ValidationConflict(
                    code="CLASS_CLASH",
                    severity="HARD",
                    message=f"Class {div_name} has {len(items)} overlapping whole-class sessions on day {d + 1} period {p}.",
                    day_of_week=d,
                    period_no=p,
                    division_name=div_name,
                )
            )
        # Overlap with batch sessions in the same division
        div = div_by_id.get(div_id)
        if div:
            for gid in div.batch_ids:
                if (div_id, gid, d, p) in div_batch_slots:
                    hard.append(
                        ValidationConflict(
                            code="CLASS_BATCH_CLASH",
                            severity="HARD",
                            message=f"Class {div_name} whole-class session overlaps with batch practical on day {d + 1} period {p}.",
                            day_of_week=d,
                            period_no=p,
                            division_name=div_name,
                        )
                    )
                    break

    for (div_id, gid, d, p), items in div_batch_slots.items():
        if len(items) > 1:
            div_name = div_by_id[div_id].name if div_id in div_by_id else str(div_id)
            hard.append(
                ValidationConflict(
                    code="BATCH_CLASH",
                    severity="HARD",
                    message=f"Batch {gid} in {div_name} is double-booked on day {d + 1} period {p}.",
                    day_of_week=d,
                    period_no=p,
                    division_name=div_name,
                )
            )

    # Academic rule: max 2 practical slots per day per division & min 3 lecture-only mornings
    for div in divisions:
        lec_only_mornings = 0
        theory_count = sum(s.duration_periods for s in sessions if s.division_id == div.id and s.session_type == "THEORY")
        for d in range(5):
            prac_ps = prac_slots_by_div_day.get((div.id, d), set())
            if len(prac_ps) > 2:
                hard.append(
                    ValidationConflict(
                        code="MAX_PRACTICALS_EXCEEDED",
                        severity="HARD",
                        message=f"Class {div.name} has {len(prac_ps)} practical slots on day {d + 1} (max 2 allowed).",
                        day_of_week=d,
                        division_name=div.name,
                    )
                )
            if 1 not in prac_ps and 2 not in prac_ps:
                lec_only_mornings += 1
        if theory_count >= 6 and lec_only_mornings < 3:
            soft.append(
                ValidationConflict(
                    code="LECTURE_MORNINGS_LOW",
                    severity="SOFT",
                    message=f"Class {div.name} has only {lec_only_mornings} lecture-only mornings (target >= 3).",
                    division_name=div.name,
                )
            )

    return hard, soft

