"""
Servicio de separación agua/grasa con hmrGC (Etapa 6).

Implementación FRESCA — importa `hmrGC.dixon_imaging.MultiEcho` desde el pip
oficial. NO toca `core/api_mapas_t2/code-example/`.

Pipeline (13 pasos, según doc Etapa 6):
  1. Validar segmentation_id + cargar mask_cortical (∪ marrow si pedido)
  2. Cargar serie multi-eco de `numpy/complex_fase_alineadas/` — COMPLEJA, con fase
  3. Dejar por escrito qué entró a hmrGC para la metadata
  4. Extraer vector TE
  5. Reordenar (Nx, Ny, 1, Ne) para hmrGC
  6. Configurar params (FatModel Karampinos 6-picos)
  7. Ejecutar hmrGC
  8. Re-squeeze a (Ny, Nx)
  9. Generar series water-only / fat-only del modelo de señal
 10. Guardar cada eco dos veces: `.npy` float32 (lo que consume el ajuste T2*)
     y PNG 16-bit con normalización GLOBAL (sólo para ver)
 11. Guardar .npy de los mapas + previews + `series.json` (TE y procedencia)
 12. Generar collage diagnóstico (6.b)
 13. metadata.json + actualizar job

QUÉ ENTRA A hmrGC Y QUÉ SALE DE ÉL
----------------------------------
Entran los ECOS COMPLEJOS de la reconstrucción, tal como salieron del
reconstructor, con su fase: `numpy/complex_fase_alineadas/`. Los escribe la
alineación (Etapa 3) aplicando a la parte real y a la imaginaria, por separado,
la misma corrección que los PNG. Ningún PNG participa: además de cuantizado,
el PNG lleva un factor de escala distinto por eco, que aplana el decaimiento.

Hasta acá entraba sólo la magnitud del PNG, con fase 0. Sin fase, el modelo
distingue mal el agua de la grasa: en el piloto, la fracción de grasa de la
médula salía en ~8 % (con la fase, 87 %). `metadata.input.entrada_hmrgc` dice
cuál de las dos cosas entró en cada separación.

Las series separadas que salen de aquí NO son ecos medidos: se reconstruyen con
el modelo de señal de hmrGC evaluado en cada TE, con UN SOLO R2* por píxel —el
del mapa R2* de hmrGC— común al agua y a la grasa. Un ajuste mono sobre ellas no
mide un T2* independiente de cada componente (ver `fuente_datos.NOTA_R2_COMPARTIDO`).

Qué tan bien ese modelo explica los ecos medidos queda medido en
`residuo_ajuste.npy` y en `stats.residuo_por_eco`: la fracción de la energía de
cada eco que el ajuste deja sin explicar.

Restricciones:
- `from hmrGC.dixon_imaging import MultiEcho` — paquete pip, NUNCA code-example/
- Normalización GLOBAL en los PNG water/fat-only (preserva decaimiento T2*)
- Modelo de grasa Karampinos hard-codeado (6 picos)
- Salida en {MAPAS_T2_DIR}/{date}/{folder}/{wf_id}/ (jerárquico)
- No modifica RESULTS_DIR
"""

import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from app.core.config import (
    MAPAS_T2_DIR, RESULTS_DIR, TIMEZONE, VALID_ALGORITHMS, VALID_IMAGE_TYPES,
)
from app.core.storage import build_job_path, public_file_url, resolve_job_path
from app.core.wf_job_manager import WFJobManager, wf_job_manager
from app.services.alignment_service import SUBTIPO_COMPLEJO_CON_FASE
from app.services.collage_service import generate_wf_collage
from app.services.encuadre import (
    ENCUADRE_MASCARA,
    recorte_como_dict,
    recorte_de_mascara,
    recorte_de_segmentacion,
)
from app.services.fuente_datos import (
    describir_fuente,
    escribir_descriptor_serie,
    modelo_de_serie_separada,
)
from app.services.image_io_service import (
    compute_global_range,
    save_pdff_png,
    save_png16_global,
)


logger = logging.getLogger(__name__)


# ── Modelo de grasa Karampinos (6 picos) ─────────────────────────────────────
# Pesos relativos para hueso cortical. NO se modifica sin validación.
_FAT_FREQS_PPM = np.array([-3.80, -3.40, -2.60, -1.94, -0.39, 0.60], dtype=float)
_FAT_REL_AMPS_RAW = np.array([0.087, 0.693, 0.128, 0.004, 0.039, 0.048], dtype=float)
_FAT_REL_AMPS = _FAT_REL_AMPS_RAW / _FAT_REL_AMPS_RAW.sum()  # normalizado a suma=1

# Mínimo de vóxeles en la máscara para ejecutar hmrGC. Con 1 vóxel la librería
# lanza `TypeError: len() of unsized object`; por debajo de este umbral el
# graph-cut no produce resultados fiables.
_MIN_MASK_VOXELS = 10


# ── Errores ───────────────────────────────────────────────────────────────────


class WFError(Exception):
    pass


class WFAlignedNotFoundError(WFError):
    pass


class WFSegmentationNotFoundError(WFError):
    pass


class WFImportError(WFError):
    """hmrGC no instalado — el contenedor lo trae vía requirements.txt."""


# ── Helpers ──────────────────────────────────────────────────────────────────


