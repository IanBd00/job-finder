"""Testes da camada services/health.py e da CLI Typer."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from job_finder.cli import app
from job_finder.config import AppSettings
from job_finder.db.repository import JobRepository
from job_finder.services.health import run_doctor

runner = CliRunner()


def test_cli_validate_config_examples_succeeds() -> None:
    result = runner.invoke(app, ["validate-config", "--examples"])
    assert result.exit_code == 0, result.output
    assert "master_profile" in result.output
    assert "answers_bank" in result.output


def test_cli_init_db_and_doctor_in_temp_dir(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    private_dir = tmp_path / "private"
    private_dir.mkdir()

    init_res = runner.invoke(app, ["init-db", "--data-dir", str(data_dir)])
    assert init_res.exit_code == 0, init_res.output
    assert (data_dir / "job_finder.db").exists()

    doc_res = runner.invoke(
        app,
        ["doctor", "--data-dir", str(data_dir), "--private-dir", str(private_dir)],
    )
    assert doc_res.exit_code == 0, doc_res.output
    assert "sqlite" in doc_res.output


def test_doctor_flags_invalid_yaml_as_error(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    private_dir = tmp_path / "private"
    private_dir.mkdir()
    (private_dir / "preferences.yaml").write_text("target_roles: []\n", encoding="utf-8")

    repo = JobRepository(data_dir / "job_finder.db")
    repo.init_db()

    settings = AppSettings(
        _env_file=None,
        JOB_FINDER_DATA_DIR=data_dir,
        JOB_FINDER_PRIVATE_DIR=private_dir,
    )
    report = run_doctor(settings)
    assert report.has_errors is True
    assert any(c.name == "config:preferences" and c.status == "error" for c in report.checks)
