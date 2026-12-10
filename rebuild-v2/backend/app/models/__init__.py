"""Aggregate ORM models for Alembic metadata discovery."""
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
from app.models.schedule import ScheduledSession, ScheduleVersion, UnscheduledLoad
from app.models.system import AuditLog, RevokedToken, User

__all__ = [
    "AcademicLoad",
    "AcademicTerm",
    "AuditLog",
    "BatchGroup",
    "Division",
    "Faculty",
    "FacultyCommitment",
    "RevokedToken",
    "Room",
    "ScheduleSetting",
    "ScheduleVersion",
    "ScheduledSession",
    "Subject",
    "UnscheduledLoad",
    "User",
]
