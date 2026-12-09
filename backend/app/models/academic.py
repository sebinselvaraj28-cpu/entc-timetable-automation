"""Academic structure, rooms, subjects, faculty, and time-slot ORM models."""
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AcademicTerm(Base):
    __tablename__ = "academic_terms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    academic_year: Mapped[str] = mapped_column(String(40), nullable=False)
    semester_type: Mapped[str] = mapped_column(String(20), nullable=False, default="EVEN")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Room(Base):
    __tablename__ = "rooms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    room_type: Mapped[str] = mapped_column(String(20), nullable=False)  # CLASSROOM | LAB
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    floor: Mapped[str | None] = mapped_column(String(20), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Division(Base):
    __tablename__ = "divisions"
    __table_args__ = (UniqueConstraint("term_id", "name", name="uq_division_term_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(20), nullable=False)  # SE-A, SE-B, TE-A, TE-B, BE
    year_level: Mapped[str] = mapped_column(String(10), nullable=False)  # SE, TE, BE
    student_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    home_classroom_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id"), nullable=True)
    is_combined: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    home_classroom: Mapped[Room | None] = relationship("Room")


class Subject(Base):
    __tablename__ = "subjects"
    __table_args__ = (UniqueConstraint("term_id", "code", name="uq_subject_term_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    short_name: Mapped[str] = mapped_column(String(40), nullable=False)
    year_level: Mapped[str] = mapped_column(String(10), nullable=False)  # SE, TE, BE, COMP
    category: Mapped[str] = mapped_column(String(30), nullable=False, default="COMPULSORY")
    syllabus_th_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    syllabus_pr_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    syllabus_tut_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    subject_kind: Mapped[str] = mapped_column(String(30), nullable=False, default="REGULAR")
    is_compulsory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    preferred_periods_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    division_scope_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    batch_scheduling_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="COORDINATED")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class PracticalGroup(Base):
    __tablename__ = "practical_groups"
    __table_args__ = (UniqueConstraint("term_id", "name", name="uq_group_term_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    division_id: Mapped[int] = mapped_column(ForeignKey("divisions.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(30), nullable=False)
    group_type: Mapped[str] = mapped_column(String(30), nullable=False)  # FIXED_BATCH | OPERATIONAL_GROUP
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id"), nullable=True)
    student_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_provisional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    division: Mapped[Division] = relationship("Division")
    subject: Mapped[Subject | None] = relationship("Subject")


class Faculty(Base):
    __tablename__ = "faculty"
    __table_args__ = (UniqueConstraint("term_id", "code", name="uq_faculty_term_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    sr_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    designation: Mapped[str | None] = mapped_column(String(80), nullable=True)
    max_weekly_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    project_seminar_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reported_teaching_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reported_total_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    email: Mapped[str | None] = mapped_column(String(120), nullable=True)
    color_hex: Mapped[str | None] = mapped_column(String(20), nullable=True)
    max_daily_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_consecutive_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class FacultyAbsence(Base):
    __tablename__ = "faculty_absences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    faculty_id: Mapped[int] = mapped_column(ForeignKey("faculty.id", ondelete="CASCADE"), nullable=False)
    absence_type: Mapped[str] = mapped_column(String(30), nullable=False)  # ABSENT_DAY | ABSENT_SLOTS | ABSENT_RANGE
    day_of_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    period_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    start_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    end_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    faculty: Mapped[Faculty] = relationship("Faculty")


class FacultyCommitment(Base):
    __tablename__ = "faculty_commitments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    faculty_id: Mapped[int] = mapped_column(ForeignKey("faculty.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    commitment_type: Mapped[str] = mapped_column(String(30), nullable=False)  # BLOCKED_SLOT | EXTERNAL_HOURS | UNAVAILABLE_DAY
    day_of_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    period_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    weekly_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")

    faculty: Mapped[Faculty] = relationship("Faculty")


class SubjectRoomPreference(Base):
    __tablename__ = "subject_room_preferences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=True)
    subject_keyword: Mapped[str] = mapped_column(String(120), nullable=False)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    priority_rank: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source: Mapped[str] = mapped_column(String(30), nullable=False, default="HISTORICAL")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")

    subject: Mapped[Subject | None] = relationship("Subject")
    room: Mapped[Room] = relationship("Room")


class TimeSlot(Base):
    __tablename__ = "time_slots"
    __table_args__ = (UniqueConstraint("term_id", "day_of_week", "period_no", name="uq_timeslot_term_day_period"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)  # 0=Mon..4=Fri
    day_name: Mapped[str] = mapped_column(String(10), nullable=False)
    period_no: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..7
    start_time: Mapped[str] = mapped_column(String(10), nullable=False)
    end_time: Mapped[str] = mapped_column(String(10), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    slot_category: Mapped[str] = mapped_column(String(20), nullable=False)  # REGULAR | P7_SPECIAL
    can_start_2hr_lab: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_schedulable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SpecialActivity(Base):
    __tablename__ = "special_activities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    division_id: Mapped[int | None] = mapped_column(ForeignKey("divisions.id", ondelete="CASCADE"), nullable=True)
    time_slot_id: Mapped[int] = mapped_column(ForeignKey("time_slots.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True)
    faculty_id: Mapped[int | None] = mapped_column(ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True)
    practical_group_id: Mapped[int | None] = mapped_column(
        ForeignKey("practical_groups.id", ondelete="SET NULL"), nullable=True
    )
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    custom_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    editable_in_settings: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")

    division: Mapped[Division | None] = relationship("Division")
    time_slot: Mapped[TimeSlot] = relationship("TimeSlot")
    subject: Mapped[Subject | None] = relationship("Subject")
    faculty: Mapped[Faculty | None] = relationship("Faculty")
    practical_group: Mapped[PracticalGroup | None] = relationship("PracticalGroup")
    room: Mapped[Room | None] = relationship("Room")
