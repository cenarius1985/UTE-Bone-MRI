"""
Tests de configuración (Etapa 1).

Verifica que `app.core.config` expone las constantes documentadas con
los defaults correctos: puerto 8003, prefijo /api/v1, paths /results y
/mapas_t2_analysis, colecciones Parse, etc.
"""

import sys
from pathlib import Path

import pytest


# Asegurar que `app.core.config` es importable cuando se corre fuera del contenedor
CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


def test_config_module_imports():
    from app.core import config  # noqa: F401


def test_api_prefix_is_v1():
    from app.core.config import API_PREFIX

    assert API_PREFIX == "/api/v1"


def test_default_port_is_8003():
    """8003 evita colisión con tricomponent-api (8002), sequence-api (8001),
    reconstruction-api (8000)."""
    from app.core.config import PORT

    # PORT puede venir de env var en tests CI — sólo validamos que sea un int válido
    assert isinstance(PORT, int)
    # Default documentado
    import os
    if "API_PORT" not in os.environ:
        assert PORT == 8003, f"Puerto por defecto esperado 8003, got {PORT}"


def test_paths_documented():
    """
    Verifica que las constantes existen y son strings no vacíos. No verificamos
    el valor literal porque conftest.py monkeypatchea `RESULTS_DIR` y `MAPAS_T2_DIR`
    a tmp dirs durante la sesión (necesario para que los services capturen el path
    correcto antes de los imports cacheados).
    """
    from app.core.config import RESULTS_DIR, MAPAS_T2_DIR

    assert isinstance(RESULTS_DIR, str) and RESULTS_DIR
    assert isinstance(MAPAS_T2_DIR, str) and MAPAS_T2_DIR


def test_parse_class_names():
    from app.core.config import (
        PARSE_CLASS_T2MAP,
        PARSE_CLASS_WF,
        PARSE_CLASS_SEGMENTATION,
    )

    assert PARSE_CLASS_T2MAP == "MapasT2"
    assert PARSE_CLASS_WF == "SeparacionAguaGrasa"
    assert PARSE_CLASS_SEGMENTATION == "SegmentacionCortical"


def test_valid_algorithms_and_image_types():
    from app.core.config import VALID_ALGORITHMS, VALID_IMAGE_TYPES

    assert VALID_ALGORITHMS == {"cs","rss","sense","m1","m2","m3","m4","control",
                                "w4d","uniform","weighted","fisher","fft","mrireco"}
    # Magnitude obligatorio; los demás soportados por simetría con tricomponent
    assert "magnitude" in VALID_IMAGE_TYPES


def test_timezone_is_set():
    from app.core.config import TIMEZONE

    # pytz timezone object
    assert TIMEZONE is not None
    assert str(TIMEZONE) == "America/Santiago"