def _validate_path_components(date: str, folder: str, algorithm: str, image_type: str) -> None:
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        raise ValueError(f"Formato de fecha inválido: {date}")
    if "/" in folder or "\\" in folder or ".." in folder:
        raise ValueError(f"Nombre de carpeta inválido: {folder}")
    if algorithm.lower() not in VALID_ALGORITHMS:
        raise ValueError(f"Algoritmo inválido: {algorithm}")
    if image_type.lower() not in VALID_IMAGE_TYPES:
        raise ValueError(f"Tipo de imagen inválido: {image_type}")


#: Carpeta, dentro de `only_water/` y `only_fat/`, de la copia COMPLEJA de cada
#: eco. Va en una subcarpeta para que el `*.npy` de la carpeta raíz —el que lee
#: el ajuste T2*— siga siendo sólo la magnitud.
CARPETA_SERIE_COMPLEJA = "complejo"


def _carpeta_serie_compleja(date: str, folder: str, algorithm: str) -> Path:
    """`numpy/complex_fase_alineadas/`: los ecos complejos de la reconstrucción,
    con su fase, alineados. Es lo único que entra a hmrGC."""
    return (
        Path(RESULTS_DIR) / date / folder / algorithm.lower() / "numpy"
        / f"{SUBTIPO_COMPLEJO_CON_FASE}_alineadas"
    )


# Patrones de extracción de TE — `TE(\d+)us` PRIORITARIO para evitar que
# `TE_?(\d+)` capture el `2` de `UTE2DCS` antes de llegar a `TE20us`.
_TE_PATTERNS = [
    re.compile(r"TE(\d+)us", re.IGNORECASE),
    re.compile(r"_(\d+)_US", re.IGNORECASE),
    re.compile(r"_(\d+)US[_\.]", re.IGNORECASE),
    re.compile(r"TE_?(\d+)", re.IGNORECASE),
    re.compile(r"echo_?(\d+)", re.IGNORECASE),
]


def _extract_te_us(filename: str) -> Optional[float]:
    for pat in _TE_PATTERNS:
        m = pat.search(filename)
        if m:
            return float(m.group(1))
    return None


def _load_signal_stack(
    date: str, folder: str, algorithm: str, image_type: str
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, Dict[str, Any]]:
    """
    Retorna (S_complex (Ne,Ny,Nx) complex64, TE_s (Ne,), anatomy_first uint16,
    entrada).

    LO QUE ENTRA ES LA SERIE COMPLEJA, CON FASE. Se lee de
    `numpy/complex_fase_alineadas/`, que escribe la alineación (Etapa 3), y de
    ningún otro sitio: si falta, se dice y no se sigue. No hay recorrido por PNG.

    `entrada` describe lo que va a hmrGC: de dónde salió y con qué.

    `image_type` no decide qué se lee —la fase es única y no depende del tipo de
    imagen—; se valida igual porque forma parte de la ruta del estudio.

    `anatomy_first` es el módulo del primer eco llevado a cuentas uint16, para
    VER. No entra a hmrGC.
    """
    serie_dir = _carpeta_serie_compleja(date, folder, algorithm)
    if not serie_dir.exists() or not any(serie_dir.glob("*.npy")):
        raise WFAlignedNotFoundError(
            f"Falta la serie compleja alineada con fase: `{serie_dir}`. "
            "hmrGC sólo trabaja con los ecos complejos (.npy) de la "
            "reconstrucción; los PNG no entran. Esa carpeta se escribe en la "
            "alineación (Etapa 3): repetir POST /api/v1/align y volver a lanzar "
            "la separación."
        )

    ficheros: List[Path] = []
    te_list: List[float] = []
    for p in sorted(serie_dir.glob("*.npy")):
        te = _extract_te_us(p.name)
        if te is not None:
            ficheros.append(p)
            te_list.append(te)

    if len(ficheros) < 4:
        raise WFError(
            f"hmrGC requiere ≥4 TEs distintos (encontrados: {len(te_list)})"
        )

    # Orden estable: un protocolo repetido deja dos adquisiciones con el mismo
    # TE y ambas son puntos del ajuste, en el orden en que fueron adquiridas.
    orden = np.argsort(te_list, kind="stable")
    ecos: List[np.ndarray] = []
    forma: Optional[Tuple[int, ...]] = None
    for i in orden:
        p = ficheros[i]
        datos = np.load(str(p))
        if not np.iscomplexobj(datos):
            raise WFError(
                f"El eco {p.name} de `{serie_dir}` no es complejo "
                f"(dtype={datos.dtype}): sin fase no hay separación agua/grasa."
            )
        if datos.ndim != 2:
            # Sin esto, archivos de forma igual pero que no son imágenes (un
            # escalar por eco, por ejemplo) pasan el control de forma y el job
            # muere más adelante con un error que no dice cuál es el problema.
            raise WFError(
                f"El eco {p.name} tiene {datos.ndim} dimensiones (forma "
                f"{datos.shape}) y no es una imagen 2D: no hay separación "
                "agua/grasa posible."
            )
        if forma is None:
            forma = datos.shape
        elif datos.shape != forma:
            raise WFError(
                f"El eco {p.name} mide {datos.shape} y el primero {forma}: no se "
                "pueden apilar."
            )
        if not bool(np.all(np.isfinite(datos))):
            raise WFError(f"El eco {p.name} tiene valores NaN o infinitos.")
        ecos.append(np.asarray(datos, dtype=np.complex64))

    S_complex = np.stack(ecos, axis=0)                 # (Ne, Ny, Nx)
    te_us = np.array([te_list[i] for i in orden], dtype=np.float64)

    # Energía que está en la parte imaginaria, sobre la total. Vale 0 si lo
    # leído fuera sólo magnitud, así que delata una serie sin fase.
    energia = float(np.mean(np.abs(S_complex) ** 2)) if S_complex.size else 0.0
    parte_imaginaria = (
        float(np.sqrt(np.mean(S_complex.imag ** 2)) / np.sqrt(energia))
        if energia > 0 else 0.0
    )

    primero = np.abs(S_complex[0]).astype(np.float64)
    maximo = float(primero.max()) if primero.size else 0.0
    if maximo > 0:
        primero = primero * (50_000.0 / maximo)
    anatomy_first = np.clip(primero, 0, 65535).astype(np.uint16)

    fuente = describir_fuente(serie_dir)
    entrada: Dict[str, Any] = {
        "tipo": "complejo",
        "formato": fuente["formato"],
        "carpeta": str(serie_dir),
        "archivos": [ficheros[i].name for i in orden],
        "n_archivos": len(ficheros),
        "dtype": "complex64",
        "parte_imaginaria": round(parte_imaginaria, 6),
        "fase_preservada": True,
        "decaimiento_intacto": fuente["decaimiento_intacto"],
        "nota": (
            "A hmrGC entran los ecos complejos de la reconstrucción (.npy, con "
            "la fase con la que salieron del reconstructor), alineados con la "
            "misma corrección que las magnitudes. Ningún PNG participa: además "
            "de cuantizado, lleva un factor de escala distinto por eco que "
            "aplana el decaimiento."
        ),
    }

    return S_complex, te_us * 1e-6, anatomy_first, entrada   # TE en segundos


