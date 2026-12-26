"""
Tests de estructura del bootstrapping (Etapa 1).

Verifica:
- Carpetas y `__init__.py` en su sitio.
- Archivos científicos en `src/` son IDÉNTICOS byte a byte a los originales
  de `core/api_modelo_tricomponente/src/` (política de C-V literal).
- `Dockerfile`, `requirements.txt`, `main.py` están presentes.
"""

import hashlib
from pathlib import Path

import pytest


# Raíces:
#   tests-code/modulo_mapa_t2/test_estructura.py
#     parents[0] = modulo_mapa_t2/
#     parents[1] = tests-code/
#     parents[2] = api_mapas_t2/  ← CORE
#     parents[3] = core/
#     parents[4] = repo root      ← REPO_ROOT
CORE = Path(__file__).resolve().parents[2]
REPO_ROOT = Path(__file__).resolve().parents[4]
TRICOMP = REPO_ROOT / "core" / "api_modelo_tricomponente"


# ── Estructura mínima ─────────────────────────────────────────────────────────

REQUIRED_DIRS = [
    "app",
    "app/api",
    "app/api/routes",
    "app/core",
    "app/schemas",
    "app/services",
    "src",
    "tests-code/modulo_mapa_t2",
]


@pytest.mark.parametrize("rel", REQUIRED_DIRS)
def test_directory_exists(rel: str):
    path = CORE / rel
    assert path.is_dir(), f"Carpeta requerida ausente: {path}"


REQUIRED_INIT_PY = [
    "app/__init__.py",
    "app/api/__init__.py",
    "app/api/routes/__init__.py",
    "app/core/__init__.py",
    "app/schemas/__init__.py",
    "app/services/__init__.py",
]


@pytest.mark.parametrize("rel", REQUIRED_INIT_PY)
def test_init_py_exists(rel: str):
    path = CORE / rel
    assert path.is_file(), f"__init__.py ausente: {path}"


REQUIRED_FILES = [
    "app/main.py",
    "app/core/config.py",
    "main.py",
    "Dockerfile",
    "requirements.txt",
]


@pytest.mark.parametrize("rel", REQUIRED_FILES)
def test_required_file_exists(rel: str):
    path = CORE / rel
    assert path.is_file(), f"Archivo requerido ausente: {path}"


# ── Archivos científicos copiados verbatim desde tricomponente ────────────────
#
# Decisión del usuario (sesión 2026-05-19):
#   * `relajacionTransversalTri.py` se ELIMINÓ del core api_mapas_t2 — el
#     pipeline pixel-wise nunca lo importó y su presencia inducía a errores de
#     lectura de código. El modelo 3-componentes vive sólo en api_modelo_tricomponente.
#   * `relajacionTransversalMono.py` se ENRIQUECIÓ con un modelo mono Rician +
#     contaminación partial-volume de grasa a 0.55 T (Δf=82 Hz, T2_fat=80 ms).
#     Diverge intencionalmente del original — no exigir byte-identidad.
#
# Estos dos archivos por lo tanto NO aparecen en la lista de C-V verificada.
SCIENTIFIC_FILES_CV = [
    "alineacion_imagenes.py",
    "dicom_converter.py",
    "extraerRoi.py",
    "utils_relajacion.py",
    "roi_utils.py",
]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("filename", SCIENTIFIC_FILES_CV)
def test_scientific_file_is_byte_identical_to_tricomponent(filename: str):
    """
    Política de independencia: los archivos en `core/api_mapas_t2/src/` deben
    ser BYTE A BYTE idénticos a los de tricomponente. Si difieren, hay desviación
    de política o alguien editó la copia (los cores no se sincronizan).

    NOTA: `relajacionTransversalTri.py` y `relajacionTransversalMono.py` están
    EXCLUIDOS — fueron modificados a propósito (eliminación de tri-componente y
    enriquecimiento con modelo mono+grasa, respectivamente).
    """
    src_new = CORE / "src" / filename
    src_orig = TRICOMP / "src" / filename

    assert src_new.is_file(), f"Archivo copiado ausente: {src_new}"
    assert src_orig.is_file(), f"Origen ausente en tricomponente: {src_orig}"
    assert _sha256(src_new) == _sha256(src_orig), (
        f"Diferencia byte a byte detectada en {filename}. "
        f"La copia en api_mapas_t2/src/ debe ser idéntica al original."
    )


