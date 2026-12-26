r"""
De qué espacio de datos salió un cálculo — Etapa 6 del runbook de migración.

POR QUÉ
-------
Existen dos representaciones de la misma serie en disco:

    numpy/complex[_alineadas]   crudo, sin `echo_scale_factor`
    png/{tipo}[_alineadas]      con el factor por eco y cuantizado a uint16

Y **no dan el mismo T2**. Medido en el banco de imagen virtual
(`tests-code/modulo_mapa_t2/test_imagen_virtual.py`), el sesgo del PNG crece con
T2: ~1.01× en corteza, 1.11× en agua de poro y 55.8× en médula. La razón es que
el factor por eco vale aproximadamente `exp(+TE/T2_médula)`, de modo que

    1/T2_aparente = 1/T2_real − 1/T2_médula

Un mapa calculado sobre PNG y otro sobre NPY **no son comparables entre sí** en
el rango de T2 largo. Sin dejar constancia de cuál se usó, al mezclarlos no hay
forma de saber cuáles se pueden comparar — y no falla nada que lo delate.

Los mapas ya calculados no se reprocesan (decisión tomada). Lo que sí hace falta
es que los NUEVOS digan de dónde salieron, para que un registro sin esta marca
sea reconocible como "calculado sobre PNG" en vez de tener que deducirlo por la
fecha.

Mismo criterio que `usar_alineadas` en el tricomponente: el dato que condiciona
la interpretación viaja con el resultado.

LAS SERIES SEPARADAS (only_water/, only_fat/) SON UN TERCER CASO
---------------------------------------------------------------
No son ecos medidos. La Etapa 6 (hmrGC) las reconstruye a partir de sus mapas
con **un solo R2\* por píxel, el mismo para el agua y la grasa**. Un ajuste mono
sobre ellas no produce un T2\* independiente de cada componente: sobre la serie
de agua re-deriva 1/R2\*, y sobre la de grasa arrastra además la envolvente del
espectro multi-pico. Eso no se deduce del formato del archivo, así que
`describir_fuente` lo marca explícito (`origen`, `r2_compartido`, `aviso`), y la
Etapa 6 lo deja por escrito en cada carpeta (`series.json`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

#: Valores posibles de `formato`.
FORMATO_NPY = "npy"
FORMATO_PNG = "png"


# ── Series separadas de Etapa 6 (hmrGC) ──────────────────────────────────────

#: Nombre del descriptor que la Etapa 6 deja junto a los ecos de una serie
#: separada: TE, archivo de cada eco y procedencia. Las separaciones anteriores
#: sólo tienen PNG y no lo traen.
SERIES_DESCRIPTOR = "series.json"

#: `origen` de una serie separada: se reconstruye desde los mapas de hmrGC.
ORIGEN_SERIE_SINTETICA = "serie_sintetica_desde_mapas_hmrgc"

#: Carpeta de la serie separada → componente.
SERIES_SEPARADAS = {"only_water": "water", "only_fat": "fat"}

#: Viaja con toda serie separada y con todo mapa ajustado sobre ella.
NOTA_R2_COMPARTIDO = (
    "Las series separadas se reconstruyen desde un R2* compartido: un solo valor "
    "de R2* por píxel (el mapa R2* de hmrGC), común al agua y a la grasa. "
    "Estimar un T2* independiente para agua y grasa requiere evaluar otro modelo "
    "de ajuste."
)

#: Lo mismo, con lo que implica para leer el T2* del ajuste mono.
AVISO_SERIE_SEPARADA = (
    "Serie separada por hmrGC: se reconstruye desde un R2* compartido (un solo "
    "R2* por píxel, común a agua y grasa), así que el ajuste mono no mide un T2* "
    "independiente de cada componente —sobre agua re-deriva 1/R2* del mapa de "
    "hmrGC y sobre grasa arrastra además la envolvente de su espectro "
    "multi-pico—. Estimar un T2* independiente para agua y grasa requiere evaluar "
    "otro modelo de ajuste."
)


#: Con qué se reconstruye cada eco de una serie separada. Es la misma señal
#: modelo que ajusta hmrGC (W·F·fieldmap·R2*), evaluada en cada TE.
FORMULA_SERIE_SEPARADA = (
    "agua(TE)  = W · exp(−R2*·TE) · exp(i·2π·df·TE);  "
    "grasa(TE) = F · exp(−R2*·TE) · exp(i·2π·df·TE) · "
    "Σ_k a_k·exp(i·2π·f_k·TE)"
)


def es_serie_separada(series_dir: Path) -> bool:
    """True si la carpeta es una serie water-only / fat-only de la Etapa 6."""
    return series_dir.name.lower() in SERIES_SEPARADAS


def modelo_de_serie_separada(
    rejilla_r2s: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Lo que hay que saber para leer un mapa T2* ajustado sobre una serie separada.

    Va íntegro en la metadata del job de separación y en la de cada mapa T2*
    derivado de ella, de modo que el dato viaje con el resultado y no haya que
    reconstruirlo a partir de la fecha o del id.
    """
    modelo: Dict[str, Any] = {
        "origen": ORIGEN_SERIE_SINTETICA,
        "r2_compartido": True,
        "nota": NOTA_R2_COMPARTIDO,
        "formula": FORMULA_SERIE_SEPARADA,
    }
    if rejilla_r2s:
        modelo["rejilla_r2s_hmrgc"] = rejilla_r2s
    return modelo


