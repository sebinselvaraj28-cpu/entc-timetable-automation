"""Faculty, commitments, rooms, suitability preferences, operational groups, settings, and audit endpoints."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.academic import (
    AcademicTerm,
    Division,
    Faculty,
    FacultyAbsence,
    FacultyCommitment,
    PracticalGroup,
    Room,
    SpecialActivity,
    Subject,
    SubjectRoomPreference,
    TimeSlot,
)
from app.models.loadsheet import TeachingRequirement
from app.models.schedule import ScheduledSession
from app.models.system import AuditLog, SystemSetting, User
from app.schemas import (
    ExportSectionPreferencesRequest,
    ExportSignatoriesUpdateRequest,
    FacultyAbsenceCreateRequest,
    FacultyCommitmentCreateRequest,
    FacultySubstitutionApplyRequest,
    FacultyUpdateRequest,
    LabUtilizationConfigUpdateRequest,
    P7ConfigUpdateRequest,
    P7EntireLockRequest,
    PracticalGroupCreateRequest,
    PracticalGroupUpdateRequest,
    RoomAvailabilityUpdateRequest,
    RoomPreferenceCreateRequest,
    RoomUpdateRequest,
    SpecialActivityUpdateRequest,
    WorkloadThresholdUpdateRequest,
)
from app.services.p7_service import ensure_schedule_config, toggle_entire_p7_lock, update_p7_config
from app.services.faculty_service import (
    analyze_absence_and_suggestions,
    apply_faculty_substitutions,
    build_faculty_management_report,
)
from app.services.timetable_views import build_version_projections

router = APIRouter(tags=["Academics & Settings"])


def _active_term(db: Session) -> AcademicTerm:
    term = db.query(AcademicTerm).filter(AcademicTerm.is_active.is_(True)).first()
    if not term:
        raise HTTPException(status_code=404, detail="No active academic term found")
    return term


@router.get("/faculty")
def list_faculty(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    term = _active_term(db)
    fac_list = db.query(Faculty).filter(Faculty.term_id == term.id).order_by(Faculty.sr_no).all()
    comms = db.query(FacultyCommitment).filter(FacultyCommitment.term_id == term.id, FacultyCommitment.active.is_(True)).all()
    comm_by_fac: dict[int, list] = {}
    for c in comms:
        comm_by_fac.setdefault(c.faculty_id, []).append(
            {
                "id": c.id,
                "title": c.title,
                "commitment_type": c.commitment_type,
                "day_of_week": c.day_of_week,
                "period_no": c.period_no,
                "weekly_hours": c.weekly_hours,
                "notes": c.notes,
            }
        )
    return {
        "faculty": [
            {
                "id": f.id,
                "sr_no": f.sr_no,
                "code": f.code,
                "full_name": f.full_name,
                "project_seminar_hours": f.project_seminar_hours,
                "reported_teaching_hours": f.reported_teaching_hours,
                "report_total_hours": f.reported_total_hours,
                "max_weekly_hours": f.max_weekly_hours,
                "max_daily_hours": f.max_daily_hours,
                "max_consecutive_hours": f.max_consecutive_hours,
                "color_hex": f.color_hex or "#1E3A5F",
                "active": f.active,
                "commitments": comm_by_fac.get(f.id, []),
            }
            for f in fac_list
        ]
    }


@router.get("/faculty/management")
def get_faculty_management(
    version_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    term = _active_term(db)
    return build_faculty_management_report(db, term.id, version_id)


@router.patch("/faculty/{faculty_id}")
def update_faculty_settings(
    faculty_id: int,
    payload: FacultyUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    fac = db.query(Faculty).filter(Faculty.id == faculty_id).first()
    if not fac:
        raise HTTPException(status_code=404, detail="Faculty not found")
    if payload.color_hex is not None:
        fac.color_hex = payload.color_hex
    if "max_daily_hours" in payload.model_fields_set:
        fac.max_daily_hours = payload.max_daily_hours
    if "max_weekly_hours" in payload.model_fields_set:
        fac.max_weekly_hours = payload.max_weekly_hours
    if "max_consecutive_hours" in payload.model_fields_set:
        fac.max_consecutive_hours = payload.max_consecutive_hours
    db.commit()
    return {"id": fac.id, "code": fac.code, "color_hex": fac.color_hex}


@router.post("/faculty/absences")
def create_faculty_absence(
    payload: FacultyAbsenceCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    fac = db.query(Faculty).filter(Faculty.id == payload.faculty_id, Faculty.term_id == term.id).first()
    if not fac:
        raise HTTPException(status_code=404, detail="Faculty not found")
    ab = FacultyAbsence(
        term_id=term.id,
        faculty_id=fac.id,
        absence_type=payload.absence_type,
        day_of_week=payload.day_of_week,
        period_no=payload.period_no,
        start_date=payload.start_date,
        end_date=payload.end_date,
        reason=payload.reason,
        active=True,
    )
    db.add(ab)
    db.add(
        AuditLog(
            term_id=term.id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="MARK_FACULTY_ABSENT",
            entity_type="FacultyAbsence",
            entity_id=fac.code,
            details_json=json.dumps(payload.model_dump()),
        )
    )
    db.commit()
    db.refresh(ab)
    return {"id": ab.id, "faculty_code": fac.code, "absence_type": ab.absence_type}


@router.delete("/faculty/absences/{absence_id}")
def clear_faculty_absence(
    absence_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    ab = db.query(FacultyAbsence).filter(FacultyAbsence.id == absence_id).first()
    if not ab:
        raise HTTPException(status_code=404, detail="FacultyAbsence not found")
    ab.active = False
    db.add(
        AuditLog(
            term_id=ab.term_id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="RESTORE_FACULTY_AVAILABLE",
            entity_type="FacultyAbsence",
            entity_id=str(absence_id),
            details_json="{}",
        )
    )
    db.commit()
    return {"cleared": absence_id}


@router.get("/faculty/absences/{absence_id}/suggestions")
def get_absence_suggestions(
    absence_id: int,
    version_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return analyze_absence_and_suggestions(db, version_id, absence_id)


@router.post("/faculty/substitutions/apply")
def apply_substitutions_endpoint(
    version_id: int,
    payload: FacultySubstitutionApplyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    res = apply_faculty_substitutions(
        db,
        version_id,
        payload.absence_id,
        [a.model_dump() for a in payload.assignments],
        allow_locked=payload.allow_locked,
        notes=payload.notes,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )
    return {**res, "projection": build_version_projections(db, version_id)}


@router.put("/settings/workload-thresholds")
def update_workload_thresholds(
    payload: WorkloadThresholdUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    row = db.query(SystemSetting).filter(SystemSetting.key == "workload_thresholds").first()
    val = json.dumps(payload.model_dump())
    if not row:
        row = SystemSetting(key="workload_thresholds", value_json=val, description="Faculty workload warning thresholds")
        db.add(row)
    else:
        row.value_json = val
    db.add(
        AuditLog(
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="UPDATE_WORKLOAD_THRESHOLDS",
            entity_type="SystemSetting",
            entity_id="workload_thresholds",
            details_json=val,
        )
    )
    db.commit()
    return payload.model_dump()


@router.post("/faculty/commitments")
def add_faculty_commitment(
    payload: FacultyCommitmentCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    fac = db.query(Faculty).filter(Faculty.id == payload.faculty_id, Faculty.term_id == term.id).first()
    if not fac:
        raise HTTPException(status_code=404, detail="Faculty not found")
    comm = FacultyCommitment(
        term_id=term.id,
        faculty_id=payload.faculty_id,
        title=payload.title,
        commitment_type=payload.commitment_type,
        day_of_week=payload.day_of_week,
        period_no=payload.period_no,
        weekly_hours=payload.weekly_hours,
        notes=payload.notes,
    )
    db.add(comm)
    db.add(
        AuditLog(
            term_id=term.id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="ADD_FACULTY_COMMITMENT",
            entity_type="FacultyCommitment",
            entity_id=str(fac.code),
            details_json=json.dumps(payload.model_dump()),
        )
    )
    db.commit()
    db.refresh(comm)
    return {"id": comm.id, "faculty_code": fac.code, "title": comm.title}


@router.delete("/faculty/commitments/{commitment_id}")
def delete_faculty_commitment(
    commitment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    comm = db.query(FacultyCommitment).filter(FacultyCommitment.id == commitment_id).first()
    if not comm:
        raise HTTPException(status_code=404, detail="Commitment not found")
    db.delete(comm)
    db.add(
        AuditLog(
            term_id=comm.term_id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="DELETE_FACULTY_COMMITMENT",
            entity_type="FacultyCommitment",
            entity_id=str(commitment_id),
            details_json="{}",
        )
    )
    db.commit()
    return {"deleted": commitment_id}


@router.get("/rooms")
def list_rooms(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    term = _active_term(db)
    rooms = db.query(Room).order_by(Room.room_type, Room.code).all()
    prefs = db.query(SubjectRoomPreference).filter(SubjectRoomPreference.term_id == term.id).order_by(SubjectRoomPreference.subject_id, SubjectRoomPreference.priority_rank).all()
    subj_map = {s.id: s for s in db.query(Subject).filter(Subject.term_id == term.id).all()}
    room_map = {r.id: r for r in rooms}
    avail_row = db.query(SystemSetting).filter(SystemSetting.key == "room_availability_config").first()
    avail_map: dict[str, list] = {}
    if avail_row and avail_row.value_json:
        try:
            parsed = json.loads(avail_row.value_json)
            if isinstance(parsed, dict):
                avail_map = parsed
        except (ValueError, TypeError):
            pass
    return {
        "rooms": [
            {
                "id": r.id,
                "code": r.code,
                "name": r.name,
                "room_type": r.room_type,
                "capacity": r.capacity,
                "floor": r.floor,
                "active": r.active,
                "notes": r.notes,
                "blocked_slots": avail_map.get(str(r.id), []),
            }
            for r in rooms
        ],
        "preferences": [],
    }


@router.put("/rooms/{room_id}/availability")
def update_room_availability(
    room_id: int,
    payload: RoomAvailabilityUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    room = db.query(Room).filter(Room.id == room_id).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    row = db.query(SystemSetting).filter(SystemSetting.key == "room_availability_config").first()
    avail_map: dict[str, list] = {}
    if row and row.value_json:
        try:
            parsed = json.loads(row.value_json)
            if isinstance(parsed, dict):
                avail_map = parsed
        except (ValueError, TypeError):
            pass
    cleaned = [
        {"day_of_week": int(b.day_of_week), "period_no": int(b.period_no), "reason": b.reason or "Configured unavailable"}
        for b in payload.blocked_slots
        if 0 <= int(b.day_of_week) <= 4 and 1 <= int(b.period_no) <= 7
    ]
    if cleaned:
        avail_map[str(room.id)] = cleaned
    else:
        avail_map.pop(str(room.id), None)

    val_json = json.dumps(avail_map)
    if not row:
        db.add(
            SystemSetting(
                key="room_availability_config",
                value_json=val_json,
                description="Explicit per-room unavailable slot restrictions (day_of_week, period_no).",
            )
        )
    else:
        row.value_json = val_json

    db.add(
        AuditLog(
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="UPDATE_ROOM_AVAILABILITY",
            entity_type="Room",
            entity_id=room.code,
            details_json=json.dumps({"room_id": room.id, "blocked_slots": cleaned}),
        )
    )
    db.commit()
    return {"room_id": room.id, "room_code": room.code, "blocked_slots": cleaned}


@router.patch("/rooms/{room_id}")
def update_room(
    room_id: int,
    payload: RoomUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    room = db.query(Room).filter(Room.id == room_id).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    if payload.capacity is not None or "capacity" in payload.model_fields_set:
        room.capacity = payload.capacity
    if payload.active is not None:
        room.active = payload.active
    if payload.notes is not None:
        room.notes = payload.notes
    db.add(
        AuditLog(
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="UPDATE_ROOM",
            entity_type="Room",
            entity_id=room.code,
            details_json=json.dumps(payload.model_dump(exclude_none=False)),
        )
    )
    db.commit()
    return {"id": room.id, "code": room.code, "capacity": room.capacity, "active": room.active}


@router.post("/rooms/preferences")
def add_room_preference(
    payload: RoomPreferenceCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    subj = db.query(Subject).filter(Subject.id == payload.subject_id, Subject.term_id == term.id).first()
    room = db.query(Room).filter(Room.id == payload.room_id).first()
    if not subj or not room:
        raise HTTPException(status_code=404, detail="Subject or Room not found")
    pref = SubjectRoomPreference(
        term_id=term.id,
        subject_id=subj.id,
        subject_keyword=subj.name,
        room_id=room.id,
        priority_rank=payload.priority_rank,
        is_required=payload.is_required,
        source="USER",
        notes=payload.notes,
    )
    db.add(pref)
    db.add(
        AuditLog(
            term_id=term.id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="ADD_ROOM_PREFERENCE",
            entity_type="SubjectRoomPreference",
            entity_id=f"{subj.short_name}->{room.code}",
            details_json=json.dumps(payload.model_dump()),
        )
    )
    db.commit()
    db.refresh(pref)
    return {"id": pref.id, "subject": subj.name, "room": room.code}


@router.delete("/rooms/preferences/{pref_id}")
def delete_room_preference(
    pref_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    pref = db.query(SubjectRoomPreference).filter(SubjectRoomPreference.id == pref_id).first()
    if not pref:
        raise HTTPException(status_code=404, detail="Preference not found")
    db.delete(pref)
    db.commit()
    return {"deleted": pref_id}


@router.get("/groups")
def list_groups(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    term = _active_term(db)
    divs = {d.id: d for d in db.query(Division).filter(Division.term_id == term.id).all()}
    subjs = {s.id: s for s in db.query(Subject).filter(Subject.term_id == term.id).all()}
    groups = db.query(PracticalGroup).filter(PracticalGroup.term_id == term.id).order_by(PracticalGroup.division_id, PracticalGroup.id).all()
    return {
        "divisions": [{"id": d.id, "name": d.name, "year_level": d.year_level, "is_combined": d.is_combined} for d in divs.values()],
        "subjects": [{"id": s.id, "code": s.code, "name": s.name, "year_level": s.year_level} for s in subjs.values()],
        "groups": [
            {
                "id": g.id,
                "division_id": g.division_id,
                "division_name": divs[g.division_id].name if g.division_id in divs else "",
                "subject_id": g.subject_id,
                "subject_name": subjs[g.subject_id].name if g.subject_id in subjs else None,
                "name": g.name,
                "group_type": g.group_type,
                "student_count": g.student_count,
                "is_provisional": g.is_provisional,
                "active": g.active,
                "notes": g.notes,
            }
            for g in groups
        ],
    }


def _sync_be_operational_requirement_groups(db: Session, term_id: int, division_id: int, subject_id: int) -> None:
    """Keep BE PracticalGroup assignments synchronized with TeachingRequirement.target_group_ids_json without dangling deleted IDs."""
    active_groups = (
        db.query(PracticalGroup)
        .filter(
            PracticalGroup.term_id == term_id,
            PracticalGroup.division_id == division_id,
            PracticalGroup.subject_id == subject_id,
            PracticalGroup.group_type == "OPERATIONAL_GROUP",
            PracticalGroup.active.is_(True),
        )
        .order_by(PracticalGroup.id)
        .all()
    )
    fallback_fixed = []
    if not active_groups:
        fallback_fixed = (
            db.query(PracticalGroup)
            .filter(
                PracticalGroup.term_id == term_id,
                PracticalGroup.division_id == division_id,
                PracticalGroup.group_type == "FIXED_BATCH",
                PracticalGroup.active.is_(True),
            )
            .order_by(PracticalGroup.id)
            .all()
        )
    target_groups = active_groups or fallback_fixed
    req = (
        db.query(TeachingRequirement)
        .filter(
            TeachingRequirement.term_id == term_id,
            TeachingRequirement.division_id == division_id,
            TeachingRequirement.subject_id == subject_id,
            TeachingRequirement.session_type == "PRACTICAL",
        )
        .first()
    )
    if req:
        req.target_group_ids_json = json.dumps([g.id for g in target_groups])
        req.target_group_labels = ",".join(g.name for g in target_groups) if target_groups else "ALL"
        req.faculty_workload_hours = req.weekly_hours * max(1, len(target_groups))


@router.post("/groups")
def create_practical_group(
    payload: PracticalGroupCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    term = _active_term(db)
    grp = PracticalGroup(
        term_id=term.id,
        division_id=payload.division_id,
        subject_id=payload.subject_id,
        name=payload.name,
        group_type=payload.group_type,
        student_count=payload.student_count,
        is_provisional=payload.is_provisional,
        notes=payload.notes,
    )
    db.add(grp)
    db.flush()
    if payload.subject_id:
        _sync_be_operational_requirement_groups(db, term.id, payload.division_id, payload.subject_id)
    db.add(
        AuditLog(
            term_id=term.id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="CREATE_PRACTICAL_GROUP",
            entity_type="PracticalGroup",
            entity_id=grp.name,
            details_json=json.dumps(payload.model_dump()),
        )
    )
    db.commit()
    db.refresh(grp)
    return {"id": grp.id, "name": grp.name}


@router.patch("/groups/{group_id}")
def update_practical_group(
    group_id: int,
    payload: PracticalGroupUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    grp = db.query(PracticalGroup).filter(PracticalGroup.id == group_id).first()
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    if payload.name is not None:
        grp.name = payload.name
    if "student_count" in payload.model_fields_set:
        grp.student_count = payload.student_count
    if payload.is_provisional is not None:
        grp.is_provisional = payload.is_provisional
    if payload.active is not None:
        grp.active = payload.active
    if payload.notes is not None:
        grp.notes = payload.notes
    if grp.subject_id:
        _sync_be_operational_requirement_groups(db, grp.term_id, grp.division_id, grp.subject_id)
    db.commit()
    return {"id": grp.id, "name": grp.name, "is_provisional": grp.is_provisional, "active": grp.active}


@router.delete("/groups/{group_id}")
def delete_practical_group(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    grp = db.query(PracticalGroup).filter(PracticalGroup.id == group_id).first()
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    if grp.group_type != "OPERATIONAL_GROUP":
        raise HTTPException(status_code=400, detail="Fixed SE/TE batches cannot be deleted")
    term_id, div_id, subj_id = grp.term_id, grp.division_id, grp.subject_id
    db.query(ScheduledSession).filter(ScheduledSession.practical_group_id == group_id).update(
        {"practical_group_id": None}, synchronize_session=False
    )
    # Strip deleted group ID from any TeachingRequirement JSON references before deleting
    for req_row in (
        db.query(TeachingRequirement)
        .filter(TeachingRequirement.term_id == term_id, TeachingRequirement.division_id == div_id)
        .all()
    ):
        gids = json.loads(req_row.target_group_ids_json or "[]")
        if group_id in gids:
            rem_ids = [gid for gid in gids if gid != group_id]
            req_row.target_group_ids_json = json.dumps(rem_ids)
    db.delete(grp)
    db.flush()
    if subj_id:
        _sync_be_operational_requirement_groups(db, term_id, div_id, subj_id)
    db.commit()
    return {"deleted": group_id}


@router.get("/settings")
def get_settings_and_p7(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    term = _active_term(db)
    sys_settings = db.query(SystemSetting).order_by(SystemSetting.key).all()
    acts = db.query(SpecialActivity).filter(SpecialActivity.term_id == term.id).all()
    divs = {d.id: d for d in db.query(Division).filter(Division.term_id == term.id).all()}
    slots = {t.id: t for t in db.query(TimeSlot).filter(TimeSlot.term_id == term.id).all()}
    sched_cfg = ensure_schedule_config(db, term.id)
    entire_p7_locked = bool(sched_cfg.get("p7_config", {}).get("entire_p7_locked", False))
    backups = sorted([p.name for p in Path(settings.BACKUP_DIR).glob("*.db")], reverse=True)
    return {
        "term": {"id": term.id, "name": term.name, "academic_year": term.academic_year},
        "schedule_config": sched_cfg,
        "settings": [
            {"key": s.key, "value": json.loads(s.value_json or "{}"), "description": s.description}
            for s in sys_settings
        ],
        "p7_activities": [
            {
                "id": a.id,
                "division_id": a.division_id,
                "division_name": divs[a.division_id].name if a.division_id in divs else "",
                "day_of_week": slots[a.time_slot_id].day_of_week if a.time_slot_id in slots else 0,
                "day_name": slots[a.time_slot_id].day_name if a.time_slot_id in slots else "",
                "title": a.title,
                "subject_id": getattr(a, "subject_id", None),
                "faculty_id": getattr(a, "faculty_id", None),
                "practical_group_id": getattr(a, "practical_group_id", None),
                "room_id": getattr(a, "room_id", None),
                "duration_minutes": getattr(a, "duration_minutes", None) or sched_cfg["p7_config"]["duration_minutes"],
                "is_locked": bool(getattr(a, "is_locked", False)) or entire_p7_locked,
                "individual_locked": bool(getattr(a, "is_locked", False)),
                "custom_label": getattr(a, "custom_label", None),
                "notes": a.notes,
            }
            for a in acts
        ],
        "backups": backups,
    }


@router.get("/settings/p7/config")
def get_p7_schedule_config(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    term = _active_term(db)
    return ensure_schedule_config(db, term.id)


@router.post("/settings/p7/config")
def update_p7_schedule_config_endpoint(
    payload: P7ConfigUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    return update_p7_config(db, payload, actor_username=current_user.username, actor_role=current_user.role)


@router.post("/settings/p7/lock-slot")
def lock_entire_p7_slot_endpoint(
    payload: P7EntireLockRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    return toggle_entire_p7_lock(db, payload, actor_username=current_user.username, actor_role=current_user.role)


@router.put("/settings/special-activities/{activity_id}")
def update_p7_activity(
    activity_id: int,
    payload: SpecialActivityUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    act = db.query(SpecialActivity).filter(SpecialActivity.id == activity_id).first()
    if not act:
        raise HTTPException(status_code=404, detail="SpecialActivity not found")
    sched_cfg = ensure_schedule_config(db, act.term_id)
    if sched_cfg["p7_config"].get("entire_p7_locked", False):
        raise HTTPException(status_code=409, detail="Entire P7 period is LOCKED. Unlock Entire P7 before editing P7 activities.")
    if getattr(act, "is_locked", False) and payload.is_locked is not False:
        raise HTTPException(status_code=409, detail="This P7 block is LOCKED. Unlock it first before editing.")
    act.title = payload.title
    act.notes = payload.notes
    if payload.subject_id is not None:
        act.subject_id = payload.subject_id
    if payload.faculty_id is not None:
        act.faculty_id = payload.faculty_id
    if payload.practical_group_id is not None:
        act.practical_group_id = payload.practical_group_id
    if payload.room_id is not None:
        act.room_id = payload.room_id
    if payload.duration_minutes is not None:
        act.duration_minutes = payload.duration_minutes
    if payload.is_locked is not None:
        act.is_locked = payload.is_locked
    if payload.custom_label is not None:
        act.custom_label = payload.custom_label
    db.add(
        AuditLog(
            term_id=act.term_id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="UPDATE_P7_ACTIVITY",
            entity_type="SpecialActivity",
            entity_id=str(act.id),
            details_json=json.dumps({"title": payload.title}),
        )
    )
    db.commit()
    return {"id": act.id, "title": act.title, "is_locked": act.is_locked}


@router.post("/settings/backup")
def create_database_backup(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR")),
):
    db_path = settings.DATABASE_URL.replace("sqlite:///", "")
    Path(settings.BACKUP_DIR).mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dest = Path(settings.BACKUP_DIR) / f"timetable_backup_{ts}.db"

    src_conn = sqlite3.connect(db_path)
    dst_conn = sqlite3.connect(str(dest))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    db.add(
        AuditLog(
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="DATABASE_BACKUP",
            entity_type="Database",
            entity_id=dest.name,
            details_json=json.dumps({"bytes": dest.stat().st_size}),
        )
    )
    db.commit()
    return {"filename": dest.name, "size_bytes": dest.stat().st_size}


@router.put("/settings/lab-utilization")
def update_lab_utilization_config(
    payload: LabUtilizationConfigUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    row = db.query(SystemSetting).filter(SystemSetting.key == "lab_utilization_config").first()
    val_json = json.dumps(payload.model_dump())
    if not row:
        row = SystemSetting(
            key="lab_utilization_config",
            value_json=val_json,
            description="Target weekly laboratory utilization threshold and working hours per weekday.",
        )
        db.add(row)
    else:
        row.value_json = val_json
    db.add(
        AuditLog(
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="UPDATE_LAB_UTILIZATION_TARGET",
            entity_type="SystemSetting",
            entity_id="lab_utilization_config",
            details_json=val_json,
        )
    )
    db.commit()
    return payload.model_dump()


@router.put("/settings/export-signatories")
def update_export_signatories(
    payload: ExportSignatoriesUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    row = db.query(SystemSetting).filter(SystemSetting.key == "export_signatories").first()
    val_json = json.dumps(payload.model_dump())
    if not row:
        row = SystemSetting(
            key="export_signatories",
            value_json=val_json,
            description="Configured signatory labels and WEF effective date printed on official exports.",
        )
        db.add(row)
    else:
        row.value_json = val_json
    db.add(
        AuditLog(
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="UPDATE_EXPORT_SIGNATORIES",
            entity_type="SystemSetting",
            entity_id="export_signatories",
            details_json=val_json,
        )
    )
    db.commit()
    return payload.model_dump()


@router.get("/settings/export-preferences")
def get_export_section_preferences(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    defaults = ExportSectionPreferencesRequest().model_dump()
    row = db.query(SystemSetting).filter(SystemSetting.key == "export_section_preferences").first()
    if row and row.value_json:
        try:
            parsed = json.loads(row.value_json)
            if isinstance(parsed, dict):
                defaults.update({k: bool(parsed[k]) for k in defaults if k in parsed})
        except (ValueError, TypeError):
            pass
    return defaults


@router.put("/settings/export-preferences")
def update_export_section_preferences(
    payload: ExportSectionPreferencesRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "COORDINATOR", "HOD")),
):
    val_json = json.dumps(payload.model_dump())
    row = db.query(SystemSetting).filter(SystemSetting.key == "export_section_preferences").first()
    if not row:
        row = SystemSetting(
            key="export_section_preferences",
            value_json=val_json,
            description="Remembered checkbox toggles for Optional Timetable Export Sections below official Excel timetables.",
        )
        db.add(row)
    else:
        row.value_json = val_json
    db.add(
        AuditLog(
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="UPDATE_EXPORT_SECTION_PREFERENCES",
            entity_type="SystemSetting",
            entity_id="export_section_preferences",
            details_json=val_json,
        )
    )
    db.commit()
    return payload.model_dump()


@router.get("/audit")
def list_audit_logs(limit: int = 100, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    logs = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(limit).all()
    return {
        "logs": [
            {
                "id": l.id,
                "actor_username": l.actor_username,
                "actor_role": l.actor_role,
                "action": l.action,
                "entity_type": l.entity_type,
                "entity_id": l.entity_id,
                "details": json.loads(l.details_json or "{}"),
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ]
    }
