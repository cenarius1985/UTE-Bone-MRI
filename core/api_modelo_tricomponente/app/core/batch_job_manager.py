"""
Gestor de lotes multi-recon del análisis T2* en memoria (Etapa M1 del runbook
automatizacion-analisis-t2.md).

Un lote NO tiene pipeline propio: agrupa N jobs de análisis EXISTENTES del
analysis_job_manager (uno por reconstrucción) y sólo coordina su ejecución
secuencial. Cada hijo es un análisis normal — mismo pipeline, mismo Parse,
mismo borrado individual. El estado del lote se DERIVA del estado de sus
hijos; nunca se setea a mano.
"""

import uuid
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import pytz

from app.core.config import API_PREFIX, TIMEZONE
from app.schemas.analysis import AnalysisStatus, BatchStatus


class _BatchChild:
    """Vista del lote sobre un job hijo del analysis_job_manager.

    La identidad de un hijo es el PAR (algorithm, roi_indice): con N secciones
    × M recons hay varios hijos por algoritmo, uno por sección cortical.
    """

    def __init__(
        self,
        algorithm: str,
        analysis_id: str,
        roi_indice: int = 0,
        etiqueta: Optional[str] = None,
    ) -> None:
        self.algorithm: str = algorithm
        self.analysis_id: str = analysis_id
        self.roi_indice: int = roi_indice
        self.etiqueta: Optional[str] = etiqueta
        self.status: AnalysisStatus = AnalysisStatus.PENDING
        self.error: Optional[str] = None

    @property
    def poll_url(self) -> str:
        return f"{API_PREFIX}/analysis/{self.analysis_id}"


def aggregate_status(statuses: List[AnalysisStatus]) -> BatchStatus:
    """Regla única de agregación (la usa el manager en memoria y el fallback
    desde Parse): mientras algo siga vivo el lote está RUNNING; terminal puro
    es COMPLETED/FAILED; mezcla terminal es PARTIAL."""
    estados = set(statuses)
    if AnalysisStatus.PENDING in estados or AnalysisStatus.RUNNING in estados:
        if estados == {AnalysisStatus.PENDING}:
            return BatchStatus.PENDING
        return BatchStatus.RUNNING
    if estados == {AnalysisStatus.COMPLETED}:
        return BatchStatus.COMPLETED
    if estados == {AnalysisStatus.FAILED}:
        return BatchStatus.FAILED
    return BatchStatus.PARTIAL


class _BatchJob:
    """Estructura interna de un lote."""

    def __init__(
        self,
        children: List[Tuple[str, str, int, Optional[str]]],
    ) -> None:
        self.batch_id: str = self._gen_id()
        self.created_at: datetime = datetime.now(tz=TIMEZONE)
        # (algorithm, analysis_id, roi_indice, etiqueta) en el ORDEN pedido:
        # ROI-externo/recon-interno; el primero es la recon de referencia de
        # la sección 1 y también lo primero en ejecutarse.
        self.children: List[_BatchChild] = [
            _BatchChild(algo, job_id, roi, et) for algo, job_id, roi, et in children
        ]

    @staticmethod
    def _gen_id() -> str:
        ts = datetime.now(tz=pytz.utc).strftime("%Y%m%d_%H%M%S")
        return f"t2batch_{ts}_{uuid.uuid4().hex[:6]}"

    @property
    def status(self) -> BatchStatus:
        """Agregado DERIVADO: mientras algo siga vivo el lote está RUNNING."""
        return aggregate_status([c.status for c in self.children])

    @property
    def poll_url(self) -> str:
        return f"{API_PREFIX}/analysis/batch/{self.batch_id}"


class BatchJobManager:
    """Almacén de lotes en memoria (mismo patrón que AnalysisJobManager)."""

    def __init__(self) -> None:
        self._store: Dict[str, _BatchJob] = {}

    def create(
        self,
        children: List[Tuple[str, str, int, Optional[str]]],
    ) -> _BatchJob:
        batch = _BatchJob(children)
        self._store[batch.batch_id] = batch
        return batch

    def get(self, batch_id: str) -> Optional[_BatchJob]:
        return self._store.get(batch_id)

    def remove(self, batch_id: str) -> Optional[_BatchJob]:
        """Saca el lote del almacén (tras DELETE); los hijos se borran aparte."""
        return self._store.pop(batch_id, None)

    def mark_child_running(self, batch_id: str, algorithm: str, roi_indice: int) -> None:
        child = self._child(batch_id, algorithm, roi_indice)
        if child:
            child.status = AnalysisStatus.RUNNING

    def update_child(
        self,
        batch_id: str,
        algorithm: str,
        roi_indice: int,
        status: AnalysisStatus,
        error: Optional[str] = None,
    ) -> None:
        """Sincroniza el estado de un hijo desde el analysis_job_manager."""
        child = self._child(batch_id, algorithm, roi_indice)
        if child:
            child.status = status
            child.error = error

    def _child(
        self, batch_id: str, algorithm: str, roi_indice: int
    ) -> Optional[_BatchChild]:
        batch = self._store.get(batch_id)
        if batch is None:
            return None
        for child in batch.children:
            if child.algorithm == algorithm and child.roi_indice == roi_indice:
                return child
        return None


# Singleton compartido
batch_job_manager = BatchJobManager()
