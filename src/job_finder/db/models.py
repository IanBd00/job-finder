"""Modelos de domínio Pydantic e normalização de chaves de deduplicação."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


def utc_now() -> datetime:
    return datetime.now(UTC)


def slugify(value: str) -> str:
    """Normaliza strings para comparação cross-portal (sem acentos nem pontuação)."""
    normalized = unicodedata.normalize("NFKD", value)
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii").lower()
    collapsed = re.sub(r"[^a-z0-9]+", "-", ascii_only).strip("-")
    return collapsed or "unknown"


def _location_bucket(location: str) -> str:
    slug = slugify(location)
    if any(token in slug for token in ("remoto", "remote", "home-office", "anywhere")):
        return "remote"
    return slug


def compute_job_key(company: str, title: str, location: str = "") -> str:
    """Gera chave determinística cross-portal: company_slug::role_slug::location_bucket."""
    return f"{slugify(company)}::{slugify(title)}::{_location_bucket(location)}"


class ApplicationStatus(StrEnum):
    DISCOVERED = "discovered"
    QUARANTINED = "quarantined"
    SKIPPED_FILTER = "skipped_filter"
    LOW_FIT = "low_fit"
    CV_READY = "cv_ready"
    DRY_RUN = "dry_run"
    APPLIED = "applied"
    NEEDS_HUMAN_ACTION = "needs_human"
    FAILED = "failed"


class GuardVerdict(StrEnum):
    PENDING = "pending"
    CLEAN = "clean"
    FLAGGED = "flagged"
    EMPTY = "empty"


class WorkMode(StrEnum):
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"
    UNKNOWN = "unknown"


class FitDecision(StrEnum):
    STRONG_FIT = "strong_fit"
    MODERATE_FIT = "moderate_fit"
    WEAK_FIT = "weak_fit"
    REJECT = "reject"


class JobPosting(BaseModel):
    """Representa uma vaga descoberta e persistida no SQLite."""

    id: int | None = None
    job_key: str = ""
    portal: str = Field(min_length=1)
    portal_job_id: str = Field(min_length=1)
    url: str = Field(min_length=1)
    apply_url: str | None = None
    company: str = Field(min_length=1)
    title: str = Field(min_length=1)
    location: str = ""
    work_mode: WorkMode = WorkMode.UNKNOWN
    language: str = "pt-BR"
    raw_description: str = ""
    sanitized_description: str | None = None
    guard_verdict: GuardVerdict = GuardVerdict.PENDING
    discovered_at: datetime = Field(default_factory=utc_now)
    status: ApplicationStatus = ApplicationStatus.DISCOVERED

    @model_validator(mode="after")
    def _populate_job_key(self) -> JobPosting:
        if not self.job_key:
            self.job_key = compute_job_key(self.company, self.title, self.location)
        return self


class FitEvaluation(BaseModel):
    """Resultado estruturado da avaliação de aderência (Fit Score 0–100)."""

    id: int | None = None
    job_id: int
    score_total: int = Field(ge=0, le=100)
    score_skills: int = Field(ge=0, le=100)
    score_experience: int = Field(ge=0, le=100)
    score_domain: int = Field(ge=0, le=100)
    score_conditions: int = Field(default=100, ge=0, le=100)
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    rationale: str = Field(min_length=1)
    decision: FitDecision
    evaluated_at: datetime = Field(default_factory=utc_now)


class ApplicationRecord(BaseModel):
    """Registro de tentativa ou conclusão de candidatura para uma vaga."""

    id: int | None = None
    job_id: int
    status: ApplicationStatus
    tailored_cv_path: str | None = None
    answers: dict[str, str] = Field(default_factory=dict)
    block_reason: str | None = None
    screenshot_path: str | None = None
    applied_at: datetime = Field(default_factory=utc_now)
    notes: str = ""


class CompanyCooldown(BaseModel):
    """Controle de intervalo mínimo entre candidaturas para a mesma empresa."""

    company_slug: str = Field(min_length=1)
    last_applied_at: datetime
    applications_count_30d: int = Field(default=1, ge=0)


class RunLog(BaseModel):
    """Metadados de auditoria de cada execução semanal ou manual."""

    run_id: str = Field(min_length=1)
    started_at: datetime = Field(default_factory=utc_now)
    finished_at: datetime | None = None
    trigger_source: str = "manual"
    jobs_found: int = Field(default=0, ge=0)
    jobs_applied: int = Field(default=0, ge=0)
    jobs_blocked: int = Field(default=0, ge=0)
    llm_tokens_used: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)
