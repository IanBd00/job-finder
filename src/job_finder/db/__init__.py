"""Camada de persistência SQLite e modelos de domínio do job-finder."""

from job_finder.db.models import (
    ApplicationRecord,
    ApplicationStatus,
    CompanyCooldown,
    FitDecision,
    FitEvaluation,
    GuardVerdict,
    JobPosting,
    RunLog,
    WorkMode,
    compute_job_key,
    slugify,
)
from job_finder.db.repository import JobRepository

__all__ = [
    "ApplicationRecord",
    "ApplicationStatus",
    "CompanyCooldown",
    "FitDecision",
    "FitEvaluation",
    "GuardVerdict",
    "JobPosting",
    "JobRepository",
    "RunLog",
    "WorkMode",
    "compute_job_key",
    "slugify",
]
