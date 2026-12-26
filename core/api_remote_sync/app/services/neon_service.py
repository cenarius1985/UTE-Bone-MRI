"""
Cliente Neon Postgres (server-side) — reemplaza al cliente Convex.

La base remota de MRI-US migró de Convex a Neon Postgres (proyecto
`divine-dew-20326742`, tablas públicas `pacientes`, `campos_paciente` y
`paciente_archivos`). Este módulo replica la semántica de las funciones
Convex originales (upserts idempotentes, LWW por `updated_at`, acciones
'created'/'updated'/'skipped_older') sobre SQL directo:

  - Pacientes: upsert por `codigo_estudio` (índice único en Neon).
  - Campos dinámicos: upsert por `field_key` con last-write-wins por
    `updated_at` (TEXT ISO — comparación lexicográfica, igual que Convex).
  - Archivos: binarios en Neon Object Storage (S3-compatible, bucket
    privado `data`) vía URLs pre-firmadas; metadata en `paciente_archivos`
    con idempotencia por (codigo_estudio, grupo, categoria, nombre_original).

Los imports de `psycopg` y `boto3` son DIFERIDOS para no acoplar el
arranque del servicio (ni los tests) a la presencia de credenciales.
Las filas se devuelven con alias `_id` (y `storage_id`) para mantener
compatibilidad con el frontend, que consumía docs Convex.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import (
    NEON_S3_BUCKET,
    NEON_S3_ENDPOINT,
    NEON_S3_REGION,
)


class RemoteNotConfiguredError(Exception):
    """Se intentó usar Neon sin configuración (connection string) guardada."""


# Columnas escribibles de `pacientes` (sin id/origen/timestamps).
_PACIENTE_COLUMNS = [
    "codigo_estudio", "sitio_anatomico", "sexo", "edad", "peso_kg", "talla_cm",
    "imc", "nivel_deporte", "dias_ejercicio_semana", "horas_ejercicio_dia",
    "condicion_riesgo", "toma_farmaco", "fecha_adquisicion", "frax_score",
    "notas", "enlace", "pi_us", "pi_mri", "ct_th_us", "ct_th_mri",
    "t2_corto", "t2_largo", "pct_senal_corto", "pct_senal_largo",
    "campos_extra",
]

# Columnas escribibles de `campos_paciente` (sin id).
_CAMPO_COLUMNS = [
    "field_key", "label", "tipo_campo", "opciones", "unidad", "min", "max",
    "requerido", "orden", "seccion", "descripcion", "activo", "es_nucleo",
    "storage", "depende_de", "origen", "updated_at",
]

# Columnas escribibles de `paciente_archivos` (sin id/created_at).
_ARCHIVO_COLUMNS = [
    "codigo_estudio", "grupo", "categoria", "tipo", "nombre_original",
    "external_url", "storage_key", "extension", "mime_type", "size_bytes",
]


# ── Conexión ────────────────────────────────────────────────────────────────────

def _connect(dsn: str):
    """Abre una conexión psycopg3 (import diferido; tests lo monkeypatchean)."""
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(dsn, row_factory=dict_row, connect_timeout=15)


def _conn():
    """Abre la conexión usando la configuración guardada en Parse (o env)."""
    from app.services import config_service  # import diferido (evita ciclo)

    dsn, _host = config_service.get_connection()
    if not dsn:
        raise RemoteNotConfiguredError(
            "El respaldo remoto no está configurado (falta el connection string de Neon)."
        )
    return _connect(dsn)


def _require_config() -> None:
    """
    Guarda el contrato 422 del protocolo: TODA operación remota (incluida la
    pre-firma S3, que no toca la base) exige respaldo configurado.
    """
    from app.services import config_service

    dsn, _host = config_service.get_connection()
    if not dsn:
        raise RemoteNotConfiguredError(
            "El respaldo remoto no está configurado (falta el connection string de Neon)."
        )


def test_connection(dsn: str) -> Tuple[bool, str]:
    """
    Prueba la conexión a Neon Postgres ejecutando `SELECT 1`.

    Returns:
        (success, message)
    """
    try:
        conn = _connect(dsn)
    except ImportError as exc:
        return False, f"Driver Postgres no disponible: {exc}"
    except Exception as exc:
        return False, f"Connection string inválido o conexión fallida: {exc}"

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        return True, "Conexión Neon Postgres OK."
    except Exception as exc:
        return False, f"No se pudo consultar Neon Postgres (SELECT 1): {exc}."
    finally:
        conn.close()


# ── S3 (Neon Object Storage) — URLs pre-firmadas ────────────────────────────────

def _s3_client():
    """Cliente boto3 del bucket privado de Neon (import diferido)."""
    import boto3
    from botocore.config import Config

    from app.core.config import (
        NEON_S3_ACCESS_KEY_ID,
        NEON_S3_SECRET_ACCESS_KEY,
    )

    return boto3.client(
        "s3",
        endpoint_url=NEON_S3_ENDPOINT,
        region_name=NEON_S3_REGION,
        aws_access_key_id=NEON_S3_ACCESS_KEY_ID,
        aws_secret_access_key=NEON_S3_SECRET_ACCESS_KEY,
        # forcePathStyle: el cert del endpoint cubre *.storage.… (ver storage.ts de MRI-US)
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def _s3_presign_put(key: str, content_type: str, expires: int = 600) -> str:
    return _s3_client().generate_presigned_url(
        "put_object",
        Params={"Bucket": NEON_S3_BUCKET, "Key": key, "ContentType": content_type},
        ExpiresIn=expires,
    )


def _s3_presign_get(key: str, expires: int = 3600) -> str:
    return _s3_client().generate_presigned_url(
        "get_object",
        Params={"Bucket": NEON_S3_BUCKET, "Key": key},
        ExpiresIn=expires,
    )


def _s3_delete(key: str) -> None:
    _s3_client().delete_object(Bucket=NEON_S3_BUCKET, Key=key)


def _new_storage_key(extension: Optional[str]) -> str:
    """Clave nueva con uuid — misma convención que newKey() de MRI-US."""
    ext = (extension or "").lstrip(".")
    return f"paciente-archivos/{uuid.uuid4()}" + (f".{ext}" if ext else "")


# ── Helpers de filas ────────────────────────────────────────────────────────────

def _alias_id(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Añade `_id`/`storage_id` (aliases Convex) a una fila de Neon y normaliza
    `campos_extra`: psycopg puede devolver el jsonb como TEXTO según el path
    de conexión, y un str reventaba el updatePaciente local con 422
    ("campos_extra: Input should be a valid dictionary", 2026-09-21)."""
    if row is None:
        return None
    out = dict(row)
    out.setdefault("_id", out.get("id"))
    if "storage_key" in out:
        out.setdefault("storage_id", out.get("storage_key"))
    if isinstance(out.get("campos_extra"), str):
        try:
            parsed = json.loads(out["campos_extra"])
        except (ValueError, TypeError):
            parsed = None
        out["campos_extra"] = parsed if isinstance(parsed, dict) else {}
    return out


