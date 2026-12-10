"""Academic setup routes: Terms, Divisions, Batches, Rooms, Faculty, Subjects, Loads, and Settings."""
from __future__ import annotations

import json
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.models.academic import (
    AcademicLoad,
    AcademicTerm,
    BatchGroup,
    Division,
    Faculty,
    FacultyCommitment,
    Room,
    ScheduleSetting,
    Subject,
)
from app.models.schedule import ScheduledSession, ScheduleVersion
from app.models.system import User
from app.schemas.setup import (
    AcademicLoadCreate,
    AcademicLoadOut,
    AcademicLoadUpdate,
    BatchGroupCreate,
    BatchGroupOut,
    DivisionCreate,
    DivisionOut,
    FacultyCommitmentIn,
    FacultyCreate,
    FacultyOut,
    FacultyUpdate,
    LoadVerificationRow,
    LoadVerificationSummary,
    RoomCreate,
    RoomOut,
    RoomUpdate,
    ScheduleSettingsPayload,
    SubjectCreate,
    SubjectOut,
    SubjectUpdate,
    TermCreate,
    TermOut,
)
from app.services.seed_service import DEFAULT_SCHEDULE_CONFIG

router = APIRouter(prefix="/setup", tags=["setup"])


@router.get("/terms", response_model=list[TermOut])
def list_terms(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[TermOut]:
    rows = db.query(AcademicTerm).order_by(AcademicTerm.id).all()
    return [TermOut(id=r.id, name=r.name, is_active=r.is_active) for r in rows]


@router.post("/terms", response_model=TermOut, status_code=status.HTTP_201_CREATED)
def create_term(
    payload: TermCreate,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> TermOut:
    if payload.is_active:
        db.query(AcademicTerm).update({"is_active": False})
    term = AcademicTerm(name=payload.name.strip(), is_active=payload.is_active)
    db.add(term)
    db.commit()
    db.refresh(term)
    return TermOut(id=term.id, name=term.name, is_active=term.is_active)


@router.get("/divisions", response_model=list[DivisionOut])
def list_divisions(
    term_id: int | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DivisionOut]:
    q = db.query(Division)
    if term_id is not None:
        q = q.filter(Division.term_id == term_id)
    rooms = {r.id: r.code for r in db.query(Room).all()}
    return [
        DivisionOut(
            id=d.id,
            term_id=d.term_id,
            name=d.name,
            year_level=d.year_level,
            home_room_id=d.home_room_id,
            home_room_code=rooms.get(d.home_room_id, "") if d.home_room_id else "",
        )
        for d in q.order_by(Division.id).all()
    ]


@router.post("/divisions", response_model=DivisionOut, status_code=status.HTTP_201_CREATED)
def create_division(
    payload: DivisionCreate,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> DivisionOut:
    div = Division(
        term_id=payload.term_id,
        name=payload.name.strip(),
        year_level=payload.year_level.strip(),
        home_room_id=payload.home_room_id,
    )
    db.add(div)
    db.commit()
    db.refresh(div)
    room = db.query(Room).filter(Room.id == div.home_room_id).first() if div.home_room_id else None
    return DivisionOut(
        id=div.id,
        term_id=div.term_id,
        name=div.name,
        year_level=div.year_level,
        home_room_id=div.home_room_id,
        home_room_code=room.code if room else "",
    )


@router.get("/batches", response_model=list[BatchGroupOut])
def list_batches(
    division_id: int | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BatchGroupOut]:
    divs = {d.id: d.name for d in db.query(Division).all()}
    q = db.query(BatchGroup)
    if division_id is not None:
        q = q.filter(BatchGroup.division_id == division_id)
    return [
        BatchGroupOut(
            id=b.id,
            division_id=b.division_id,
            division_name=divs.get(b.division_id, ""),
            name=b.name,
            group_type=b.group_type,
        )
        for b in q.order_by(BatchGroup.division_id, BatchGroup.id).all()
    ]


@router.post("/batches", response_model=BatchGroupOut, status_code=status.HTTP_201_CREATED)
def create_batch(
    payload: BatchGroupCreate,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> BatchGroupOut:
    div = db.query(Division).filter(Division.id == payload.division_id).first()
    if not div:
        raise HTTPException(status_code=404, detail="Division not found")
    batch = BatchGroup(division_id=payload.division_id, name=payload.name.strip(), group_type=payload.group_type)
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return BatchGroupOut(
        id=batch.id,
        division_id=batch.division_id,
        division_name=div.name,
        name=batch.name,
        group_type=batch.group_type,
    )


@router.get("/rooms", response_model=list[RoomOut])
def list_rooms(
    room_type: str | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RoomOut]:
    q = db.query(Room)
    if room_type:
        q = q.filter(Room.room_type == room_type)
    return [
        RoomOut(id=r.id, code=r.code, name=r.name, room_type=r.room_type, active=r.active, notes=r.notes)
        for r in q.order_by(Room.room_type, Room.code).all()
    ]


@router.post("/rooms", response_model=RoomOut, status_code=status.HTTP_201_CREATED)
def create_room(
    payload: RoomCreate,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> RoomOut:
    if db.query(Room).filter(Room.code == payload.code.strip()).first():
        raise HTTPException(status_code=409, detail="Room code already exists")
    room = Room(
        code=payload.code.strip(),
        name=payload.name.strip(),
        room_type=payload.room_type,
        active=payload.active,
        notes=payload.notes.strip(),
    )
    db.add(room)
    db.commit()
    db.refresh(room)
    return RoomOut(id=room.id, code=room.code, name=room.name, room_type=room.room_type, active=room.active, notes=room.notes)


@router.patch("/rooms/{room_id}", response_model=RoomOut)
def update_room(
    room_id: int,
    payload: RoomUpdate,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> RoomOut:
    room = db.query(Room).filter(Room.id == room_id).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(room, field, val)
    db.commit()
    db.refresh(room)
    return RoomOut(id=room.id, code=room.code, name=room.name, room_type=room.room_type, active=room.active, notes=room.notes)


@router.get("/faculty", response_model=list[FacultyOut])
def list_faculty(
    include_external: bool = Query(default=True),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FacultyOut]:
    q = db.query(Faculty)
    if not include_external:
        q = q.filter(Faculty.is_external.is_(False))
    facs = q.order_by(Faculty.is_external, Faculty.code).all()

    # Aggregate assigned workload from active academic loads
    loads = db.query(AcademicLoad).filter(AcademicLoad.active.is_(True)).all()
    subjs = {s.id: s.short_name for s in db.query(Subject).all()}
    divs = {d.id: d.name for d in db.query(Division).all()}

    hours_by_fac: dict[int, int] = defaultdict(int)
    subjs_by_fac: dict[int, set[str]] = defaultdict(set)
    divs_by_fac: dict[int, set[str]] = defaultdict(set)
    for ld in loads:
        if ld.faculty_id is None:
            continue
        hours_by_fac[ld.faculty_id] += ld.weekly_hours
        if ld.subject_id in subjs:
            subjs_by_fac[ld.faculty_id].add(subjs[ld.subject_id])
        if ld.division_id in divs:
            divs_by_fac[ld.faculty_id].add(divs[ld.division_id])

    return [
        FacultyOut(
            id=f.id,
            code=f.code,
            full_name=f.full_name,
            color_hex=f.color_hex,
            max_weekly_hours=f.max_weekly_hours,
            max_daily_hours=f.max_daily_hours,
            max_consecutive_hours=f.max_consecutive_hours,
            is_external=f.is_external,
            active=f.active,
            assigned_weekly_hours=0 if f.is_external else hours_by_fac[f.id],
            assigned_subjects=sorted(subjs_by_fac[f.id]),
            assigned_classes=sorted(divs_by_fac[f.id]),
        )
        for f in facs
    ]


@router.post("/faculty", response_model=FacultyOut, status_code=status.HTTP_201_CREATED)
def create_faculty(
    payload: FacultyCreate,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> FacultyOut:
    code = payload.code.strip().upper()
    if db.query(Faculty).filter(Faculty.code == code).first():
        raise HTTPException(status_code=409, detail="Faculty code already exists")
    is_ext = payload.is_external or code == "NONE"
    fac = Faculty(
        code=code,
        full_name=payload.full_name.strip(),
        color_hex=payload.color_hex,
        max_weekly_hours=None if is_ext else payload.max_weekly_hours,
        max_daily_hours=None if is_ext else payload.max_daily_hours,
        max_consecutive_hours=None if is_ext else payload.max_consecutive_hours,
        is_external=is_ext,
        active=payload.active,
    )
    db.add(fac)
    db.commit()
    db.refresh(fac)
    return FacultyOut(
        id=fac.id,
        code=fac.code,
        full_name=fac.full_name,
        color_hex=fac.color_hex,
        max_weekly_hours=fac.max_weekly_hours,
        max_daily_hours=fac.max_daily_hours,
        max_consecutive_hours=fac.max_consecutive_hours,
        is_external=fac.is_external,
        active=fac.active,
    )


@router.patch("/faculty/{faculty_id}", response_model=FacultyOut)
def update_faculty(
    faculty_id: int,
    payload: FacultyUpdate,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> FacultyOut:
    fac = db.query(Faculty).filter(Faculty.id == faculty_id).first()
    if not fac:
        raise HTTPException(status_code=404, detail="Faculty not found")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(fac, field, val)
    db.commit()
    db.refresh(fac)
    return FacultyOut(
        id=fac.id,
        code=fac.code,
        full_name=fac.full_name,
        color_hex=fac.color_hex,
        max_weekly_hours=fac.max_weekly_hours,
        max_daily_hours=fac.max_daily_hours,
        max_consecutive_hours=fac.max_consecutive_hours,
        is_external=fac.is_external,
        active=fac.active,
    )


@router.post("/faculty/{faculty_id}/commitments", status_code=status.HTTP_201_CREATED)
def add_faculty_commitment(
    faculty_id: int,
    payload: FacultyCommitmentIn,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> dict:
    fac = db.query(Faculty).filter(Faculty.id == faculty_id).first()
    if not fac:
        raise HTTPException(status_code=404, detail="Faculty not found")
    if fac.is_external:
        raise HTTPException(status_code=400, detail="External NONE faculty cannot hold departmental availability constraints")
    c = FacultyCommitment(faculty_id=faculty_id, **payload.model_dump())
    db.add(c)
    db.commit()
    db.refresh(c)
    return {"id": c.id, "faculty_id": faculty_id, "commitment_type": c.commitment_type}


@router.get("/subjects", response_model=list[SubjectOut])
def list_subjects(
    include_archived: bool = False,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SubjectOut]:
    q = db.query(Subject)
    if not include_archived:
        q = q.filter(Subject.is_archived.is_(False))
    return [
        SubjectOut(
            id=s.id,
            code=s.code,
            name=s.name,
            short_name=s.short_name,
            subject_kind=s.subject_kind,
            is_compulsory=s.is_compulsory,
            is_archived=s.is_archived,
            batch_scheduling_mode=s.batch_scheduling_mode,
        )
        for s in q.order_by(Subject.code).all()
    ]


@router.post("/subjects", response_model=SubjectOut, status_code=status.HTTP_201_CREATED)
def create_subject(
    payload: SubjectCreate,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> SubjectOut:
    code = payload.code.strip()
    if db.query(Subject).filter(Subject.code == code).first():
        raise HTTPException(status_code=409, detail="Subject code already exists")
    subj = Subject(
        code=code,
        name=payload.name.strip(),
        short_name=payload.short_name.strip(),
        subject_kind=payload.subject_kind,
        is_compulsory=payload.is_compulsory,
        batch_scheduling_mode=payload.batch_scheduling_mode,
    )
    db.add(subj)
    db.commit()
    db.refresh(subj)
    return SubjectOut(
        id=subj.id,
        code=subj.code,
        name=subj.name,
        short_name=subj.short_name,
        subject_kind=subj.subject_kind,
        is_compulsory=subj.is_compulsory,
        is_archived=subj.is_archived,
        batch_scheduling_mode=subj.batch_scheduling_mode,
    )


@router.patch("/subjects/{subject_id}", response_model=SubjectOut)
def update_subject(
    subject_id: int,
    payload: SubjectUpdate,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> SubjectOut:
    subj = db.query(Subject).filter(Subject.id == subject_id).first()
    if not subj:
        raise HTTPException(status_code=404, detail="Subject not found")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(subj, field, val)
    db.commit()
    db.refresh(subj)
    return SubjectOut(
        id=subj.id,
        code=subj.code,
        name=subj.name,
        short_name=subj.short_name,
        subject_kind=subj.subject_kind,
        is_compulsory=subj.is_compulsory,
        is_archived=subj.is_archived,
        batch_scheduling_mode=subj.batch_scheduling_mode,
    )


@router.get("/loads", response_model=list[AcademicLoadOut])
def list_loads(
    term_id: int | None = None,
    division_id: int | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AcademicLoadOut]:
    q = db.query(AcademicLoad)
    if term_id is not None:
        q = q.filter(AcademicLoad.term_id == term_id)
    if division_id is not None:
        q = q.filter(AcademicLoad.division_id == division_id)
    rows = q.order_by(AcademicLoad.division_id, AcademicLoad.id).all()

    divs = {d.id: d for d in db.query(Division).all()}
    subjs = {s.id: s for s in db.query(Subject).all()}
    facs = {f.id: f for f in db.query(Faculty).all()}
    batches = {b.id: b.name for b in db.query(BatchGroup).all()}

    out: list[AcademicLoadOut] = []
    for ld in rows:
        div = divs.get(ld.division_id)
        subj = subjs.get(ld.subject_id)
        fac = facs.get(ld.faculty_id) if ld.faculty_id else None
        try:
            gids = json.loads(ld.group_ids_json or "[]")
        except ValueError:
            gids = []
        out.append(
            AcademicLoadOut(
                id=ld.id,
                term_id=ld.term_id,
                division_id=ld.division_id,
                division_name=div.name if div else "",
                subject_id=ld.subject_id,
                subject_code=subj.code if subj else "",
                subject_name=subj.name if subj else "",
                subject_short_name=subj.short_name if subj else "",
                faculty_id=ld.faculty_id,
                faculty_code=fac.code if fac else "NONE",
                session_type=ld.session_type,
                weekly_hours=ld.weekly_hours,
                block_size=ld.block_size,
                group_ids=gids,
                group_names=[batches[gid] for gid in gids if gid in batches],
                preferred_room_id=ld.preferred_room_id,
                is_mandatory=ld.is_mandatory,
                active=ld.active,
                notes=ld.notes,
            )
        )
    return out


@router.post("/loads", response_model=AcademicLoadOut, status_code=status.HTTP_201_CREATED)
def create_load(
    payload: AcademicLoadCreate,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> AcademicLoadOut:
    ld = AcademicLoad(
        term_id=payload.term_id,
        division_id=payload.division_id,
        subject_id=payload.subject_id,
        faculty_id=payload.faculty_id,
        session_type=payload.session_type,
        weekly_hours=payload.weekly_hours,
        block_size=payload.block_size,
        group_ids_json=json.dumps(payload.group_ids),
        preferred_room_id=payload.preferred_room_id,
        is_mandatory=payload.is_mandatory,
        notes=payload.notes,
    )
    db.add(ld)
    db.commit()
    db.refresh(ld)
    return list_loads(term_id=ld.term_id, division_id=ld.division_id, db=db)[-1]


@router.patch("/loads/{load_id}", response_model=AcademicLoadOut)
def update_load(
    load_id: int,
    payload: AcademicLoadUpdate,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> AcademicLoadOut:
    ld = db.query(AcademicLoad).filter(AcademicLoad.id == load_id).first()
    if not ld:
        raise HTTPException(status_code=404, detail="Academic load not found")
    data = payload.model_dump(exclude_unset=True)
    if "group_ids" in data:
        ld.group_ids_json = json.dumps(data.pop("group_ids") or [])
    for k, v in data.items():
        setattr(ld, k, v)
    db.commit()
    items = list_loads(term_id=ld.term_id, division_id=ld.division_id, db=db)
    for item in items:
        if item.id == load_id:
            return item
    raise HTTPException(status_code=404, detail="Academic load not found")


@router.get("/loads/verify", response_model=LoadVerificationSummary)
def verify_academic_loads(
    term_id: int,
    version_id: int | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LoadVerificationSummary:
    loads = db.query(AcademicLoad).filter(AcademicLoad.term_id == term_id, AcademicLoad.active.is_(True)).all()
    divs = {d.id: d.name for d in db.query(Division).all()}
    subjs = {s.id: s.short_name for s in db.query(Subject).all()}
    facs = {f.id: f.code for f in db.query(Faculty).all()}

    if version_id is None:
        latest = db.query(ScheduleVersion).filter(ScheduleVersion.term_id == term_id).order_by(ScheduleVersion.id.desc()).first()
        version_id = latest.id if latest else None

    sched_hours: dict[tuple[int, int, str], int] = defaultdict(int)
    if version_id is not None:
        for s in db.query(ScheduledSession).filter(ScheduledSession.version_id == version_id).all():
            if s.subject_id is not None:
                # Batch practicals: count per unique (division, subject, session_type, group_id) without double counting across batches
                sched_hours[(s.division_id, s.subject_id, s.session_type)] += s.duration_periods

    rows: list[LoadVerificationRow] = []
    total_req = 0
    total_sched = 0
    missing_cnt = 0
    for ld in loads:
        try:
            gids = json.loads(ld.group_ids_json or "[]")
        except ValueError:
            gids = []
        req_hrs = ld.weekly_hours * max(1, len(gids)) if ld.session_type in ("PRACTICAL", "TUTORIAL") and gids else ld.weekly_hours
        sch_hrs = sched_hours.get((ld.division_id, ld.subject_id, ld.session_type), 0)
        diff = sch_hrs - req_hrs
        st = "MATCH" if diff == 0 else ("MISSING" if diff < 0 else "EXCESS")
        if st == "MISSING":
            missing_cnt += 1
        total_req += req_hrs
        total_sched += sch_hrs
        rows.append(
            LoadVerificationRow(
                load_id=ld.id,
                division_name=divs.get(ld.division_id, ""),
                subject_short_name=subjs.get(ld.subject_id, ""),
                session_type=ld.session_type,
                faculty_code=facs.get(ld.faculty_id, "NONE") if ld.faculty_id else "NONE",
                required_hours=req_hrs,
                scheduled_hours=sch_hrs,
                difference_hours=diff,
                status=st,
            )
        )

    return LoadVerificationSummary(
        version_id=version_id,
        total_required_hours=total_req,
        total_scheduled_hours=total_sched,
        missing_count=missing_cnt,
        rows=rows,
    )


@router.get("/settings", response_model=ScheduleSettingsPayload)
def get_schedule_settings(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScheduleSettingsPayload:
    row = db.query(ScheduleSetting).filter(ScheduleSetting.key == "schedule_config").first()
    data = json.loads(row.value_json) if row else DEFAULT_SCHEDULE_CONFIG
    return ScheduleSettingsPayload(**data)


@router.put("/settings", response_model=ScheduleSettingsPayload)
def update_schedule_settings(
    payload: ScheduleSettingsPayload,
    _: User = Depends(require_roles("ADMIN", "COORDINATOR")),
    db: Session = Depends(get_db),
) -> ScheduleSettingsPayload:
    row = db.query(ScheduleSetting).filter(ScheduleSetting.key == "schedule_config").first()
    serialized = payload.model_dump_json()
    if row:
        row.value_json = serialized
    else:
        db.add(ScheduleSetting(key="schedule_config", value_json=serialized, description="Schedule configuration"))
    db.commit()
    return payload
