"""Tests de la estrategia 'url' en PacienteArchivo (Etapa 1, local)."""

import pytest

from app.services import patient_files_service as svc


# ── Derivación de extensión desde URL ────────────────────────────────────────

@pytest.mark.parametrize("url,expected", [
    ("https://x.com/a/b.JPG?token=1", "jpg"),     # whitelist + querystring + mayúsculas
    ("https://x.com/informe.pdf", "pdf"),
    ("https://x.com/raw.dat", "dat"),
    ("https://x.com/a.zip", None),                 # fuera de whitelist
    ("https://x.com/sin_extension", None),
])
def test_extension_from_url(url, expected):
    assert svc._extension_from_url(url) == expected


# ── Validación http(s):// ─────────────────────────────────────────────────────

@pytest.mark.parametrize("bad", ["ftp://h/x", "/relativo", "javascript:alert(1)", "", "  "])
def test_add_file_url_rechaza_no_http(bad):
    with pytest.raises(ValueError):
        svc.add_file_url("pid", "COD", "mri", "otros", bad)


# ── Registro de un adjunto por URL (sin Parse → modo offline) ──────────────────

def test_add_file_url_offline_construye_metadata(monkeypatch):
    # Forzar 'no configurado' para no tocar Parse y ejercitar la rama offline.
    monkeypatch.setattr(svc, "_is_configured", lambda: False)

    meta = svc.add_file_url(
        "pid", "COD-1", "us", "datos_crudos",
        "https://servidor.com/carpeta/estudio.dcm",
    )
    assert meta.tipo == "url"
    assert meta.external_url == "https://servidor.com/carpeta/estudio.dcm"
    assert meta.extension == "dcm"               # derivada de la URL
    assert meta.nombre_original == "estudio.dcm"  # derivado del último segmento
    assert meta.storage_path is None              # url no toca disco
    assert meta.size_bytes is None


def test_add_file_url_nombre_explicito(monkeypatch):
    monkeypatch.setattr(svc, "_is_configured", lambda: False)
    meta = svc.add_file_url(
        "pid", "COD-1", "mri", "otros",
        "https://h.com/x", nombre="Mi enlace",
    )
    assert meta.nombre_original == "Mi enlace"
    assert meta.tipo == "url"
    assert meta.extension is None                  # 'x' no está en whitelist


def test_upload_metadata_marca_tipo_upload(monkeypatch):
    """Los adjuntos por archivo conservan tipo='upload' (no regresión)."""
    monkeypatch.setattr(svc, "_is_configured", lambda: False)
    meta = svc.save_file_metadata(
        "pid", "COD-1", "mri", "imagenes", "foto.png",
        "COD-1/mri/imagenes/foto.png", "png", "image/png", 1234,
    )
    assert meta.tipo == "upload"
    assert meta.storage_path == "COD-1/mri/imagenes/foto.png"
    assert meta.external_url is None
