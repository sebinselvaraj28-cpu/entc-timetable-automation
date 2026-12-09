"""Decoupled OR-Tools CP-SAT timetable scheduling and validation engine."""
from app.engine.contracts import (
    CrossCheckReport,
    OccupancyMetricsSummary,
    SolverConfig,
    SolverInput,
    SolverOutput,
)
from app.engine.solver import solve_timetable
from app.engine.validator import compute_occupancy_metrics, validate_schedule

__all__ = [
    "CrossCheckReport",
    "OccupancyMetricsSummary",
    "SolverConfig",
    "SolverInput",
    "SolverOutput",
    "solve_timetable",
    "validate_schedule",
    "compute_occupancy_metrics",
]