def _jsonb(value: Any):
    """Envuelve dicts/lists para columnas jsonb (psycopg no adapta dict directo)."""
    from psycopg.types.json import Json
    return Json(value)


# ── Pacientes ───────────────────────────────────────────────────────────────────

def upsert_paciente(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Escribe un paciente en Neon (`pacientes`) de forma idempotente por
    `codigo_estudio` (índice único). Igual que el patch de Convex, los campos
    en None NO se tocan en la actualización (ausencia ≠ null).
    `origen` es NOT NULL en Neon: se fija 'mri-us' en INSERT (valor histórico
    del upsert Convex) y no se modifica en UPDATE.
    """
    clean = {k: v for k, v in data.items() if v is not None and k in _PACIENTE_COLUMNS}
    if "campos_extra" in clean:
        clean["campos_extra"] = _jsonb(clean["campos_extra"])

    cols = list(clean.keys())
    placeholders = ["%s"] * len(cols)
    # Columnas a actualizar en conflicto: todas menos la clave de idempotencia.
    upd_cols = [c for c in cols if c != "codigo_estudio"]
    upd_set = ", ".join(f"{c} = EXCLUDED.{c}" for c in upd_cols) if upd_cols else ""

    sql = (
        f"INSERT INTO pacientes (id, origen, {', '.join(cols)}) "
        f"VALUES (%s, 'mri-us', {', '.join(placeholders)}) "
        f"ON CONFLICT (codigo_estudio) DO UPDATE "
        f"SET {upd_set}, updated_at = now() "
        f"RETURNING id, (xmax = 0) AS inserted"
        if upd_set else
        f"INSERT INTO pacientes (id, origen, {', '.join(cols)}) "
        f"VALUES (%s, 'mri-us', {', '.join(placeholders)}) "
        f"ON CONFLICT (codigo_estudio) DO NOTHING "
        f"RETURNING id, (xmax = 0) AS inserted"
    )
    params = [str(uuid.uuid4()), *clean.values()]

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
        conn.commit()

    if not row:  # DO NOTHING sin update set (solo codigo_estudio)
        return {"action": "updated", "id": None}
    action = "created" if row.get("inserted") else "updated"
    return {"action": action, "id": str(row["id"])}


def list_pacientes() -> List[Dict[str, Any]]:
    """Lista los pacientes remotos (para cargar el registro desde otro PC)."""
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM pacientes ORDER BY created_at DESC")
            rows = cur.fetchall()
    return [_alias_id(r) for r in rows]  # type: ignore[arg-type]


def get_paciente(codigo_estudio: str) -> Optional[Dict[str, Any]]:
    """Obtiene un paciente remoto por codigo_estudio (o None)."""
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM pacientes WHERE codigo_estudio = %s", (codigo_estudio,)
            )
            row = cur.fetchone()
    return _alias_id(row)


def delete_paciente(codigo_estudio: str) -> Dict[str, Any]:
    """Elimina un paciente remoto, sus adjuntos y sus binarios S3 por codigo_estudio."""
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT storage_key FROM paciente_archivos "
                "WHERE codigo_estudio = %s AND storage_key IS NOT NULL",
                (codigo_estudio,),
            )
            for row in cur.fetchall():
                _s3_delete(row["storage_key"])
            cur.execute(
                "DELETE FROM paciente_archivos WHERE codigo_estudio = %s",
                (codigo_estudio,),
            )
            cur.execute(
                "DELETE FROM pacientes WHERE codigo_estudio = %s RETURNING id",
                (codigo_estudio,),
            )
            row = cur.fetchone()
        conn.commit()
    return {"deleted": row is not None, "id": str(row["id"]) if row else None}


# ── Campos dinámicos del registro ───────────────────────────────────────────────

def campo_upsert(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Replica una definición de campo (`campos_paciente`). Idempotente por
    `field_key` con last-write-wins por `updated_at` (TEXT ISO): una versión
    más vieja responde action='skipped_older' y NO pisa.
    """
    clean = {k: v for k, v in data.items() if v is not None and k in _CAMPO_COLUMNS}

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, updated_at FROM campos_paciente WHERE field_key = %s",
                (clean["field_key"],),
            )
            existing = cur.fetchone()
            if existing and existing.get("updated_at") and clean["updated_at"] < existing["updated_at"]:
                return {"action": "skipped_older", "id": str(existing["id"])}

            cols = list(clean.keys())
            upd_cols = [c for c in cols if c != "field_key"]
            upd_set = ", ".join(f"{c} = EXCLUDED.{c}" for c in upd_cols)
            sql = (
                f"INSERT INTO campos_paciente (id, {', '.join(cols)}) "
                f"VALUES (%s, {', '.join(['%s'] * len(cols))}) "
                f"ON CONFLICT (field_key) DO UPDATE SET {upd_set} "
                f"RETURNING id, (xmax = 0) AS inserted"
            )
            cur.execute(sql, [str(uuid.uuid4()), *clean.values()])
            row = cur.fetchone()
        conn.commit()

    action = "created" if row and row.get("inserted") else "updated"
    return {"action": action, "id": str(row["id"]) if row else None}