def escribir_descriptor_serie(
    series_dir: Path,
    *,
    serie: str,
    ecos: List[Dict[str, Any]],
    entrada_hmrgc: Dict[str, Any],
    modelo: Dict[str, Any],
    wf_id: str,
    rango_png: List[float],
    con_copia_compleja: bool = False,
) -> Path:
    """
    Escribe el `series.json` de una serie separada: TE, archivo de cada eco y
    procedencia. Es lo que lee `leer_descriptor_serie` cuando el ajuste consume
    la serie.

    `con_copia_compleja=True` cuando cada eco tenga además su copia compleja en
    `complejo/` (complex64, con la fase del modelo).
    """
    descriptor = {
        "descriptor": SERIES_DESCRIPTOR,
        "version": 1,
        "serie": serie,
        "componente": SERIES_SEPARADAS.get(series_dir.name.lower(), serie),
        "wf_id": wf_id,
        "dtype": "float32",
        "unidades": (
            "amplitud del modelo de hmrGC, en las mismas unidades que la señal "
            "que entró a hmrGC (sin reescalar)"
        ),
        "r2_compartido": True,
        "origen": ORIGEN_SERIE_SINTETICA,
        "nota": NOTA_R2_COMPARTIDO,
        "formula": FORMULA_SERIE_SEPARADA,
        "te_us": [e["te_us"] for e in ecos],
        "ecos": ecos,
        "entrada_hmrgc": entrada_hmrgc,
        "modelo": modelo,
        "rango_png": rango_png,
    }
    if con_copia_compleja:
        descriptor["dtype_complejo"] = "complex64"
        descriptor["carpeta_complejo"] = "complejo/"
    path = series_dir / SERIES_DESCRIPTOR
    path.write_text(
        json.dumps(descriptor, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def leer_descriptor_serie(series_dir: Path) -> Optional[Dict[str, Any]]:
    """
    El `series.json` de la carpeta de una serie separada.

    None si no existe (separación anterior al descriptor) o si no se puede leer:
    el descriptor es una garantía añadida, nunca un requisito para leer los ecos.
    """
    path = series_dir / SERIES_DESCRIPTOR
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _describir_serie_separada(series_dir: Path) -> Dict[str, Any]:
    """
    Serie water-only / fat-only: reconstruida por hmrGC, en el espacio alineado.

    `decaimiento_intacto` se HEREDA de lo que entró a hmrGC, y eso queda en el
    descriptor: los ecos complejos de la reconstrucción (decaimiento intacto)
    desde que la separación los lee; el PNG alineado, que sí lleva el
    `echo_scale_factor`, en las separaciones anteriores. Sin descriptor
    (separaciones anteriores al descriptor) se asume lo segundo, porque la
    Etapa 6 siempre leyó ese PNG.
    """
    descriptor = leer_descriptor_serie(series_dir) or {}
    hay_npy = any(series_dir.glob("*.npy"))
    aviso = AVISO_SERIE_SEPARADA
    if not hay_npy:
        aviso += (
            " Separación anterior al formato flotante: los ecos sólo están como "
            "PNG 16-bit (cuantizados)."
        )
    return {
        "formato": FORMATO_NPY if hay_npy else FORMATO_PNG,
        "alineadas": True,
        "carpeta": series_dir.name,
        "origen": ORIGEN_SERIE_SINTETICA,
        "r2_compartido": bool(descriptor.get("r2_compartido", True)),
        "decaimiento_intacto": bool(
            (descriptor.get("entrada_hmrgc") or {}).get("decaimiento_intacto", False)
        ),
        # Si la procedencia quedó por escrito en `series.json` (TE, archivo de
        # cada eco, qué entró a hmrGC). Las separaciones anteriores no lo traen.
        "descriptor": bool(descriptor),
        "aviso": aviso,
    }


def describir_fuente(series_dir: Path) -> Dict[str, Any]:
    """
    Describe de dónde se leyó una serie, a partir de su carpeta.

    Se deduce de la ruta y no se recibe como parámetro a propósito: así no puede
    desincronizarse de lo que realmente se abrió. Un parámetro que dijera "npy"
    mientras se lee un PNG sería peor que no tener marca.

    Returns:
        {
          "formato":      "npy" | "png",
          "alineadas":    bool,
          "carpeta":      nombre de la carpeta,
          "decaimiento_intacto": bool,
          "aviso":        str | None — qué tener en cuenta al leer el resultado,
          "origen":       sólo en series separadas (hmrGC),
          "r2_compartido": sólo en series separadas
        }
    """
    if es_serie_separada(series_dir):
        return _describir_serie_separada(series_dir)
    # La copia compleja de una serie separada (`only_water/complejo/`): misma
    # procedencia que su carpeta raíz.
    if es_serie_separada(series_dir.parent):
        fuente = _describir_serie_separada(series_dir.parent)
        fuente["carpeta"] = f"{series_dir.parent.name}/{series_dir.name}"
        return fuente

    nombre = series_dir.name.lower()
    padre = series_dir.parent.name.lower()

    # `numpy/complex`, `numpy/complex_alineadas` y `numpy/complex_fase_alineadas`
    # cuelgan de `numpy/`.
    es_npy = padre == "numpy" or nombre.startswith("complex")
    alineadas = nombre.endswith("_alineadas")

    if es_npy:
        return {
            "formato": FORMATO_NPY,
            "alineadas": alineadas,
            "carpeta": series_dir.name,
            "decaimiento_intacto": True,
            "aviso": None,
        }

    return {
        "formato": FORMATO_PNG,
        "alineadas": alineadas,
        "carpeta": series_dir.name,
        "decaimiento_intacto": False,
        "aviso": (
            "Calculado sobre PNG, que lleva el echo_scale_factor de la "
            "reconstrucción. El decaimiento está aplanado y el T2 sale inflado, "
            "tanto más cuanto más largo sea: ~1% en agua ligada, ~11% en agua de "
            "poro y mucho más en médula. No comparable con mapas calculados "
            "sobre numpy/complex."
        ),
    }
