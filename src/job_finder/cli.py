"""CLI fina (Typer) do job-finder — delega lógica para a camada services/ e db/."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from job_finder.config import AppSettings
from job_finder.db.repository import JobRepository
from job_finder.services.health import CheckItem, run_doctor, validate_config_dir

app = typer.Typer(
    name="job-finder",
    help="Agente Antigravity-First de busca de vagas, adaptação de currículo e candidatura segura.",
    no_args_is_help=True,
)
console = Console()

_STATUS_STYLE = {
    "ok": "[green]OK[/green]",
    "warn": "[yellow]WARN[/yellow]",
    "error": "[red]ERROR[/red]",
}


def _render_checks(title: str, checks: list[CheckItem]) -> None:
    table = Table(title=title)
    table.add_column("Verificação", style="cyan")
    table.add_column("Status")
    table.add_column("Detalhes")
    for item in checks:
        table.add_row(item.name, _STATUS_STYLE[item.status], item.detail)
    console.print(table)


@app.command("init-db")
def init_db(
    data_dir: Annotated[
        Path | None,
        typer.Option("--data-dir", help="Sobrescreve o diretório data/ para o banco SQLite."),
    ] = None,
) -> None:
    """Inicializa o banco SQLite local com todas as tabelas da Fase 0."""
    settings = AppSettings()
    db_path = (data_dir / "job_finder.db") if data_dir else settings.db_path
    repo = JobRepository(db_path)
    repo.init_db()
    console.print(f"[green]Banco SQLite inicializado com sucesso em:[/green] {db_path}")


@app.command("validate-config")
def validate_config(
    examples: Annotated[
        bool,
        typer.Option(
            "--examples",
            help="Valida os templates versionados em config/*.example.yaml em vez de private/.",
        ),
    ] = False,
    config_dir: Annotated[
        Path | None,
        typer.Option("--dir", help="Diretório customizado contendo os arquivos YAML."),
    ] = None,
) -> None:
    """Valida os arquivos YAML contra os schemas Pydantic do projeto."""
    settings = AppSettings()
    target_dir = config_dir or (Path("config") if examples else settings.private_dir)
    checks = validate_config_dir(target_dir, use_example_suffix=examples)
    _render_checks(f"Validação de Configurações ({target_dir})", checks)
    if any(item.status == "error" for item in checks):
        raise typer.Exit(code=1)


@app.command("doctor")
def doctor(
    private_dir: Annotated[Path | None, typer.Option("--private-dir", hidden=True)] = None,
    data_dir: Annotated[Path | None, typer.Option("--data-dir", hidden=True)] = None,
) -> None:
    """Diagnostica ambiente local, banco SQLite, configurações privadas e SMTP."""
    overrides: dict[str, Path] = {}
    if private_dir is not None:
        overrides["JOB_FINDER_PRIVATE_DIR"] = private_dir
    if data_dir is not None:
        overrides["JOB_FINDER_DATA_DIR"] = data_dir
    settings = AppSettings(**overrides)
    report = run_doctor(settings)
    _render_checks("job-finder doctor", report.checks)
    if report.has_errors:
        raise typer.Exit(code=1)