def campo_list(solo_activos: bool = False) -> List[Dict[str, Any]]:
    """Lista las definiciones remotas ordenadas por `orden`."""
    sql = "SELECT * FROM campos_paciente"
    params: Tuple = ()
    if solo_activos:
        sql += " WHERE activo = TRUE"
    sql += " ORDER BY orden"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    return [_alias_id(r) for r in rows]  # type: ignore[arg-type]


def campo_toggle(field_key: str) -> Dict[str, Any]:
    """Activa/desactiva una definición remota."""
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE campos_paciente SET activo = NOT activo "
                "WHERE field_key = %s RETURNING *",
                (field_key,),
            )
            row = cur.fetchone()
        conn.commit()
    return _alias_id(row) or {}


# ── Archivos / adjuntos ─────────────────────────────────────────────────────────

def archivo_upload_url(
    codigo_estudio: str,
    extension: Optional[str] = None,
    content_type: Optional[str] = None,
) -> Dict[str, str]:
    """
    Genera una URL pre-firmada de SUBIDA (PUT) directa al bucket S3 de Neon
    Object Storage, más la `storage_key` nueva. El navegador hace PUT del
    binario a esa URL (sin pasar por el microservicio) y luego registra la
    metadata con `archivo_registrar` usando la storage_key.
    """
    _require_config()
    key = _new_storage_key(extension)
    url = _s3_presign_put(key, content_type or "application/octet-stream")
    return {"upload_url": url, "storage_key": key}


