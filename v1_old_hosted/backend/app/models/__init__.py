"""Aggregate ORM model exports for metadata registration."""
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
from app.models.loadsheet import (
    DataCorrection,
    LoadSheetRow,
    LoadSheetUpload,
    TeachingRequirement,
)
from app.models.schedule import (
    ChangeRequest,
    FacultySubstitution,
    ScheduleCommandHistory,
    ScheduleVersion,
    ScheduledSession,
    UnscheduledRequirement,
)
from app.models.system import AuditLog, SystemSetting, User

__all__ = [
    "AcademicTerm",
    "Division",
    "Faculty",
    "FacultyAbsence",
    "FacultyCommitment",
    "FacultySubstitution",
    "PracticalGroup",
    "Room",
    "SpecialActivity",
    "Subject",
    "SubjectRoomPreference",
    "TimeSlot",
    "LoadSheetUpload",
    "LoadSheetRow",
    "DataCorrection",
    "TeachingRequirement",
    "ScheduleCommandHistory",
    "ScheduleVersion",
    "ScheduledSession",
    "UnscheduledRequirement",
    "ChangeRequest",
    "User",
    "AuditLog",
    "SystemSetting",
]
