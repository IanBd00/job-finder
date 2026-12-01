"""Camada de serviços desacoplados da CLI (preparada para uso futuro via FastAPI/PWA)."""

from job_finder.services.health import CheckItem, DoctorReport, run_doctor, validate_config_dir

__all__ = ["CheckItem", "DoctorReport", "run_doctor", "validate_config_dir"]