def _load_hmrgc_mask(
    segmentation_id: str,
    image_shape: Tuple[int, int],
    include_marrow: bool,
) -> np.ndarray:
    """Combina mask_cortical (∪ marrow si pedido) para restringir hmrGC."""
    seg_dir = resolve_job_path(segmentation_id)
    if seg_dir is None:
        raise WFSegmentationNotFoundError(
            f"Segmentación '{segmentation_id}' no encontrada en {MAPAS_T2_DIR}"
        )
    cort_path = seg_dir / "mask_cortical.npy"
    if not cort_path.exists():
        raise WFSegmentationNotFoundError(
            f"mask_cortical.npy no existe en {seg_dir}"
        )
    mask_cortical = np.load(cort_path).astype(bool)
    if mask_cortical.shape != image_shape:
        raise WFError(
            f"mask_cortical shape={mask_cortical.shape} != imagen {image_shape}."
        )
    mask = mask_cortical
    if include_marrow:
        mar_path = seg_dir / "mask_marrow.npy"
        if mar_path.exists():
            mask_marrow = np.load(mar_path).astype(bool)
            mask = mask_cortical | mask_marrow

    # hmrGC revienta con `TypeError: len() of unsized object` cuando la máscara
    # tiene exactamente 1 vóxel: en graph_cut.set_coordinate_information() hace
    # `np.squeeze(np.argwhere(mask_1d))`, que con 1 vóxel colapsa a un escalar 0-d
    # y luego `len()` falla. Validamos aquí para dar un error claro en vez de un
    # TypeError críptico de la librería. Un graph-cut con poquísimos vóxeles
    # tampoco produce nada útil, de ahí el mínimo > 1.
    n_voxels = int(np.count_nonzero(mask))
    if n_voxels < _MIN_MASK_VOXELS:
        raise WFError(
            f"Máscara degenerada: {n_voxels} vóxel(es) seleccionados "
            f"(mínimo {_MIN_MASK_VOXELS}). hmrGC necesita una región con "
            f"suficientes vóxeles para el graph-cut. Revisa la segmentación "
            f"'{segmentation_id}'."
        )
    return mask


def _run_julia(s, mask, te, *, field_strength_T, center_freq_Hz, r2s_correction,
               engine, regularization=1.0):
    """Use hmrGC multi-resolution candidates and solve each graph in Julia."""
    if engine not in ("julia_cpu", "julia_cuda"):
        raise WFError("Motor Dixon desconocido")
    if not 0 < regularization <= 10:
        raise WFError("Regularizacion invalida")
    return _run_hmrgc(s, mask, te, field_strength_T, center_freq_Hz, r2s_correction,
                      graph_backend=engine[6:], regularization=regularization)