def archivo_registrar(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Registra (upsert) la metadata de un adjunto en `paciente_archivos`.
    Idempotente por (codigo_estudio, grupo, categoria, nombre_original):
    si ya existe, se actualiza y se borra el binario S3 anterior si cambió.
    """
    clean = {k: v for k, v in data.items() if v is not None and k in _ARCHIVO_COLUMNS}

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, storage_key FROM paciente_archivos "
                "WHERE codigo_estudio = %s AND grupo = %s AND categoria = %s "
                "AND nombre_original = %s",
                (
                    clean["codigo_estudio"], clean["grupo"], clean["categoria"],
                    clean["nombre_original"],
                ),
            )
            existing = cur.fetchone()
            if existing:
                old_key = existing.get("storage_key")
                new_key = clean.get("storage_key")
                if old_key and new_key and old_key != new_key:
                    _s3_delete(old_key)
                upd_cols = [c for c in clean if c not in (
                    "codigo_estudio", "grupo", "categoria", "nombre_original",
                )]
                if upd_cols:
                    sets = ", ".join(f"{c} = %s" for c in upd_cols)
                    cur.execute(
                        f"UPDATE paciente_archivos SET {sets} WHERE id = %s RETURNING id",
                        [*(clean[c] for c in upd_cols), existing["id"]],
                    )
                    row = cur.fetchone()
                else:
                    row = existing
                conn.commit()
                return {"action": "updated", "id": str(row["id"]) if row else None}

            cols = list(clean.keys())
            sql = (
                f"INSERT INTO paciente_archivos (id, {', '.join(cols)}) "
                f"VALUES (%s, {', '.join(['%s'] * len(cols))}) RETURNING id"
            )
            cur.execute(sql, [str(uuid.uuid4()), *clean.values()])
            row = cur.fetchone()
        conn.commit()
    return {"action": "created", "id": str(row["id"]) if row else None}


def archivo_list(
    codigo_estudio: str,
    grupo: Optional[str] = None,
    categoria: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Lista los adjuntos remotos de un paciente."""
    sql = "SELECT * FROM paciente_archivos WHERE codigo_estudio = %s"
    params: List[Any] = [codigo_estudio]
    if grupo:
        sql += " AND grupo = %s"
        params.append(grupo)
    if categoria:
        sql += " AND categoria = %s"
        params.append(categoria)
    sql += " ORDER BY created_at DESC"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            rows = cur.fetchall()
    return [_alias_id(r) for r in rows]  # type: ignore[arg-type]


def archivo_download_url(archivo_id: str) -> Optional[Dict[str, Any]]:
    """
    Devuelve {tipo, url} para descargar/abrir un adjunto remoto. Para
    'upload', URL pre-firmada del objeto S3; para 'url'/'drive', el enlace
    externo tal cual. None si el doc no existe.
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tipo, external_url, storage_key FROM paciente_archivos WHERE id = %s",
                (archivo_id,),
            )
            row = cur.fetchone()
    if not row:
        return None
    if row["tipo"] in ("url", "drive"):
        return {"tipo": row["tipo"], "url": row.get("external_url")}
    if not row.get("storage_key"):
        return {"tipo": "upload", "url": None}
    return {"tipo": "upload", "url": _s3_presign_get(row["storage_key"])}


def archivo_eliminar(archivo_id: str) -> Dict[str, Any]:
    """Elimina un adjunto remoto y su binario S3 si es upload."""
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM paciente_archivos WHERE id = %s RETURNING storage_key",
                (archivo_id,),
            )
            row = cur.fetchone()
        conn.commit()
    if row and row.get("storage_key"):
        _s3_delete(row["storage_key"])
    return {"deleted": row is not None, "id": archivo_id}
