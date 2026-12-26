"""
Servicio de gestion de sesiones de carga masiva.

Flujo:
  1. create_session()  → crea sesion en memoria, directorio temp
  2. receive_chunk()   → escribe bytes del archivo en temp dir
  3. get_progress()    → retorna progreso actual (0-100)
  4. finalize()        → llama a organizer_service, limpia temp
"""

from __future__ import annotations

import asyncio
import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional
from uuid import uuid4

from app.core.config import RECONSTRUCTION_DATA_PATH, UPLOAD_TEMP_DIR
from app.schemas.scan import OrganizerResult, ScanResult
from app.schemas.upload import (
    ArchivoUploadStatus,
    ChunkAck,
    EstadoSesion,
    FinalizeResult,
    UploadSessionCreate,
    UploadSessionResponse,
)
from app.services.organizer_service import organize

logger = logging.getLogger(__name__)

# ── Almacenamiento de sesiones en memoria ─────────────────────────────────────
# GIL de CPython protege el acceso al dict; asyncio.Lock para operaciones compuestas.
_sessions: Dict[str, "_Session"] = {}
_lock = asyncio.Lock()


@dataclass
class _Session:
    session_id:     str
    paciente_id:    str
    codigo_estudio: str
    scan_result:    ScanResult
    temp_dir:       Path
    archivos:       Dict[str, ArchivoUploadStatus]  # key = nombre_original
    estado:         EstadoSesion = EstadoSesion.ACTIVA
    mensaje:        str = "Sesion iniciada"
    organizer_result: Optional[OrganizerResult] = None

    @property
    def total_bytes(self) -> int:
        return sum(a.tamano_bytes for a in self.archivos.values())

    @property
    def bytes_recibidos(self) -> int:
        return sum(a.bytes_recibidos for a in self.archivos.values())

    @property
    def progreso_pct(self) -> float:
        total = self.total_bytes
        if total == 0:
            return 0.0
        return round(self.bytes_recibidos / total * 100, 1)

    def to_response(self) -> UploadSessionResponse:
        return UploadSessionResponse(
            session_id=self.session_id,
            estado=self.estado,
            paciente_id=self.paciente_id,
            codigo_estudio=self.codigo_estudio,
            archivos=list(self.archivos.values()),
            progreso_pct=self.progreso_pct,
            mensaje=self.mensaje,
        )


# ── Funciones publicas ────────────────────────────────────────────────────────

async def create_session(body: UploadSessionCreate) -> UploadSessionResponse:
    """Crea una nueva sesion de carga y prepara el directorio temporal."""
    session_id = str(uuid4())
    temp_dir = Path(UPLOAD_TEMP_DIR) / session_id
    temp_dir.mkdir(parents=True, exist_ok=True)

    archivos: Dict[str, ArchivoUploadStatus] = {}

    # .dat files
    for dat in body.scan_result.archivos_dat:
        archivos[dat.nombre] = ArchivoUploadStatus(
            nombre_original=dat.nombre,
            nombre_destino=dat.nombre_destino,
            tamano_bytes=int(dat.tamano_mb * 1024 * 1024),
        )

    # .npz
    if body.scan_result.archivo_npz:
        npz = body.scan_result.archivo_npz
        archivos[npz.nombre] = ArchivoUploadStatus(
            nombre_original=npz.nombre,
            nombre_destino=npz.nombre,
            tamano_bytes=int(npz.tamano_mb * 1024 * 1024),
        )

    # .dcm y otros
    for a in list(body.scan_result.archivos_dcm) + list(body.scan_result.archivos_otros):
        archivos[a.nombre] = ArchivoUploadStatus(
            nombre_original=a.nombre,
            nombre_destino=a.nombre,
            tamano_bytes=int(a.tamano_mb * 1024 * 1024),
        )

    session = _Session(
        session_id=session_id,
        paciente_id=body.paciente_id,
        codigo_estudio=body.codigo_estudio,
        scan_result=body.scan_result,
        temp_dir=temp_dir,
        archivos=archivos,
    )
    async with _lock:
        _sessions[session_id] = session

    logger.info("Sesion creada: %s para estudio %s", session_id, body.codigo_estudio)
    return session.to_response()


async def receive_chunk(
    session_id: str,
    nombre_original: str,
    chunk: bytes,
) -> ChunkAck:
    """Escribe un chunk del archivo en el directorio temporal."""
    async with _lock:
        session = _sessions.get(session_id)
        if not session:
            raise ValueError(f"Sesion '{session_id}' no encontrada.")
        if session.estado != EstadoSesion.ACTIVA:
            raise ValueError(f"Sesion '{session_id}' no esta activa (estado: {session.estado}).")
        archivo = session.archivos.get(nombre_original)
        if not archivo:
            raise ValueError(f"Archivo '{nombre_original}' no registrado en esta sesion.")

    # Escribir chunk (append mode)
    destino_path = session.temp_dir / nombre_original
    with open(destino_path, "ab") as f:
        f.write(chunk)

    async with _lock:
        archivo = _sessions[session_id].archivos[nombre_original]
        archivo.bytes_recibidos += len(chunk)
        archivo.completado = archivo.bytes_recibidos >= archivo.tamano_bytes
        progreso = _sessions[session_id].progreso_pct

    logger.debug(
        "Chunk recibido: sesion=%s archivo=%s bytes=%d progreso=%.1f%%",
        session_id, nombre_original, len(chunk), progreso
    )
    return ChunkAck(
        session_id=session_id,
        nombre_destino=archivo.nombre_destino or nombre_original,
        bytes_recibidos=archivo.bytes_recibidos,
        completado=archivo.completado,
        progreso_pct=progreso,
    )


def get_session(session_id: str) -> Optional["_Session"]:
    return _sessions.get(session_id)


async def finalize_session(session_id: str) -> FinalizeResult:
    """
    Verifica que todos los archivos esten completos y ejecuta el organizador.
    Limpia el directorio temporal si la organizacion fue exitosa.
    """
    async with _lock:
        session = _sessions.get(session_id)
        if not session:
            raise ValueError(f"Sesion '{session_id}' no encontrada.")
        if session.estado != EstadoSesion.ACTIVA:
            raise ValueError(f"Sesion ya finalizada con estado: {session.estado}.")

    # Construir mapa nombre_original → Path en temp
    archivos_origen = {
        nombre: session.temp_dir / nombre
        for nombre in session.archivos
    }

    # Ejecutar organizador en thread (operaciones de disco)
    organizer_result = await asyncio.to_thread(
        organize,
        session.scan_result,
        session.codigo_estudio,
        archivos_origen,
    )

    async with _lock:
        sess = _sessions[session_id]
        if organizer_result.ok:
            sess.estado   = EstadoSesion.COMPLETADA
            sess.mensaje  = f"Organizacion completada en {organizer_result.ruta_relativa}"
            # Limpiar temp dir
            shutil.rmtree(str(session.temp_dir), ignore_errors=True)
            logger.info("Sesion %s completada. Temp limpiado.", session_id)
        else:
            sess.estado  = EstadoSesion.ERROR
            sess.mensaje = f"Errores en organizacion: {'; '.join(organizer_result.errores)}"
            logger.warning("Sesion %s: errores en organizacion: %s", session_id, organizer_result.errores)
        sess.organizer_result = organizer_result

    return FinalizeResult(
        session_id=session_id,
        codigo_estudio=session.codigo_estudio,
        organizer_result=organizer_result,
    )
