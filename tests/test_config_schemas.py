"""Testes dos schemas Pydantic, templates config/*.example.yaml e AppSettings."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from job_finder.config import (
    AppSettings,
    ExperienceEntry,
    PortalConfig,
    SalaryExpectation,
    ScoringWeights,
    load_answers_bank,
    load_master_profile,
    load_portals_config,
    load_preferences,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = REPO_ROOT / "config"


def test_example_templates_are_valid() -> None:
    profile = load_master_profile(CONFIG_DIR / "master_profile.example.yaml")
    preferences = load_preferences(CONFIG_DIR / "preferences.example.yaml")
    portals = load_portals_config(CONFIG_DIR / "portals.example.yaml")
    answers = load_answers_bank(CONFIG_DIR / "answers_bank.example.yaml")

    assert profile.basics.full_name == "Pessoa Exemplo"
    assert "python" in profile.all_known_technologies()
    assert preferences.scoring.min_fit_score == 75
    assert preferences.safety_limits.dry_run_default is True
    assert "greenhouse" in portals.enabled_portals()
    assert "gupy" in portals.portals
    assert answers.standard.work_authorization_br is True
    assert len(answers.custom_qa) >= 1


def test_experience_rejects_invalid_dates_and_order() -> None:
    with pytest.raises(ValidationError):
        ExperienceEntry(
            company="Empresa",
            role="Dev",
            start_date="2024/01",
            end_date="present",
        )

    with pytest.raises(ValidationError):
        ExperienceEntry(
            company="Empresa",
            role="Dev",
            start_date="2024-05",
            end_date="2023-12",
        )


def test_scoring_weights_must_sum_to_one() -> None:
    with pytest.raises(ValidationError):
        ScoringWeights(hard_skills=0.5, experience=0.5, domain=0.2, conditions=0.1)


def test_salary_target_must_be_ge_min() -> None:
    with pytest.raises(ValidationError):
        SalaryExpectation(currency="BRL", min_monthly=8000, target_monthly=6000)


def test_portal_max_delay_must_be_ge_min_delay() -> None:
    with pytest.raises(ValidationError):
        PortalConfig(min_delay_seconds=10.0, max_delay_seconds=5.0)


def test_app_settings_requires_no_external_llm_key(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "EMAIL_FROM", "EMAIL_TO"):
        monkeypatch.delenv(var, raising=False)

    settings = AppSettings(_env_file=None)
    assert settings.is_smtp_configured is False
    assert settings.db_path == Path("data") / "job_finder.db"


def test_app_settings_detects_complete_smtp_config() -> None:
    settings = AppSettings(
        _env_file=None,
        SMTP_HOST="smtp.gmail.com",
        SMTP_PORT=587,
        SMTP_USER="user@example.com",
        SMTP_PASSWORD="app-password-secret",
        EMAIL_FROM="user@example.com",
        EMAIL_TO="user@example.com",
    )
    assert settings.is_smtp_configured is True
    assert "app-password-secret" not in repr(settings)
