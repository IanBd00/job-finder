"""Repositório SQLite para persistência, deduplicação e cooldown de candidaturas."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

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
    slugify,
    utc_now,
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_key TEXT NOT NULL UNIQUE,
    portal TEXT NOT NULL,
    portal_job_id TEXT NOT NULL,
    url TEXT NOT NULL,
    apply_url TEXT,
    company TEXT NOT NULL,
    title TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    work_mode TEXT NOT NULL DEFAULT 'unknown',
    language TEXT NOT NULL DEFAULT 'pt-BR',
    raw_description TEXT NOT NULL DEFAULT '',
    sanitized_description TEXT,
    guard_verdict TEXT NOT NULL DEFAULT 'pending',
    discovered_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'discovered',
    UNIQUE(portal, portal_job_id)
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_portal ON jobs(portal);

CREATE TABLE IF NOT EXISTS evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    score_total INTEGER NOT NULL,
    score_skills INTEGER NOT NULL,
    score_experience INTEGER NOT NULL,
    score_domain INTEGER NOT NULL,
    score_conditions INTEGER NOT NULL DEFAULT 100,
    matched_skills_json TEXT NOT NULL DEFAULT '[]',
    missing_skills_json TEXT NOT NULL DEFAULT '[]',
    rationale TEXT NOT NULL,
    decision TEXT NOT NULL,
    evaluated_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_evaluations_job_id ON evaluations(job_id);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    status TEXT NOT NULL,
    tailored_cv_path TEXT,
    answers_json TEXT NOT NULL DEFAULT '{}',
    block_reason TEXT,
    screenshot_path TEXT,
    applied_at TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_applications_job_id ON applications(job_id);
CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(status);

CREATE TABLE IF NOT EXISTS company_cooldowns (
    company_slug TEXT PRIMARY KEY,
    last_applied_at TEXT NOT NULL,
    applications_count_30d INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    trigger_source TEXT NOT NULL DEFAULT 'manual',
    jobs_found INTEGER NOT NULL DEFAULT 0,
    jobs_applied INTEGER NOT NULL DEFAULT 0,
    jobs_blocked INTEGER NOT NULL DEFAULT 0,
    llm_tokens_used INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd REAL NOT NULL DEFAULT 0.0
);
"""


def _dt_to_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()


