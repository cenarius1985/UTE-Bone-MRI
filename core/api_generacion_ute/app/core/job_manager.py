"""
Gestor de jobs en memoria para la API de generación de secuencias UTE.

Los jobs se almacenan en un dict en memoria durante la vida del proceso.
Al arrancar, se reconstruyen desde el volumen /secuencias escaneando
los metadata.json existentes.
"""

import json
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytz

from app.core.config import API_PREFIX, SEQUENCES_DIR, TIMEZONE
from app.schemas.job import FileInfo, JobStatus


class _Job:
    """Estructura interna de un job."""

    def __init__(self, params: Dict[str, Any], output_dir: str):
        self.job_id: str = self._generate_id()
        self.status: JobStatus = JobStatus.PENDING
        self.created_at: datetime = datetime.now(tz=TIMEZONE)
        self.completed_at: Optional[datetime] = None
        self.params: Dict[str, Any] = params
        self.output_dir: str = output_dir
        self.files: list = []           # List[FileInfo] una vez completado
        self.error: Optional[str] = None
        self.validation: Optional[Dict[str, Any]] = None
        self.batch_results: Optional[list] = None  # List[BatchSequenceResult] en batch

    @staticmethod
    def _generate_id() -> str:
        ts = datetime.now(tz=pytz.utc).strftime("%Y%m%d_%H%M%S")
        short_uuid = uuid.uuid4().hex[:6]
        return f"{ts}_{short_uuid}"