def _single_scale(s, mask, te, *, field_strength_T, center_freq_Hz, r2s_correction,
                  engine, regularization=0.01):
    """Previous single-grid experiment, retained for ablation only."""
    from app.core.julia_worker import execute
    if center_freq_Hz is not None and not np.isclose(center_freq_Hz, 42.577e6 * field_strength_T):
        raise WFError("Dixon Julia requiere la frecuencia nominal del campo")
    hz = _FAT_FREQS_PPM * (42.57747892 * field_strength_T)
    spectrum = np.exp(2j*np.pi*np.outer(te, hz)) @ _FAT_REL_AMPS
    y = np.ascontiguousarray(s[:, mask].T, dtype=np.complex128)
    coords = np.argwhere(mask)
    data = np.r_[len(te), len(coords), regularization, int(r2s_correction), te,
                 spectrum.view(np.float64), coords.ravel(), y.view(np.float64).ravel()]
    out = execute("dixon-"+engine[6:], data, 7*len(coords)).reshape(-1, 7)
    if not np.isfinite(out).all():
        raise WFError("Resultado Dixon no finito")
    def plane(values, dtype=np.float32):
        a = np.zeros(mask.shape, dtype=dtype)
        a[mask] = values
        return a
    distinct = np.unique(out[:, 5])
    grid = {"motor": engine, "r2s_rango_s_inv": [0., 500.], "r2s_paso_s_inv": 2.,
            "campo_rango_hz": [-150., 150.], "campo_paso_hz": 2.,
            "n_nodos_r2s": 251, "n_valores_distintos": len(distinct),
            "t2_min_representable_ms": 2., "t2_max_representable_ms": 500.,
            "r2s_valores_presentes_s_inv": distinct.tolist(), "distancia_max_a_nodo": 0.}
    return (plane(out[:, 0]+1j*out[:, 1], np.complex64),
            plane(out[:, 2]+1j*out[:, 3], np.complex64),
            plane(out[:, 4]), plane(out[:, 5]), plane(out[:, 6]), grid)


def _run_hmrgc(
    S_complex: np.ndarray,           # (Ne, Ny, Nx)
    mask_2d: np.ndarray,              # (Ny, Nx) bool
    TE_s: np.ndarray,
    field_strength_T: float,
    center_freq_Hz: Optional[float],
    r2s_correction: bool,
    *, graph_backend=None, regularization=1.,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, Dict[str, Any]]:
    """
    Ejecuta hmrGC y devuelve (W, F, df_hz, R2s, PDFF, rejilla) — los cinco mapas
    (Ny, Nx) float32 / complex64, y los hechos de la rejilla discreta sobre la
    que hmrGC resuelve el R2*.

    Import LAZY de la librería: si no está instalada (entorno de desarrollo
    Windows local), se lanza WFImportError con mensaje claro. En el contenedor
    está instalada vía requirements.txt.
    """
    try:
        from hmrGC.dixon_imaging import MultiEcho   # type: ignore[import-not-found]
    except ImportError as exc:
        raise WFImportError(
            "hmrGC no instalado. En el contenedor está disponible vía pip "
            "(`fieldmapping-hmrGC@main` en requirements.txt). Para uso local "
            "instalar con: pip install git+https://github.com/BMRRgroup/fieldmapping-hmrGC"
        ) from exc

    Ne, Ny, Nx = S_complex.shape

    # Reordenar para hmrGC: (Ne, Ny, Nx) → (Nx, Ny, 1, Ne)
    S_hmrgc = np.transpose(S_complex, (2, 1, 0))[:, :, np.newaxis, :]
    # mask (Ny, Nx) → (Nx, Ny, 1)
    mask_hmrgc = mask_2d.T[:, :, np.newaxis]

    f0 = float(center_freq_Hz) if center_freq_Hz is not None else 42.577e6 * float(field_strength_T)
    params = {
        "TE_s": TE_s.astype(float),
        "centerFreq_Hz": f0,
        "fieldStrength_T": float(field_strength_T),
        "voxelSize_mm": [1.0, 1.0, 1.0],
        "FatModel": {
            "freqs_ppm": _FAT_FREQS_PPM,
            "relAmps":   _FAT_REL_AMPS,
        },
    }

    layers = []
    if graph_backend:
        from .graph_multires import multiresolution
        MultiEcho = multiresolution(MultiEcho, graph_backend, regularization, layers)
    g = MultiEcho(S_hmrgc, mask_hmrgc, params)
    g.verbose = False
    g.r2star_correction = bool(r2s_correction)
    g.perform()

    def _sq(arr):
        return np.squeeze(arr).T   # (Nx, Ny, 1) → (Ny, Nx)

    W = _sq(g.images["water"]).astype(np.complex64)
    F = _sq(g.images["fat"]).astype(np.complex64)
    df = _sq(g.fieldmap).astype(np.float32)
    R2s = _sq(g.r2starmap).astype(np.float32)
    pdff_field = g.images.get("fatFraction_percent")
    if pdff_field is not None:
        PDFF = _sq(pdff_field).astype(np.float32)
    else:
        PDFF = (np.abs(F) / (np.abs(W) + np.abs(F) + 1e-8)) * 100.0
        PDFF = PDFF.astype(np.float32)

    grid = _rejilla_hmrgc(g, R2s, mask_2d)
    if graph_backend:
        if len(layers) != 3:
            raise WFError("Expected three field resolutions")
        grid.update(graph_backend=graph_backend, graph_layers=layers)
    return W, F, df, R2s, PDFF, grid


