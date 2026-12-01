"""Testes de deduplicação cross-portal, persistência SQLite e cooldown por empresa."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from job_finder.db import (
    ApplicationRecord,
    ApplicationStatus,
    FitDecision,
    FitEvaluation,
    GuardVerdict,
    JobPosting,
    JobRepository,
    WorkMode,
    compute_job_key,
)


def test_compute_job_key_normalizes_accents_and_remote_variants() -> None:
    k1 = compute_job_key("Açaí Tech Ltda", "Engenheiro de Software Pleno", "Remoto - Brasil")
    k2 = compute_job_key("acai   tech ltda!", "engenheiro de software pleno", "Home Office")
    assert k1 == k2 == "acai-tech-ltda::engenheiro-de-software-pleno::remote"


def test_cross_portal_deduplication_prevents_duplicate_job(tmp_path: Path) -> None:
    repo = JobRepository(tmp_path / "job_finder.db")
    repo.init_db()

    linkedin_job = JobPosting(
        portal="linkedin",
        portal_job_id="li-123",
        url="https://linkedin.com/jobs/view/123",
        company="Empresa Alpha",
        title="Desenvolvedor Python Pleno",
        location="Remoto — Brasil",
        work_mode=WorkMode.REMOTE,
    )
    gupy_same_job = JobPosting(
        portal="gupy",
        portal_job_id="gupy-999",
        url="https://alpha.gupy.io/jobs/999",
        company="EMPRESA ALPHA",
        title="Desenvolvedor Python Pleno",
        location="Remote",
        work_mode=WorkMode.REMOTE,
    )

    stored_1, created_1 = repo.upsert_job(linkedin_job)
    stored_2, created_2 = repo.upsert_job(gupy_same_job)

    assert created_1 is True
    assert created_2 is False
    assert stored_1.id is not None
    assert stored_2.id == stored_1.id
    assert len(repo.list_jobs()) == 1


def test_evaluations_applications_and_company_cooldown(tmp_path: Path) -> None:
    repo = JobRepository(tmp_path / "job_finder.db")
    repo.init_db()

    job, _ = repo.upsert_job(
        JobPosting(
            portal="greenhouse",
            portal_job_id="gh-42",
            url="https://boards.greenhouse.io/acme/jobs/42",
            company="Acme Brasil",
            title="Backend Python",
            location="São Paulo, SP",
            work_mode=WorkMode.HYBRID,
        )
    )
    assert job.id is not None

    repo.update_job_status(
        job.id,
        ApplicationStatus.CV_READY,
        guard_verdict=GuardVerdict.CLEAN,
        sanitized_description="Descrição limpa da vaga.",
    )
    updated = repo.get_job(job.id)
    assert updated is not None
    assert updated.guard_verdict == GuardVerdict.CLEAN
    assert updated.status == ApplicationStatus.CV_READY

    evaluation = repo.save_evaluation(
        FitEvaluation(
            job_id=job.id,
            score_total=86,
            score_skills=90,
            score_experience=85,
            score_domain=80,
            matched_skills=["Python", "FastAPI"],
            missing_skills=["Kubernetes"],
            rationale="Forte aderência técnica em Python e APIs.",
            decision=FitDecision.STRONG_FIT,
        )
    )
    assert evaluation.id is not None
    latest = repo.get_latest_evaluation(job.id)
    assert latest is not None
    assert latest.score_total == 86
    assert latest.matched_skills == ["Python", "FastAPI"]

    applied_at = datetime(2026, 12, 1, 11, 0, tzinfo=UTC)
    assert repo.is_company_in_cooldown("Acme Brasil", cooldown_days=21, now=applied_at) is False

    # DRY_RUN não deve disparar cooldown
    repo.record_application(
        ApplicationRecord(
            job_id=job.id,
            status=ApplicationStatus.DRY_RUN,
            tailored_cv_path="data/artifacts/1/cv.pdf",
            applied_at=applied_at,
        )
    )
    assert repo.is_company_in_cooldown("Acme Brasil", cooldown_days=21, now=applied_at) is False

    # APPLIED dispara cooldown de 21 dias
    repo.record_application(
        ApplicationRecord(
            job_id=job.id,
            status=ApplicationStatus.APPLIED,
            tailored_cv_path="data/artifacts/1/cv.pdf",
            answers={"notice_period": "30 dias"},
            applied_at=applied_at,
        )
    )
    assert (
        repo.is_company_in_cooldown(
            "acme brasil", cooldown_days=21, now=applied_at + timedelta(days=10)
        )
        is True
    )
    assert (
        repo.is_company_in_cooldown(
            "acme brasil", cooldown_days=21, now=applied_at + timedelta(days=22)
        )
        is False
    )

    applied_records = repo.list_applications(status=ApplicationStatus.APPLIED)
    assert len(applied_records) == 1
    assert applied_records[0].answers == {"notice_period": "30 dias"}


def test_run_lifecycle_and_missing_job_error(tmp_path: Path) -> None:
    repo = JobRepository(tmp_path / "job_finder.db")
    repo.init_db()

    assert repo.list_tables() == {
        "jobs",
        "evaluations",
        "applications",
        "company_cooldowns",
        "runs",
    }

    run = repo.start_run(trigger_source="antigravity_automation")
    finished = repo.finish_run(
        run.run_id,
        jobs_found=12,
        jobs_applied=3,
        jobs_blocked=1,
    )
    assert finished.finished_at is not None
    assert finished.jobs_found == 12
    assert finished.jobs_applied == 3
    assert finished.jobs_blocked == 1

    with pytest.raises(KeyError):
        repo.update_job_status(99999, ApplicationStatus.LOW_FIT)