def test_tri_component_module_is_removed():
    """
    El archivo `relajacionTransversalTri.py` fue eliminado intencionalmente
    de api_mapas_t2/src/ — el modelo 3-componentes vive sólo en
    api_modelo_tricomponente y nunca fue usado por el pipeline pixel-wise.
    """
    tri_path = CORE / "src" / "relajacionTransversalTri.py"
    assert not tri_path.exists(), (
        f"El archivo tri-componente debe haber sido eliminado: {tri_path}. "
        "Si volvió a copiarse desde tricomponente, removerlo manualmente."
    )


def test_mono_model_exposes_fat_contamination_api():
    """
    Verifica que el modelo mono enriquecido expone la API de contaminación
    partial-volume de grasa esperada (constantes físicas + método de ajuste).
    """
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_rtm_under_test",
        CORE / "src" / "relajacionTransversalMono.py",
    )
    rtm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rtm)

    # Constantes físicas 0.55 T
    assert rtm.WATER_FAT_OFFSET_HZ_055T == 82.0
    assert abs(rtm.SIGNAL_CANCELLATION_FIRST_MS - 6.1) < 0.05
    assert rtm.T2_FAT_MARROW_055T_US == 80_000.0

    # Métodos en la clase
    cls = rtm.RelajacionTransversalMono
    assert hasattr(cls, "ajustar_modelo_mono_grasa_rician")
    assert hasattr(cls, "modelo_mono_grasa")


def test_no_code_example_imports():
    """
    El nuevo core no debe referenciar la carpeta heredada en imports/strings.
    Esa carpeta es referencia histórica y será eliminada — un import desde
    ella romperá el build.

    Detecta sólo imports reales (líneas que empiezan con `import` o `from`)
    para no producir falsos positivos en comentarios o docstrings.
    """
    import re

    self_path = Path(__file__).resolve()
    # Buscar tanto el nombre real con guión como su variante Python con underscore
    forbidden_pattern = re.compile(
        r"^\s*(?:from|import)\s+(?:code[-_]example|src\.code[-_]example)",
        re.MULTILINE,
    )

    offenders = []
    for py in CORE.rglob("*.py"):
        if "code-example" in py.parts:
            continue  # los archivos heredados pueden referenciarse entre ellos
        if py.resolve() == self_path:
            continue  # excluir este propio test
        text = py.read_text(encoding="utf-8", errors="ignore")
        if forbidden_pattern.search(text):
            offenders.append(str(py.relative_to(CORE)))
    assert not offenders, (
        "Imports a code-example/ detectados en:\n  " + "\n  ".join(offenders)
    )


# ── Sanity check del Dockerfile ──────────────────────────────────────────────

def test_dockerfile_exposes_8003():
    dockerfile = (CORE / "Dockerfile").read_text(encoding="utf-8")
    assert "EXPOSE 8003" in dockerfile, "El Dockerfile debe exponer el puerto 8003."


def test_dockerfile_installs_hmrgc():
    dockerfile = (CORE / "Dockerfile").read_text(encoding="utf-8")
    # Debe instalar `git` (requerido por pip install git+...) y verificar hmrGC en build
    assert "git" in dockerfile, "Dockerfile debe instalar git (para pip git+)."
    assert "hmrGC" in dockerfile, "Dockerfile debe verificar el import de hmrGC en build."


def test_requirements_includes_hmrgc_and_pymaxflow():
    req = (CORE / "requirements.txt").read_text(encoding="utf-8")
    assert "fieldmapping-hmrGC" in req, "requirements.txt debe incluir el repo de hmrGC."
    assert "PyMaxflow" in req, "requirements.txt debe incluir PyMaxflow (dep de hmrGC)."
    assert "fastapi" in req
    assert "opencv-python-headless" in req
