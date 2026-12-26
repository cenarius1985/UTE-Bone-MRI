"""
Descubrimiento y acceso (SOLO LECTURA) a los .dcm que el paciente cargó en
registro-paciente (categoría "Imágenes").

Etapa 2 de la 3ª actualización — fuente DICOM (T1 3D + localizer 2D).
Ver runbook docs/runbooks/contexto-segmentacion-fuente-dicom-t1-localizer.md.

Combina dos orígenes:
  - Parse `PacienteArchivo` (vía parse_service) → metadatos: qué .dcm tiene cada sujeto.
  - Volumen `PATIENT_FILES_DIR` (montado :ro) → el binario en disco.

Este servicio NUNCA escribe en el volumen del paciente. Toda ruta pasa por
`_safe_path()` (anti directory-traversal) antes de tocar el FS — el `storage_path`
viene de Parse y se trata como no confiable.

Esta etapa NO abre el .dcm (no usa pydicom); sólo descubre y resuelve rutas. La
lectura/materialización del DICOM vive en dicom_service.py (Etapa 3).
"""

from pathlib import Path
from typing import Any, Dict, List, Tuple

from app.core.config import PATIENT_FILES_DIR
from app.services import parse_service


class PatientFileError(Exception):
    """No se pudo resolver/leer el archivo del paciente."""


class InvalidPatientPathError(PatientFileError):
    """storage_path inválido (traversal o fuera de PATIENT_FILES_DIR)."""


# ── Descubrimiento ───────────────────────────────────────────────────────────


def list_subjects_with_dicom() -> List[Dict[str, Any]]:
    """Sujetos registrados que tienen al menos un .dcm en la categoría 'imagenes'.

    → [{codigo_estudio, paciente_id, sitio_anatomico, n_dicom}]
    """
    out: List[Dict[str, Any]] = []
    for p in parse_service.find_pacientes():
        codigo = p.get("codigo_estudio")
        if not codigo:
            continue
        files = parse_service.find_patient_dicom_files(codigo)
        if not files:
            continue
        out.append({
            "codigo_estudio": codigo,
            "paciente_id": p.get("objectId"),
            "sitio_anatomico": p.get("sitio_anatomico"),
            "n_dicom": len(files),
        })
    return out


def list_subject_dicom_files(codigo_estudio: str) -> List[Dict[str, Any]]:
    """.dcm de un sujeto con los metadatos de PacienteArchivo (sin abrir el binario)."""
    files = parse_service.find_patient_dicom_files(codigo_estudio)
    return [
        {
            "file_id": d.get("objectId"),
            "paciente_id": d.get("paciente_id"),
            "codigo_estudio": d.get("codigo_estudio"),
            "grupo": d.get("grupo"),
            "categoria": d.get("categoria"),
            "nombre_original": d.get("nombre_original"),
            "storage_path": d.get("storage_path"),
            "size_bytes": d.get("size_bytes"),
            "created_at": d.get("created_at") or d.get("createdAt"),
        }
        for d in files
    ]


# ── Resolución de ruta local (path-safe) ─────────────────────────────────────


def _safe_path(storage_path: str) -> Path:
    """Resuelve `storage_path` bajo PATIENT_FILES_DIR rechazando traversal.

    El `storage_path` (p.ej. "TIBIA-.../us/imagenes/20260626_021500_1.dcm") proviene de
    Parse y NO es confiable: se rechazan `..` y backslashes, y se valida que la ruta
    resuelta quede DENTRO de PATIENT_FILES_DIR.
    """
    if (
        not storage_path
        or "\\" in storage_path
        or ".." in storage_path.replace("\\", "/").split("/")
    ):
        raise InvalidPatientPathError(f"storage_path inválido: {storage_path!r}")

    root = Path(PATIENT_FILES_DIR).resolve()
    candidate = (root / storage_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        raise InvalidPatientPathError(
            f"storage_path fuera de PATIENT_FILES_DIR: {storage_path!r}"
        )
    return candidate


def resolve_dicom_path(file_id: str) -> Tuple[Path, Dict[str, Any]]:
    """Dado un PacienteArchivo.objectId, devuelve (ruta_local_del_.dcm, doc_parse).

    El `doc_parse` se devuelve para que las etapas siguientes desnormalicen la
    procedencia (codigo_estudio, nombre_original, paciente_id…) en el job `src_`.

    Lanza PatientFileError si no existe en Parse, no tiene binario local, o no está
    en disco; InvalidPatientPathError si el storage_path es inseguro.
    """
    doc = parse_service.get_patient_file(file_id)
    if not doc:
        raise PatientFileError(f"PacienteArchivo no encontrado: {file_id}")
    storage_path = doc.get("storage_path")
    if not storage_path:
        raise PatientFileError(
            f"PacienteArchivo {file_id} sin binario local (¿adjunto remoto/por URL?)."
        )
    path = _safe_path(storage_path)
    if not path.exists() or not path.is_file():
        raise PatientFileError(f"Binario .dcm no encontrado en disco: {storage_path}")
    return path, doc
