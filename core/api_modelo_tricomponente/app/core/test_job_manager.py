"""
Gestor de jobs del banco de pruebas (Monte Carlo).

Mismo patrón que `analysis_job_manager`, con una diferencia: aquí el progreso se
publica de verdad. Un barrido de 200 repeticiones tarda minutos, y una barra que
no se mueve es indistinguible de un job colgado.
"""

import threading
from datetime import datetime
from typing import Dict, Optional

from app.core.config import API_PREFIX, TIMEZONE
from app.schemas.test_modelo import MonteCarloResultado, TestJobStatus


class _TestJob:
    def __init__(self, job_id: str):
        self.job_id = job_id
        self.status: TestJobStatus = TestJobStatus.PENDING
        self.created_at = datetime.now(tz=TIMEZONE)
        self.completed_at: Optional[datetime] = None
        self.progreso: float = 0.0
        self.resultado: Optional[MonteCarloResultado] = None
        self.error: Optional[str] = None
        self.message: str = "En cola."

    @property
    def poll_url(self) -> str:
        return f"{API_PREFIX}/test/montecarlo/{self.job_id}"


class TestJobManager:
    """En memoria y con candado: los jobs no sobreviven a un reinicio, y no
    tienen por qué — un barrido se relanza en segundos."""

    def __init__(self) -> None:
        self._jobs: Dict[str, _TestJob] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _gen_id() -> str:
        import uuid
        ahora = datetime.now(tz=TIMEZONE)
        return f"mc_{ahora:%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}"

    def create(self) -> _TestJob:
        with self._lock:
            job = _TestJob(self._gen_id())
            self._jobs[job.job_id] = job
            return job

    def get(self, job_id: str) -> Optional[_TestJob]:
        with self._lock:
            return self._jobs.get(job_id)

    def mark_running(self, job_id: str) -> None:
        with self._lock:
            if (job := self._jobs.get(job_id)):
                job.status = TestJobStatus.RUNNING
                job.message = "Ejecutando repeticiones…"

    def set_progress(self, job_id: str, valor: float) -> None:
        with self._lock:
            if (job := self._jobs.get(job_id)):
                job.progreso = max(0.0, min(1.0, float(valor)))

    def mark_completed(self, job_id: str, resultado: MonteCarloResultado) -> None:
        with self._lock:
            if (job := self._jobs.get(job_id)):
                job.status = TestJobStatus.COMPLETED
                job.completed_at = datetime.now(tz=TIMEZONE)
                job.progreso = 1.0
                job.resultado = resultado
                job.message = (f"{resultado.n_completadas} de {resultado.n_pedidas} "
                               f"repeticiones completadas.")

    def mark_failed(self, job_id: str, error: str) -> None:
        with self._lock:
            if (job := self._jobs.get(job_id)):
                job.status = TestJobStatus.FAILED
                job.completed_at = datetime.now(tz=TIMEZONE)
                job.error = error
                job.message = "El barrido falló."


test_job_manager = TestJobManager()
