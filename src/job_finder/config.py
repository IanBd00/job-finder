"""Configurações globais e schemas Pydantic para arquivos YAML do job-finder."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_YEAR_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _validate_year_month(value: str, *, allow_present: bool = False) -> str:
    cleaned = value.strip()
    if allow_present and cleaned.lower() == "present":
        return "present"
    if not _YEAR_MONTH_RE.match(cleaned):
        expected = "YYYY-MM ou 'present'" if allow_present else "YYYY-MM"
        raise ValueError(f"Data inválida '{value}': esperado formato {expected}.")
    return cleaned


def default_browser_profile_dir() -> Path:
    """Resolve o diretório padrão do perfil persistente do Playwright por sistema operacional."""
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "job-finder" / "browser_profile"
    return Path.home() / ".local" / "share" / "job-finder" / "browser_profile"


# ------------------------------------------------------------------------------
# Schemas de private/master_profile.yaml (Fonte Única da Verdade)
# ------------------------------------------------------------------------------


class LocationInfo(BaseModel):
    city: str = Field(min_length=1)
    state: str = ""
    country: str = Field(min_length=1)


class CandidateLinks(BaseModel):
    linkedin: str | None = None
    github: str | None = None
    portfolio: str | None = None


class CandidateBasics(BaseModel):
    full_name: str = Field(min_length=1)
    headline: str = Field(min_length=1)
    email: str = Field(min_length=3)
    phone: str = ""
    location: LocationInfo
    links: CandidateLinks = Field(default_factory=CandidateLinks)


class LanguageSkill(BaseModel):
    name: str = Field(min_length=1)
    proficiency: str = Field(min_length=1)


class ExperienceEntry(BaseModel):
    company: str = Field(min_length=1)
    role: str = Field(min_length=1)
    location: str = ""
    start_date: str
    end_date: str = "present"
    technologies: list[str] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)

    @field_validator("start_date")
    @classmethod
    def _check_start_date(cls, value: str) -> str:
        return _validate_year_month(value, allow_present=False)

    @field_validator("end_date")
    @classmethod
    def _check_end_date(cls, value: str) -> str:
        return _validate_year_month(value, allow_present=True)

    @model_validator(mode="after")
    def _check_date_order(self) -> ExperienceEntry:
        if self.end_date != "present" and self.end_date < self.start_date:
            msg = (
                f"end_date ({self.end_date}) não pode ser anterior "
                f"a start_date ({self.start_date})."
            )
            raise ValueError(msg)
        return self


class ProjectEntry(BaseModel):
    name: str = Field(min_length=1)
    url: str | None = None
    description: str = Field(min_length=1)
    technologies: list[str] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)


class EducationEntry(BaseModel):
    institution: str = Field(min_length=1)
    degree: str = Field(min_length=1)
    start_date: str
    end_date: str = "present"

    @field_validator("start_date")
    @classmethod
    def _check_start_date(cls, value: str) -> str:
        return _validate_year_month(value, allow_present=False)

    @field_validator("end_date")
    @classmethod
    def _check_end_date(cls, value: str) -> str:
        return _validate_year_month(value, allow_present=True)


class CertificationEntry(BaseModel):
    name: str = Field(min_length=1)
    issuer: str = Field(min_length=1)
    date: str

    @field_validator("date")
    @classmethod
    def _check_date(cls, value: str) -> str:
        return _validate_year_month(value, allow_present=False)


class MasterProfile(BaseModel):
    """Perfil mestre do candidato — única fonte factual autorizada para o currículo."""

    basics: CandidateBasics
    summaries: dict[str, str] = Field(default_factory=dict)
    languages: list[LanguageSkill] = Field(default_factory=list)
    skills: dict[str, list[str]] = Field(default_factory=dict)
    experience: list[ExperienceEntry] = Field(default_factory=list)
    projects: list[ProjectEntry] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)
    certifications: list[CertificationEntry] = Field(default_factory=list)

    def all_known_technologies(self) -> set[str]:
        """Retorna todas as tecnologias do perfil mestre normalizadas em minúsculas."""
        techs: set[str] = set()
        for group in self.skills.values():
            techs.update(item.strip().lower() for item in group if item.strip())
        for exp in self.experience:
            techs.update(item.strip().lower() for item in exp.technologies if item.strip())
        for proj in self.projects:
            techs.update(item.strip().lower() for item in proj.technologies if item.strip())
        return techs


# ------------------------------------------------------------------------------
# Schemas de private/preferences.yaml
# ------------------------------------------------------------------------------


class SalaryExpectation(BaseModel):
    currency: str = "BRL"
    min_monthly: int = Field(ge=0)
    target_monthly: int = Field(ge=0)

    @model_validator(mode="after")
    def _check_salary_range(self) -> SalaryExpectation:
        if self.target_monthly < self.min_monthly:
            raise ValueError("target_monthly deve ser maior ou igual a min_monthly.")
        return self


class ScoringWeights(BaseModel):
    hard_skills: float = Field(default=0.45, ge=0.0, le=1.0)
    experience: float = Field(default=0.30, ge=0.0, le=1.0)
    domain: float = Field(default=0.15, ge=0.0, le=1.0)
    conditions: float = Field(default=0.10, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_sum(self) -> ScoringWeights:
        total = self.hard_skills + self.experience + self.domain + self.conditions
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"Soma dos pesos de scoring deve ser 1.0 (atual: {total:.4f}).")
        return self


class ScoringConfig(BaseModel):
    min_fit_score: int = Field(default=75, ge=0, le=100)
    weights: ScoringWeights = Field(default_factory=ScoringWeights)


class SafetyLimits(BaseModel):
    dry_run_default: bool = True
    max_applications_per_run: int = Field(default=5, ge=1, le=50)
    company_cooldown_days: int = Field(default=21, ge=0, le=365)


class FilterRules(BaseModel):
    company_blacklist: list[str] = Field(default_factory=list)
    required_keywords_any: list[str] = Field(default_factory=list)
    excluded_title_keywords: list[str] = Field(default_factory=list)


class PreferencesConfig(BaseModel):
    target_roles: list[str] = Field(min_length=1)
    seniority_levels: list[str] = Field(default_factory=list)
    work_modes: list[Literal["remote", "hybrid", "onsite"]] = Field(
        default_factory=lambda: ["remote", "hybrid"]
    )
    preferred_locations: list[str] = Field(default_factory=list)
    accepted_languages: list[str] = Field(default_factory=lambda: ["pt-BR", "en"])
    salary: SalaryExpectation
    scoring: ScoringConfig = Field(default_factory=ScoringConfig)
    safety_limits: SafetyLimits = Field(default_factory=SafetyLimits)
    filters: FilterRules = Field(default_factory=FilterRules)


# ------------------------------------------------------------------------------
# Schemas de private/portals.yaml
# ------------------------------------------------------------------------------


class PortalConfig(BaseModel):
    tier: Literal[1, 2, 3] = 1
    enabled: bool = False
    requires_auth: bool = False
    max_search_results: int = Field(default=20, ge=1, le=100)
    max_apply_per_run: int = Field(default=5, ge=1, le=25)
    min_delay_seconds: float = Field(default=3.0, ge=0.5)
    max_delay_seconds: float = Field(default=10.0, ge=0.5)

    @model_validator(mode="after")
    def _check_delays(self) -> PortalConfig:
        if self.max_delay_seconds < self.min_delay_seconds:
            raise ValueError("max_delay_seconds deve ser maior ou igual a min_delay_seconds.")
        return self


class PortalsConfig(BaseModel):
    portals: dict[str, PortalConfig] = Field(default_factory=dict)

    def enabled_portals(self) -> dict[str, PortalConfig]:
        return {name: cfg for name, cfg in self.portals.items() if cfg.enabled}


# ------------------------------------------------------------------------------
# Schemas de private/answers_bank.yaml
# ------------------------------------------------------------------------------


class StandardAnswers(BaseModel):
    work_authorization_br: bool = True
    requires_visa_sponsorship: bool = False
    willing_to_relocate: bool = False
    notice_period_days: int = Field(default=30, ge=0, le=180)
    english_level: str = "Intermediário"
    contract_types: list[str] = Field(default_factory=lambda: ["CLT", "PJ"])


class CustomQAItem(BaseModel):
    patterns: list[str] = Field(min_length=1)
    answer_pt: str = Field(min_length=1)
    answer_en: str = Field(min_length=1)


class AnswersBankConfig(BaseModel):
    standard: StandardAnswers = Field(default_factory=StandardAnswers)
    custom_qa: list[CustomQAItem] = Field(default_factory=list)


# ------------------------------------------------------------------------------
# Settings de ambiente (.env) — focado em SMTP e caminhos locais
# ------------------------------------------------------------------------------


class AppSettings(BaseSettings):
    """Configurações carregadas de variáveis de ambiente / .env (sem exigir API de LLM)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    smtp_host: str | None = Field(default=None, alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT", ge=1, le=65535)
    smtp_user: str | None = Field(default=None, alias="SMTP_USER")
    smtp_password: SecretStr | None = Field(default=None, alias="SMTP_PASSWORD")
    smtp_use_tls: bool = Field(default=True, alias="SMTP_USE_TLS")
    email_from: str | None = Field(default=None, alias="EMAIL_FROM")
    email_to: str | None = Field(default=None, alias="EMAIL_TO")

    private_dir: Path = Field(default=Path("private"), alias="JOB_FINDER_PRIVATE_DIR")
    data_dir: Path = Field(default=Path("data"), alias="JOB_FINDER_DATA_DIR")
    browser_profile_dir: Path | None = Field(default=None, alias="JOB_FINDER_BROWSER_PROFILE_DIR")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "job_finder.db"

    @property
    def resolved_browser_profile_dir(self) -> Path:
        return self.browser_profile_dir or default_browser_profile_dir()

    @property
    def is_smtp_configured(self) -> bool:
        password_set = self.smtp_password is not None and bool(
            self.smtp_password.get_secret_value().strip()
        )
        return bool(
            self.smtp_host
            and self.smtp_user
            and password_set
            and self.email_from
            and self.email_to
        )


# ------------------------------------------------------------------------------
# Loaders seguros de YAML
# ------------------------------------------------------------------------------


def _load_yaml_file(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"Arquivo de configuração não encontrado: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"O arquivo YAML {path} deve conter um mapeamento raiz (objeto).")
    return raw


def load_master_profile(path: Path) -> MasterProfile:
    return MasterProfile.model_validate(_load_yaml_file(path))


def load_preferences(path: Path) -> PreferencesConfig:
    return PreferencesConfig.model_validate(_load_yaml_file(path))


def load_portals_config(path: Path) -> PortalsConfig:
    return PortalsConfig.model_validate(_load_yaml_file(path))


def load_answers_bank(path: Path) -> AnswersBankConfig:
    return AnswersBankConfig.model_validate(_load_yaml_file(path))