def _rejilla_hmrgc(g: Any, R2s: np.ndarray, mask_2d: np.ndarray) -> Dict[str, Any]:
    """
    La rejilla de R2* con la que trabaja hmrGC, leída del objeto tras `perform()`.

    hmrGC resuelve el R2* por graph-cut sobre valores discretos (por defecto de 0
    a 500 s⁻¹, paso 2 s⁻¹). Eso tiene dos consecuencias que hay que poder ver al
    leer un mapa T2* derivado, y por eso viajan con el resultado:

      · el R2* sólo puede tomar valores de la rejilla, así que el T2* equivalente
        también está cuantizado —con paso 2 s⁻¹: 500, 250, 167, 125, 100 ms…—;
      · el T2* equivalente más largo que la rejilla representa es 1/paso (500 ms
        con paso 2 s⁻¹), y el más corto, 1/rango máximo (2 ms con 500 s⁻¹).

    Se leen con `getattr` porque son atributos de la librería: si una versión
    cambia el nombre, falta el dato pero no falla la separación.
    """
    def _attr(nombre: str, respaldo: Any) -> Any:
        try:
            valor = getattr(g, nombre)
        except Exception:
            return respaldo
        return respaldo if valor is None else valor

    def _flotante(v: Any) -> Optional[float]:
        try:
            return float(v)
        except Exception:
            return None

    def _lista(v: Any) -> Optional[List[float]]:
        try:
            return [float(x) for x in np.atleast_1d(v)][:2]
        except Exception:
            return None

    rango = _lista(_attr("range_r2s", None))
    paso = _flotante(_attr("sampling_stepsize_r2s", None))
    rango_fm = _lista(_attr("range_fm_ppm", None))

    en_mascara = R2s[mask_2d].astype(np.float64)
    unicos = np.unique(en_mascara[np.isfinite(en_mascara)])
    sobre_nodo = None
    if paso and paso > 0:
        k = unicos / paso
        sobre_nodo = float(np.max(np.abs(k - np.round(k)))) if k.size else None

    rejilla: Dict[str, Any] = {
        "r2s_rango_s_inv": rango,
        "r2s_paso_s_inv": paso,
        "campo_rango_ppm": rango_fm,
        "campo_paso_ppm": _flotante(_attr("sampling_stepsize_fm", None)),
    }
    if paso and paso > 0:
        rejilla["t2_max_representable_ms"] = 1e3 / paso
    if paso and rango and rango[1] > 0:
        rejilla["t2_min_representable_ms"] = 1e3 / rango[1]
        rejilla["n_nodos_r2s"] = int(round((rango[1] - rango[0]) / paso)) + 1
    rejilla.update({
        "r2s_valores_presentes_s_inv": [float(v) for v in unicos],
        "n_valores_distintos": int(unicos.size),
        # Distancia máxima de un R2* estimado a su nodo, en fracción de paso:
        # 0.0 = todos los valores son nodos exactos de la rejilla.
        "distancia_max_a_nodo": sobre_nodo,
    })
    return rejilla