def _iso_to_dt(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


class JobRepository:
    """Camada de acesso ao SQLite com garantias de idempotência e cooldown."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        """Cria todas as tabelas e índices de forma idempotente."""
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)

    def list_tables(self) -> set[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
            ).fetchall()
            return {row["name"] for row in rows}

    # ------------------------------------------------------------------
    # Jobs
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_job(row: sqlite3.Row) -> JobPosting:
        return JobPosting(
            id=row["id"],
            job_key=row["job_key"],
            portal=row["portal"],
            portal_job_id=row["portal_job_id"],
            url=row["url"],
            apply_url=row["apply_url"],
            company=row["company"],
            title=row["title"],
            location=row["location"],
            work_mode=WorkMode(row["work_mode"]),
            language=row["language"],
            raw_description=row["raw_description"],
            sanitized_description=row["sanitized_description"],
            guard_verdict=GuardVerdict(row["guard_verdict"]),
            discovered_at=_iso_to_dt(row["discovered_at"]),
            status=ApplicationStatus(row["status"]),
        )

    def upsert_job(self, job: JobPosting) -> tuple[JobPosting, bool]:
        """Insere uma nova vaga ou retorna a existente se já houver match por job_key ou portal.

        Retorna `(job_persistido, created)` onde `created=True` indica vaga inédita.
        """
        with self._connect() as conn:
            existing = conn.execute(
                """
                SELECT * FROM jobs
                WHERE job_key = ? OR (portal = ? AND portal_job_id = ?)
                LIMIT 1;
                """,
                (job.job_key, job.portal, job.portal_job_id),
            ).fetchone()
            if existing is not None:
                return self._row_to_job(existing), False

            cursor = conn.execute(
                """
                INSERT INTO jobs (
                    job_key, portal, portal_job_id, url, apply_url, company, title,
                    location, work_mode, language, raw_description, sanitized_description,
                    guard_verdict, discovered_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    job.job_key,
                    job.portal,
                    job.portal_job_id,
                    job.url,
                    job.apply_url,
                    job.company,
                    job.title,
                    job.location,
                    job.work_mode.value,
                    job.language,
                    job.raw_description,
                    job.sanitized_description,
                    job.guard_verdict.value,
                    _dt_to_iso(job.discovered_at),
                    job.status.value,
                ),
            )
            inserted_id = cursor.lastrowid
            row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (inserted_id,)).fetchone()
            assert row is not None
            return self._row_to_job(row), True

    def get_job(self, job_id: int) -> JobPosting | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?;", (job_id,)).fetchone()
            return self._row_to_job(row) if row is not None else None

    def get_job_by_key(self, job_key: str) -> JobPosting | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_key = ?;", (job_key,)).fetchone()
            return self._row_to_job(row) if row is not None else None

    def list_jobs(self, *, status: ApplicationStatus | None = None) -> list[JobPosting]:
        with self._connect() as conn:
            if status is not None:
                rows = conn.execute(
                    "SELECT * FROM jobs WHERE status = ? ORDER BY discovered_at DESC;",
                    (status.value,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM jobs ORDER BY discovered_at DESC;").fetchall()
            return [self._row_to_job(row) for row in rows]

    def update_job_status(
        self,
        job_id: int,
        status: ApplicationStatus,
        *,
        guard_verdict: GuardVerdict | None = None,
        sanitized_description: str | None = None,
    ) -> None:
        with self._connect() as conn:
            updates = ["status = ?"]
            params: list[object] = [status.value]
            if guard_verdict is not None:
                updates.append("guard_verdict = ?")
                params.append(guard_verdict.value)
            if sanitized_description is not None:
                updates.append("sanitized_description = ?")
                params.append(sanitized_description)
            params.append(job_id)
            cursor = conn.execute(
                f"UPDATE jobs SET {', '.join(updates)} WHERE id = ?;",
                params,
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Vaga com id={job_id} não encontrada.")

    # ------------------------------------------------------------------
    # Evaluations
    # ------------------------------------------------------------------

    def save_evaluation(self, evaluation: FitEvaluation) -> FitEvaluation:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO evaluations (
                    job_id, score_total, score_skills, score_experience, score_domain,
                    score_conditions, matched_skills_json, missing_skills_json,
                    rationale, decision, evaluated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    evaluation.job_id,
                    evaluation.score_total,
                    evaluation.score_skills,
                    evaluation.score_experience,
                    evaluation.score_domain,
                    evaluation.score_conditions,
                    json.dumps(evaluation.matched_skills, ensure_ascii=False),
                    json.dumps(evaluation.missing_skills, ensure_ascii=False),
                    evaluation.rationale,
                    evaluation.decision.value,
                    _dt_to_iso(evaluation.evaluated_at),
                ),
            )
            return evaluation.model_copy(update={"id": cursor.lastrowid})

    def get_latest_evaluation(self, job_id: int) -> FitEvaluation | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM evaluations
                WHERE job_id = ?
                ORDER BY evaluated_at DESC, id DESC
                LIMIT 1;
                """,
                (job_id,),
            ).fetchone()
            if row is None:
                return None
            return FitEvaluation(
                id=row["id"],
                job_id=row["job_id"],
                score_total=row["score_total"],
                score_skills=row["score_skills"],
                score_experience=row["score_experience"],
                score_domain=row["score_domain"],
                score_conditions=row["score_conditions"],
                matched_skills=json.loads(row["matched_skills_json"]),
                missing_skills=json.loads(row["missing_skills_json"]),
                rationale=row["rationale"],
                decision=FitDecision(row["decision"]),
                evaluated_at=_iso_to_dt(row["evaluated_at"]),
            )

    # ------------------------------------------------------------------
    # Applications & Company Cooldowns
    # ------------------------------------------------------------------

    def record_application(
        self,
        record: ApplicationRecord,
        *,
        company_name: str | None = None,
    ) -> ApplicationRecord:
        """Grava a candidatura, atualiza o status da vaga e aplica cooldown se status=APPLIED."""
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO applications (
                    job_id, status, tailored_cv_path, answers_json,
                    block_reason, screenshot_path, applied_at, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    record.job_id,
                    record.status.value,
                    record.tailored_cv_path,
                    json.dumps(record.answers, ensure_ascii=False),
                    record.block_reason,
                    record.screenshot_path,
                    _dt_to_iso(record.applied_at),
                    record.notes,
                ),
            )
            conn.execute(
                "UPDATE jobs SET status = ? WHERE id = ?;",
                (record.status.value, record.job_id),
            )
            if record.status == ApplicationStatus.APPLIED:
                resolved_company = company_name
                if resolved_company is None:
                    job_row = conn.execute(
                        "SELECT company FROM jobs WHERE id = ?;",
                        (record.job_id,),
                    ).fetchone()
                    if job_row is not None:
                        resolved_company = job_row["company"]
                if resolved_company:
                    self._touch_cooldown_in_tx(conn, resolved_company, record.applied_at)
            return record.model_copy(update={"id": cursor.lastrowid})

    def list_applications(
        self, *, status: ApplicationStatus | None = None
    ) -> list[ApplicationRecord]:
        with self._connect() as conn:
            if status is not None:
                rows = conn.execute(
                    "SELECT * FROM applications WHERE status = ? ORDER BY applied_at DESC;",
                    (status.value,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM applications ORDER BY applied_at DESC;"
                ).fetchall()
            return [
                ApplicationRecord(
                    id=row["id"],
                    job_id=row["job_id"],
                    status=ApplicationStatus(row["status"]),
                    tailored_cv_path=row["tailored_cv_path"],
                    answers=json.loads(row["answers_json"]),
                    block_reason=row["block_reason"],
                    screenshot_path=row["screenshot_path"],
                    applied_at=_iso_to_dt(row["applied_at"]),
                    notes=row["notes"],
                )
                for row in rows
            ]

    @staticmethod
    def _touch_cooldown_in_tx(
        conn: sqlite3.Connection, company_name: str, applied_at: datetime
    ) -> None:
        company_slug = slugify(company_name)
        existing = conn.execute(
            "SELECT * FROM company_cooldowns WHERE company_slug = ?;",
            (company_slug,),
        ).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO company_cooldowns (
                    company_slug, last_applied_at, applications_count_30d
                ) VALUES (?, ?, 1);
                """,
                (company_slug, _dt_to_iso(applied_at)),
            )
        else:
            last_dt = _iso_to_dt(existing["last_applied_at"])
            new_count = (
                existing["applications_count_30d"] + 1
                if applied_at - last_dt <= timedelta(days=30)
                else 1
            )
            conn.execute(
                """
                UPDATE company_cooldowns
                SET last_applied_at = ?, applications_count_30d = ?
                WHERE company_slug = ?;
                """,
                (_dt_to_iso(applied_at), new_count, company_slug),
            )

    def get_company_cooldown(self, company_name: str) -> CompanyCooldown | None:
        company_slug = slugify(company_name)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM company_cooldowns WHERE company_slug = ?;",
                (company_slug,),
            ).fetchone()
            if row is None:
                return None
            return CompanyCooldown(
                company_slug=row["company_slug"],
                last_applied_at=_iso_to_dt(row["last_applied_at"]),
                applications_count_30d=row["applications_count_30d"],
            )

    def is_company_in_cooldown(
        self,
        company_name: str,
        cooldown_days: int,
        *,
        now: datetime | None = None,
    ) -> bool:
        if cooldown_days <= 0:
            return False
        cooldown = self.get_company_cooldown(company_name)
        if cooldown is None:
            return False
        ref_now = now or utc_now()
        return (ref_now - cooldown.last_applied_at) < timedelta(days=cooldown_days)

    # ------------------------------------------------------------------
    # Runs
    # ------------------------------------------------------------------

    def start_run(self, *, trigger_source: str = "antigravity") -> RunLog:
        run = RunLog(run_id=uuid4().hex[:12], trigger_source=trigger_source)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (
                    run_id, started_at, finished_at, trigger_source,
                    jobs_found, jobs_applied, jobs_blocked,
                    llm_tokens_used, estimated_cost_usd
                ) VALUES (?, ?, NULL, ?, 0, 0, 0, 0, 0.0);
                """,
                (run.run_id, _dt_to_iso(run.started_at), run.trigger_source),
            )
        return run

    def finish_run(
        self,
        run_id: str,
        *,
        jobs_found: int = 0,
        jobs_applied: int = 0,
        jobs_blocked: int = 0,
        llm_tokens_used: int = 0,
        estimated_cost_usd: float = 0.0,
    ) -> RunLog:
        finished_at = utc_now()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE runs
                SET finished_at = ?,
                    jobs_found = ?,
                    jobs_applied = ?,
                    jobs_blocked = ?,
                    llm_tokens_used = ?,
                    estimated_cost_usd = ?
                WHERE run_id = ?;
                """,
                (
                    _dt_to_iso(finished_at),
                    jobs_found,
                    jobs_applied,
                    jobs_blocked,
                    llm_tokens_used,
                    estimated_cost_usd,
                    run_id,
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Execução com run_id={run_id} não encontrada.")
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?;", (run_id,)).fetchone()
            assert row is not None
            return RunLog(
                run_id=row["run_id"],
                started_at=_iso_to_dt(row["started_at"]),
                finished_at=_iso_to_dt(row["finished_at"]) if row["finished_at"] else None,
                trigger_source=row["trigger_source"],
                jobs_found=row["jobs_found"],
                jobs_applied=row["jobs_applied"],
                jobs_blocked=row["jobs_blocked"],
                llm_tokens_used=row["llm_tokens_used"],
                estimated_cost_usd=row["estimated_cost_usd"],
            )
