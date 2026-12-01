"""Serviços de diagnóstico do ambiente e validação de configurações (desacoplados da CLI)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from job_finder.config import (
    AppSettings,
    load_answers_bank,
    load_master_profile,
    load_portals_config,
    load_preferences,
)
from job_finder.db.repository import JobRepository

CheckStatus = Literal["ok", "warn", "error"]


class CheckItem(BaseModel):
    name: str
    status: CheckStatus
    detail: str


class DoctorReport(BaseModel):
    checks: list[CheckItem] = Field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(item.status == "error" for item in self.checks)


def validate_config_dir(directory: Path, *, use_example_suffix: bool = False) -> list[CheckItem]:
    """Valida os 4 arquivos YAML de configuração contra os schemas Pydantic."""
    suffix = ".example.yaml" if use_example_suffix else ".yaml"
    loaders = [
        ("master_profile", f"master_profile{suffix}", load_master_profile),
        ("preferences", f"preferences{suffix}", load_preferences),
        ("portals", f"portals{suffix}", load_portals_config),
        ("answers_bank", f"answers_bank{suffix}", load_answers_bank),
    ]
    results: list[CheckItem] = []
    for name, filename, loader in loaders:
        target = directory / filename
        if not target.exists():
            results.append(
                CheckItem(
                    name=f"config:{name}",
                    status="warn",
                    detail=f"Arquivo ausente: {target}",
                )
            )
            continue
        try:
            loader(target)
            results.append(
                CheckItem(
                    name=f"config:{name}",
                    status="ok",
                    detail=f"Válido ({target})",
                )
            )
        except Exception as exc:
            results.append(
                CheckItem(
                    name=f"config:{name}",
                    status="error",
                    detail=f"Inválido ({target}): {exc}",
                )
            )
    return results


def run_doctor(settings: AppSettings) -> DoctorReport:
    """Executa verificações de ambiente, banco SQLite, configurações privadas e SMTP."""
    checks: list[CheckItem] = []

    py_ver = sys.version_info
    if (py_ver.major, py_ver.minor) >= (3, 12):
        checks.append(
            CheckItem(
                name="python",
                status="ok",
                detail=f"Python {py_ver.major}.{py_ver.minor}.{py_ver.micro}",
            )
        )
    else:
        checks.append(
            CheckItem(
                name="python",
                status="error",
                detail=f"Python {py_ver.major}.{py_ver.minor} encontrado; mínimo exigido é 3.12+.",
            )
        )

    pw_installed = importlib.util.find_spec("playwright") is not None
    checks.append(
        CheckItem(
            name="playwright",
            status="ok" if pw_installed else "warn",
            detail=(
                "Módulo playwright disponível"
                if pw_installed
                else "Playwright ainda não instalado (necessário a partir da Fase 1/2)."
            ),
        )
    )

    if settings.db_path.exists():
        repo = JobRepository(settings.db_path)
        tables = repo.list_tables()
        expected = {"jobs", "evaluations", "applications", "company_cooldowns", "runs"}
        missing = expected - tables
        if missing:
            checks.append(
                CheckItem(
                    name="sqlite",
                    status="warn",
                    detail=(
                        f"Banco existe em {settings.db_path}, "
                        f"mas faltam tabelas: {sorted(missing)}"
                    ),
                )
            )
        else:
            checks.append(
                CheckItem(
                    name="sqlite",
                    status="ok",
                    detail=f"Banco SQLite inicializado ({settings.db_path})",
                )
            )
    else:
        checks.append(
            CheckItem(
                name="sqlite",
                status="warn",
                detail=(
                    f"Banco ainda não inicializado ({settings.db_path}). "
                    "Execute `job-finder init-db`."
                ),
            )
        )

    checks.extend(validate_config_dir(settings.private_dir, use_example_suffix=False))

    checks.append(
        CheckItem(
            name="smtp",
            status="ok" if settings.is_smtp_configured else "warn",
            detail=(
                f"SMTP configurado ({settings.smtp_host}:{settings.smtp_port})"
                if settings.is_smtp_configured
                else "SMTP ainda não configurado no .env (necessário para notificações semanais)."
            ),
        )
    )

    profile_dir = settings.resolved_browser_profile_dir
    checks.append(
        CheckItem(
            name="browser_profile",
            status="ok" if profile_dir.exists() else "warn",
            detail=f"Diretório de sessão persistente: {profile_dir}",
        )
    )

    return DoctorReport(checks=checks)