def _generate_water_fat_series(
    W: np.ndarray, F: np.ndarray, df: np.ndarray, R2s: np.ndarray,
    TE_s: np.ndarray, field_strength_T: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Reconstruye las series por eco desde el modelo de señal:
        bW_i = exp(-R2s*TE_i) * exp(j*2π*df*TE_i)
        bF_i = bW_i * Fspec_i
        water_series_i = bW_i * W
        fat_series_i   = bF_i * F
    """
    # Espectro de grasa sobre los ecos (Ne,)
    fat_freq_hz = _FAT_FREQS_PPM * (42.577e6 * field_strength_T) / 1e6
    from app.core.julia_worker import execute
    if W.shape != F.shape or W.shape != df.shape or W.shape != R2s.shape:
        raise WFError("Dimensiones de las salidas hmrGC incompatibles")
    planes = np.column_stack([v.ravel() for v in (W.real,W.imag,F.real,F.imag,df,R2s)])
    header = np.r_[len(TE_s), len(fat_freq_hz), TE_s, fat_freq_hz, _FAT_REL_AMPS]
    raw = execute("waterfat", np.r_[header, planes.ravel()], 4*W.size*len(TE_s))
    series = raw.view(np.complex128).reshape(len(TE_s), *W.shape, 2)
    return series[...,0].astype(np.complex64), series[...,1].astype(np.complex64)


def _residuo_ajuste(
    S_complex: np.ndarray,       # (Ne, Ny, Nx) lo MEDIDO
    water_series: np.ndarray,    # (Ne, Ny, Nx) el modelo: agua…
    fat_series: np.ndarray,      #               …más grasa
    mask_2d: np.ndarray,         # (Ny, Nx) región del ajuste
    mask_cortical: np.ndarray,   # (Ny, Nx)
    te_us: np.ndarray,
) -> Tuple[np.ndarray, List[Dict[str, Any]]]:
    """
    Cuánto de la señal medida NO explica el modelo ajustado.

    Por píxel, la energía del residuo (medido − modelo) sobre la energía de lo
    medido, sumada en todos los ecos: 0 = el modelo reproduce la señal, 1 = no
    explica nada. Fuera de la máscara queda NaN, para que no se lea como un
    ajuste perfecto.

    Y por eco, lo mismo sobre cada región. Sirve para distinguir dos cosas que
    el número por píxel junta: un residual alto repartido en todos los ecos es
    el modelo que no alcanza (dos componentes con T2* distintos); un eco que
    destaca sobre sus vecinos es esa adquisición la que está desalineada o mal
    escalada. Por eco NO está acotado a 1: si el modelo pone energía donde no la
    hay, el residuo de ese eco puede superar la energía medida.

    Se calcula con el modelo tal como lo devuelve hmrGC, sin volver a ajustar.
    """
    d = np.abs(S_complex - (water_series + fat_series)) ** 2
    e = np.abs(S_complex) ** 2
    dentro = np.argwhere(mask_2d)
    yy, xx = dentro[:, 0], dentro[:, 1]

    residuo = np.full(mask_2d.shape, np.nan, dtype=np.float32)
    import os
    if os.getenv("MRI_SHARED_SRC"):
        from app.core.julia_worker import execute
        samples = np.stack([v[:, yy, xx].T for v in
                            (S_complex, water_series, fat_series)], axis=-1)
        payload = np.ascontiguousarray(samples, dtype=np.complex128).view(np.float64)
        valores = execute("residuals", np.r_[len(te_us), payload.ravel()], len(yy))
    else:
        e_pix = e[:, yy, xx].sum(axis=0)
        valores = np.zeros(int(mask_2d.sum()), dtype=np.float64)
        ok = e_pix > 0
        valores[ok] = d[:, yy, xx].sum(axis=0)[ok] / e_pix[ok]
    residuo[yy, xx] = valores

    medula = mask_2d & ~mask_cortical
    regiones = (("mascara", mask_2d), ("cortical", mask_2d & mask_cortical), ("medula", medula))

    def _frac(num: float, den: float) -> Optional[float]:
        return float(num / den) if den > 0 else None

    por_eco: List[Dict[str, Any]] = []
    for i, te in enumerate(te_us):
        fila: Dict[str, Any] = {"te_us": int(te)}
        for nombre, sel in regiones:
            # Una región vacía (médula no incluida) da None, no 0.
            fila[nombre] = _frac(float(d[i][sel].sum()), float(e[i][sel].sum())) if sel.any() else None
        por_eco.append(fila)

    return residuo, por_eco


# ── Pipeline principal ───────────────────────────────────────────────────────


def run_wf_separation(
    job_id: str,
    request,
    manager: WFJobManager = wf_job_manager,
) -> None:
    """Tarea de fondo: pipeline hmrGC completo."""
    manager.mark_running(job_id)
    t_start = time.time()

    try:
        _validate_path_components(
            request.date, request.folder, request.algorithm, request.image_type
        )

        # 1-4. Cargar señal compleja + TE
        S_complex, TE_s, anatomy, entrada = _load_signal_stack(
            request.date, request.folder, request.algorithm, request.image_type
        )
        Ne, Ny, Nx = S_complex.shape

        # Cargar máscara cortical (∪ marrow)
        mask_2d = _load_hmrgc_mask(
            request.segmentation_id, (Ny, Nx), request.include_marrow_in_mask
        )

        # 5-8. Ejecutar hmrGC
        engine = getattr(request, "graph_engine", "hmrgc_python")
        solver = _run_hmrgc if engine == "hmrgc_python" else _run_julia
        W, F, df, R2s, PDFF, rejilla = solver(
            S_complex, mask_2d, TE_s,
            **({} if engine == "hmrgc_python" else {"engine": engine}),
            field_strength_T=request.field_strength_T,
            center_freq_Hz=request.center_freq_Hz,
            r2s_correction=request.r2s_correction,
        )

        # 9. Generar series water-only / fat-only por eco
        water_series, fat_series = _generate_water_fat_series(
            W, F, df, R2s, TE_s, request.field_strength_T
        )

        # REDONDEAR, jamás truncar: TE_s viene de un round-trip a segundos
        # (µs·1e-6·1e6) y float64 deja 30 como 29.999999999999996 — con
        # astype(int) se grababa "TE00029us" y el PI de water/fat reportaba
        # 29/59/.../12199 en vez de la rejilla del protocolo (30/60/.../12200).
        te_us = np.round(TE_s * 1e6).astype(int)

        # Qué parte de la señal medida explica el modelo, por píxel y por eco.
        # Se mide ANTES de guardar nada: si el ajuste no explica la señal, eso
        # es un dato del resultado, no un motivo para no dejarlo.
        mask_cortical = np.load(
            resolve_job_path(request.segmentation_id) / "mask_cortical.npy"
        ).astype(bool)
        residuo, residuo_por_eco = _residuo_ajuste(
            S_complex, water_series, fat_series, mask_2d, mask_cortical, te_us
        )

        # 10-11. Guardar a disco — layout JERÁRQUICO {date}/{folder}/{job_id}/
        out_dir = build_job_path(job_id, request.date, request.folder)
        out_dir.mkdir(parents=True, exist_ok=True)

        np.save(out_dir / "water_complex.npy", W)
        np.save(out_dir / "fat_complex.npy", F)
        np.save(out_dir / "df_hz.npy", df)
        np.save(out_dir / "R2s_s_inv.npy", R2s)
        np.save(out_dir / "PDFF_percent.npy", PDFF)
        np.save(out_dir / "residuo_ajuste.npy", residuo)
        save_pdff_png(PDFF, out_dir / "PDFF_percent.png")

        # Series por eco. Dos copias de cada eco, del mismo valor:
        #   .npy float32 — la amplitud exacta del modelo, en las unidades de la
        #                  señal que entró a hmrGC. Es lo que consume el ajuste
        #                  T2* (`t2_pixel_service._load_series` prefiere NPY).
        #   PNG 16-bit   — la misma imagen reescalada a [vmin, vmax] GLOBAL. Sólo
        #                  para ver; cuantizada, y con un rango distinto por serie.
        # El PNG fue durante tiempo la única copia, así que el ajuste trabajaba
        # cuantizado y reescalado (ver `fuente_datos`).
        water_mag = np.abs(water_series)   # (Ne, Ny, Nx)
        fat_mag = np.abs(fat_series)
        w_vmin, w_vmax = compute_global_range(water_mag)
        f_vmin, f_vmax = compute_global_range(fat_mag)

        only_water_dir = out_dir / "only_water"
        only_fat_dir = out_dir / "only_fat"
        # Tercera copia de cada eco: el COMPLEJO, con la fase del modelo
        # (lineal en TE, con la frecuencia del fieldmap). En subcarpeta, para
        # que el `*.npy` de la raíz siga siendo sólo la magnitud que lee el
        # ajuste T2*.
        water_cplx_dir = only_water_dir / CARPETA_SERIE_COMPLEJA
        fat_cplx_dir = only_fat_dir / CARPETA_SERIE_COMPLEJA
        water_cplx_dir.mkdir(parents=True, exist_ok=True)
        fat_cplx_dir.mkdir(parents=True, exist_ok=True)
        water_urls = []
        fat_urls = []
        water_npy_urls = []
        fat_npy_urls = []
        ecos_water: List[Dict[str, Any]] = []
        ecos_fat: List[Dict[str, Any]] = []
        # Un protocolo repetido deja dos adquisiciones con el mismo TE (ambas
        # son puntos válidos del ajuste hmrGC). En la serie separada ambas
        # producen EXACTAMENTE el mismo eco sintético (misma fórmula con los
        # mismos parámetros por píxel) y el nombre de archivo colisiona
        # (`TE{te:05d}us`): escribir el eco una vez y registrar UNA entrada en
        # el descriptor es lo que mantiene sincronizados archivos y
        # `series.json`. Duplicar la entrada colapsa el ajuste T2* derivado
        # (validación de TE en `_cargar_serie_separada`).
        etiquetas_escritas: set = set()
        for i in range(Ne):
            etiqueta = f"TE{te_us[i]:05d}us"
            if etiqueta in etiquetas_escritas:
                continue
            etiquetas_escritas.add(etiqueta)
            wname, fname = f"water_only_{etiqueta}.png", f"fat_only_{etiqueta}.png"
            wnpy,  fnpy  = f"water_only_{etiqueta}.npy", f"fat_only_{etiqueta}.npy"
            save_png16_global(water_mag[i], w_vmin, w_vmax, only_water_dir / wname)
            save_png16_global(fat_mag[i],   f_vmin, f_vmax, only_fat_dir   / fname)
            np.save(only_water_dir / wnpy, water_mag[i].astype(np.float32))
            np.save(only_fat_dir / fnpy, fat_mag[i].astype(np.float32))
            np.save(water_cplx_dir / wnpy, water_series[i])
            np.save(fat_cplx_dir / fnpy, fat_series[i])
            water_urls.append(public_file_url(out_dir, f"only_water/{wname}"))
            fat_urls.append(public_file_url(out_dir, f"only_fat/{fname}"))
            water_npy_urls.append(public_file_url(out_dir, f"only_water/{wnpy}"))
            fat_npy_urls.append(public_file_url(out_dir, f"only_fat/{fnpy}"))
            ecos_water.append({
                "i": i, "te_us": int(te_us[i]), "te_s": float(TE_s[i]),
                "npy": wnpy, "png": wname,
                "npy_complejo": f"{CARPETA_SERIE_COMPLEJA}/{wnpy}",
            })
            ecos_fat.append({
                "i": i, "te_us": int(te_us[i]), "te_s": float(TE_s[i]),
                "npy": fnpy, "png": fname,
                "npy_complejo": f"{CARPETA_SERIE_COMPLEJA}/{fnpy}",
            })

        # Procedencia de cada serie, junto a sus ecos: TE, archivo de cada eco y
        # el R2* compartido del que nacen.
        modelo_serie = modelo_de_serie_separada(rejilla)
        escribir_descriptor_serie(
            only_water_dir, serie="water", ecos=ecos_water, entrada_hmrgc=entrada,
            modelo=modelo_serie, wf_id=job_id, rango_png=[w_vmin, w_vmax],
            con_copia_compleja=True,
        )
        escribir_descriptor_serie(
            only_fat_dir, serie="fat", ecos=ecos_fat, entrada_hmrgc=entrada,
            modelo=modelo_serie, wf_id=job_id, rango_png=[f_vmin, f_vmax],
            con_copia_compleja=True,
        )

        # 12. Collage 6.b — cada panel encuadrado en la MISMA caja que los
        # mapas T2* de la sesión (la de la segmentación; si ya no está, la de
        # los píxeles del propio ajuste). El collage es diagnóstico: si la caja
        # de la segmentación no se puede leer, se sigue con la del ajuste.
        try:
            recorte_collage = recorte_de_segmentacion(
                request.segmentation_id, mask_2d.shape, mask_2d,
            )
        except Exception:
            recorte_collage = recorte_de_mascara([mask_2d], mask_2d.shape)
        collage_path, resumen_path = generate_wf_collage(
            out_dir, W=W, F=F, df=df, R2s=R2s, PDFF=PDFF, TE_s=TE_s,
            recorte=recorte_collage,
        )

        # 13. metadata.json
        elapsed = time.time() - t_start
        r2s_mask = R2s[mask_2d].astype(np.float64)
        r2s_positivo = r2s_mask[r2s_mask > 0]
        residuo_mask = residuo[mask_2d].astype(np.float64)
        residuo_mask = residuo_mask[np.isfinite(residuo_mask)]
        peor_eco = (
            max(residuo_por_eco, key=lambda f: f["mascara"] or 0.0)
            if residuo_por_eco else None
        )
        resumen_residuo = {
            "mediana": float(np.median(residuo_mask)),
            "p10": float(np.percentile(residuo_mask, 10)),
            "p90": float(np.percentile(residuo_mask, 90)),
            "eco_peor_te_us": peor_eco["te_us"] if peor_eco else None,
            "eco_peor_residuo": peor_eco["mascara"] if peor_eco else None,
        } if residuo_mask.size else None
        meta = {
            "job_id": job_id,
            "tipo": "wf_separation",
            "created_at": datetime.now(tz=TIMEZONE).isoformat(),
            "elapsed_s": round(elapsed, 2),
            "input": {
                "date": request.date,
                "folder": request.folder,
                "algoritmo": request.algorithm.lower(),
                "image_type": request.image_type.lower(),
                "te_us_list": te_us.tolist(),
                # Qué entró a hmrGC: aquí vive `fase_preservada`.
                "entrada_hmrgc": entrada,
            },
            "params": {
                "field_strength_T": request.field_strength_T,
                "center_freq_Hz": request.center_freq_Hz,
                "graph_engine": engine,
                "r2s_correction": request.r2s_correction,
                "include_marrow_in_mask": request.include_marrow_in_mask,
                "fat_model": {
                    "freqs_ppm":  _FAT_FREQS_PPM.tolist(),
                    "rel_amps":   _FAT_REL_AMPS.tolist(),
                },
            },
            "refs": {
                "segmentation_ref": request.segmentation_id,
            },
            # Las series separadas NO son ecos medidos: se reconstruyen con un R2*
            # compartido. Esto es lo que tiene que leer quien use un mapa T2*
            # derivado de ellas.
            "modelo_serie": modelo_serie,
            "stats": {
                "n_echoes": Ne,
                "Ny": Ny, "Nx": Nx,
                "n_pixels_in_mask": int(mask_2d.sum()),
                "global_range_water": [w_vmin, w_vmax],
                "global_range_fat":   [f_vmin, f_vmax],
                "r2s_en_mascara_s_inv": (
                    [float(r2s_mask.min()), float(r2s_mask.max())]
                    if r2s_mask.size else None
                ),
                # T2* equivalente de esos R2* (1/R2*, en ms).
                "t2_equivalente_ms": (
                    [float(1e3 / r2s_positivo.max()), float(1e3 / r2s_positivo.min())]
                    if r2s_positivo.size else None
                ),
                "n_pixels_r2s_cero": int((r2s_mask == 0).sum()),
                # Fracción de la energía medida que el modelo deja sin explicar:
                # por píxel (resumen en la máscara) y por eco, en cada región.
                "residuo_ajuste": resumen_residuo,
                "residuo_por_eco": residuo_por_eco,
            },
            "files": {
                "water_complex":   "water_complex.npy",
                "fat_complex":     "fat_complex.npy",
                "df_hz":           "df_hz.npy",
                "r2s":             "R2s_s_inv.npy",
                "pdff":            "PDFF_percent.npy",
                "pdff_png":        "PDFF_percent.png",
                "residuo_ajuste":  "residuo_ajuste.npy",
                "only_water":      "only_water/",
                "only_fat":        "only_fat/",
                "only_water_complejo": "only_water/complejo/",
                "only_fat_complejo":   "only_fat/complejo/",
                "series_descriptor_agua":  "only_water/series.json",
                "series_descriptor_grasa": "only_fat/series.json",
                "collage":         collage_path.name,
                "collage_resumen": resumen_path.name,
            },
            # Con qué encuadre se pintó el collage (y qué caja de la imagen
            # original ocupa cada panel), para que nadie tenga que adivinarlo
            # mirando el PNG.
            "collage": {
                "encuadre": ENCUADRE_MASCARA,
                "recorte": recorte_como_dict(recorte_collage),
            },
        }
        (out_dir / "metadata.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        # Persistencia opcional en Parse (Etapa 10)
        parse_oid = None
        try:
            from app.services import parse_service as _ps
            parse_oid = _ps.save_wf_separation(job_id, meta)
        except Exception:
            pass

        manager.mark_completed(
            job_id,
            parse_object_id=parse_oid,
            water_npy_url=public_file_url(out_dir, "water_complex.npy"),
            fat_npy_url=public_file_url(out_dir, "fat_complex.npy"),
            df_hz_npy_url=public_file_url(out_dir, "df_hz.npy"),
            r2s_npy_url=public_file_url(out_dir, "R2s_s_inv.npy"),
            pdff_npy_url=public_file_url(out_dir, "PDFF_percent.npy"),
            pdff_png_url=public_file_url(out_dir, "PDFF_percent.png"),
            water_series_urls=water_urls,
            fat_series_urls=fat_urls,
            water_series_npy_urls=water_npy_urls,
            fat_series_npy_urls=fat_npy_urls,
            water_series_descriptor_url=public_file_url(out_dir, "only_water/series.json"),
            fat_series_descriptor_url=public_file_url(out_dir, "only_fat/series.json"),
            collage_url=public_file_url(out_dir, collage_path.name),
            collage_resumen_url=public_file_url(out_dir, resumen_path.name),
            n_echoes=Ne,
            elapsed_s=round(elapsed, 2),
        )

    except Exception as exc:
        logger.exception("Job WF %s falló: %s", job_id, exc)
        manager.mark_failed(job_id, error=str(exc))