class JobManager:
    """
    Almacén de jobs en memoria con operaciones CRUD básicas.
    Thread-safe para uso con BackgroundTasks de FastAPI (single-process).
    """

    def __init__(self) -> None:
        self._store: Dict[str, _Job] = {}

    def create(self, params: Dict[str, Any], output_dir: str) -> _Job:
        job = _Job(params=params, output_dir=output_dir)
        self._store[job.job_id] = job
        return job

    def get(self, job_id: str) -> Optional[_Job]:
        return self._store.get(job_id)

    def list_all(self) -> list[_Job]:
        return sorted(
            self._store.values(),
            key=lambda j: j.created_at,
            reverse=True,
        )

    def mark_running(self, job_id: str) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = JobStatus.RUNNING

    def mark_completed(self, job_id: str, files: list, validation: Optional[Dict[str, Any]] = None, batch_results: Optional[list] = None) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = JobStatus.COMPLETED
            job.completed_at = datetime.now(tz=TIMEZONE)
            job.files = files
            job.validation = validation
            job.batch_results = batch_results

    def mark_completed_with_warnings(self, job_id: str, files: list, validation: Optional[Dict[str, Any]] = None, batch_results: Optional[list] = None) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = JobStatus.COMPLETED_WITH_WARNINGS
            job.completed_at = datetime.now(tz=TIMEZONE)
            job.files = files
            job.validation = validation
            job.batch_results = batch_results

    def mark_completed_with_errors(self, job_id: str, files: list, validation: Optional[Dict[str, Any]] = None, batch_results: Optional[list] = None) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = JobStatus.COMPLETED_WITH_ERRORS
            job.completed_at = datetime.now(tz=TIMEZONE)
            job.files = files
            job.validation = validation
            job.batch_results = batch_results

    def delete(self, job_id: str) -> bool:
        """Elimina un job del store y borra sus archivos del disco. Retorna True si existía."""
        job = self._store.pop(job_id, None)
        if job is None:
            return False
        if job.output_dir and os.path.isdir(job.output_dir):
            import shutil
            shutil.rmtree(job.output_dir, ignore_errors=True)
        return True

    def mark_failed(self, job_id: str, error: str) -> None:
        job = self._store.get(job_id)
        if job:
            job.status = JobStatus.FAILED
            job.completed_at = datetime.now(tz=TIMEZONE)
            job.error = error

    # ── Reconstrucción desde disco ─────────────────────────────────────────────

    def load_from_disk(self) -> int:
        """
        Escanea SEQUENCES_DIR y reconstruye jobs completados desde metadata.json.
        Solo carga jobs que aún no están en memoria.
        Retorna el número de jobs cargados.
        """
        loaded = 0
        base = Path(SEQUENCES_DIR)
        if not base.exists():
            return 0

        for date_dir in sorted(base.iterdir()):
            if not date_dir.is_dir():
                continue
            for job_dir in sorted(date_dir.iterdir()):
                if not job_dir.is_dir():
                    continue
                # Determinar si es job único o batch
                meta_path = job_dir / "metadata.json"
                if meta_path.exists():
                    # Job único
                    if self._load_single_job(date_dir.name, job_dir, meta_path):
                        loaded += 1
                else:
                    # Posible batch: buscar subdirectorios TE*us/
                    te_dirs = sorted(job_dir.glob("TE*us"))
                    if te_dirs:
                        if self._load_batch_job(date_dir.name, job_dir, te_dirs):
                            loaded += 1
        return loaded

    def _job_id_from_folder(self, date_str: str, folder_name: str) -> str:
        """Reconstruye un job_id determinista desde la ruta en disco."""
        # folder_name = "HHMMSS_<6hex>"
        parts = folder_name.split("_", 1)
        time_part = parts[0] if parts else "000000"
        short_id  = parts[1] if len(parts) > 1 else "000000"
        date_compact = date_str.replace("-", "")
        return f"{date_compact}_{time_part}_{short_id}"

    def _files_from_dir(self, job_dir: Path, date_str: str, folder_name: str, sub: str = "") -> List[FileInfo]:
        """Construye la lista de FileInfo para los archivos .seq y .npz en un directorio."""
        files = []
        scan_dir = job_dir / sub if sub else job_dir
        for ext in ("*.seq", "*.npz"):
            for f in scan_dir.glob(ext):
                file_type = "seq" if f.suffix == ".seq" else "npz"
                sub_path = f"{sub}/{f.name}" if sub else f.name
                files.append(FileInfo(
                    filename=f.name,
                    file_type=file_type,
                    size_bytes=f.stat().st_size if f.exists() else 0,
                    download_url=f"/secuencias/{date_str}/{folder_name}/{sub_path}",
                    api_url=f"{API_PREFIX}/files/{date_str}/{folder_name}/{sub_path}",
                ))
        return files

    def _load_single_job(self, date_str: str, job_dir: Path, meta_path: Path) -> bool:
        """Carga un job único desde metadata.json. Retorna True si fue cargado."""
        job_id = self._job_id_from_folder(date_str, job_dir.name)
        if job_id in self._store:
            return False
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            created_at = datetime.fromisoformat(meta["generated_at"])
        except Exception:
            return False

        job = _Job.__new__(_Job)
        job.job_id      = job_id
        job.status      = JobStatus.COMPLETED
        job.created_at  = created_at
        job.completed_at = created_at
        job.params      = meta.get("params", {})
        job.output_dir  = str(job_dir)
        job.error       = None
        job.validation  = meta.get("validation")   # incluye console_log si el job lo persistió
        job.batch_results = None
        job.files       = self._files_from_dir(job_dir, date_str, job_dir.name)
        self._store[job_id] = job
        return True

    def _load_batch_job(self, date_str: str, job_dir: Path, te_dirs: list) -> bool:
        """Carga un job batch reconstruyendo resultados por TE. Retorna True si fue cargado."""
        job_id = self._job_id_from_folder(date_str, job_dir.name)
        if job_id in self._store:
            return False

        all_files: List[FileInfo] = []
        batch_results = []
        earliest_ts = None

        for te_dir in te_dirs:
            te_meta_path = te_dir / "metadata.json"
            if not te_meta_path.exists():
                continue
            te_validation = None
            try:
                meta = json.loads(te_meta_path.read_text(encoding="utf-8"))
                ts = datetime.fromisoformat(meta["generated_at"])
                if earliest_ts is None or ts < earliest_ts:
                    earliest_ts = ts
                te_validation = meta.get("validation")   # incluye console_log si se persistió
            except Exception:
                ts = None

            te_name = te_dir.name                                   # "TE12200us"
            te_us = float(te_name.replace("TE", "").replace("us", ""))
            te_files = self._files_from_dir(job_dir, date_str, job_dir.name, sub=te_name)
            all_files.extend(te_files)
            batch_results.append({
                "te_us": te_us,
                "validation": te_validation,
                "files": [f.model_dump() for f in te_files],
            })

        if not batch_results:
            return False

        created_at = earliest_ts or datetime.now(tz=TIMEZONE)
        # Extraer params del primer TE disponible
        first_meta_path = te_dirs[0] / "metadata.json"
        try:
            params = json.loads(first_meta_path.read_text(encoding="utf-8")).get("params", {})
        except Exception:
            params = {}

        job = _Job.__new__(_Job)
        job.job_id        = job_id
        job.status        = JobStatus.COMPLETED
        job.created_at    = created_at
        job.completed_at  = created_at
        job.params        = {**params, "batch": True, "te_count": len(batch_results)}
        job.output_dir    = str(job_dir)
        job.error         = None
        job.validation    = None
        job.batch_results = batch_results
        job.files         = all_files
        self._store[job_id] = job
        return True


# Instancia singleton compartida por toda la aplicación
job_manager = JobManager()
