"""
Tabla de precios por modelo — base del costo ESTIMADO (D6 del runbook).

DE DÓNDE SALEN LOS PRECIOS
--------------------------
De un fichero JSON que se edita a mano, NO del código. Se comprobó contra las
cuatro APIs y **ninguna expone precios**: los endpoints de modelos de DeepSeek,
Moonshot, Claude y Gemini devuelven capacidades y límites, nunca tarifas. No hay
forma de obtenerlos programáticamente.

Y no se rellenan a ojo desde el código: un panel de gastos con aspecto de dato y
contenido de suposición es peor que uno vacío. El fichero lo llena quien conoce
sus tarifas, copiándolas de la página de cada proveedor.

    LLM_PRICING_FILE   ruta del JSON. Por defecto /llm_analysis/precios.json,
                       que ya está montado como volumen, así que editarlo NO
                       requiere reconstruir la imagen.

Se relee cuando cambia su fecha de modificación: guardar el fichero basta para
que el cambio surta efecto, sin reiniciar el contenedor.

FORMATO
-------
    {
      "actualizado": "2026-07-21",
      "precios": {
        "deepseek-v4-pro":        {"entrada": 0.00, "salida": 0.00},
        "gemini-3.1-pro-preview": {"entrada": 0.00, "salida": 0.00}
      }
    }

`entrada` y `salida` en **USD por millón de tokens**, que es como los publican
todos los proveedores. `actualizado` es lo que después permite saber si la cifra
sigue siendo creíble; los precios cambian.

MIENTRAS UN MODELO NO TENGA PRECIO
----------------------------------
    · los TOKENS se registran igual — son reales, los reporta el proveedor
    · el costo sale como None, NO como 0

Un 0 se sumaría al total del mes como gasto medido y daría una cifra
tranquilizadora y falsa. None dice "no se sabe", que es la verdad, y el contador
`sin_precio` del panel dice cuántas llamadas quedaron sin valorar.

OJO CON EL RAZONAMIENTO
-----------------------
Los tokens de razonamiento se facturan como tokens de SALIDA y ya vienen
incluidos en el contador de salida de cada proveedor (en Gemini se suman
explícitamente, ver `providers/gemini.py::_tokens_salida`). Aquí no hay que
hacer nada especial: llega el número correcto.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

logger = logging.getLogger(__name__)

#: Fichero editable con las tarifas. Vive en un volumen montado a propósito.
PRICING_FILE = Path(os.environ.get("LLM_PRICING_FILE", "/llm_analysis/precios.json"))


@dataclass(frozen=True)
class Precio:
    """Precio en USD por MILLÓN de tokens, que es como los publican."""

    entrada_por_millon: float
    salida_por_millon: float


#: El modelo local no cuesta dinero. Es un hecho, no una estimación.
MODELOS_GRATIS = ("ollama",)

# Estado cacheado del fichero. Se recarga si cambia su mtime.
_precios: Dict[str, Precio] = {}
_actualizado: Optional[str] = None
_mtime: Optional[float] = None


def _cargar() -> None:
    """Relee el fichero si cambió. Silencioso si no existe: es opcional."""
    global _precios, _actualizado, _mtime

    try:
        if not PRICING_FILE.exists():
            _precios, _actualizado, _mtime = {}, None, None
            return
        mtime = PRICING_FILE.stat().st_mtime
        if mtime == _mtime:
            return

        datos = json.loads(PRICING_FILE.read_text(encoding="utf-8"))
        tabla: Dict[str, Precio] = {}
        for modelo, p in (datos.get("precios") or {}).items():
            try:
                tabla[modelo] = Precio(
                    entrada_por_millon=float(p["entrada"]),
                    salida_por_millon=float(p["salida"]),
                )
            except (KeyError, TypeError, ValueError):
                # Una entrada mal escrita no invalida las demás, pero se avisa:
                # el modelo afectado quedará sin precio y su costo saldrá None.
                logger.warning(
                    "Precio inválido para %r en %s; ese modelo quedará sin valorar.",
                    modelo, PRICING_FILE,
                )
        _precios = tabla
        _actualizado = datos.get("actualizado")
        _mtime = mtime
        logger.info("Precios recargados: %d modelos (actualizado %s).",
                    len(tabla), _actualizado or "sin fecha")
    except Exception as exc:
        # Un JSON roto no puede tumbar los análisis: se sigue sin precios.
        logger.warning("No se pudo leer %s (%s); se opera sin tabla de precios.",
                       PRICING_FILE, exc)
        _precios, _actualizado, _mtime = {}, None, None


def costo_estimado_usd(
    provider: str,
    model: str,
    tokens_input: Optional[int],
    tokens_output: Optional[int],
) -> Optional[float]:
    """
    Costo estimado de una llamada, o None si no se puede calcular.

    Devuelve None —nunca 0— cuando falta el precio o faltan los tokens. La única
    excepción es el proveedor local, que es gratis de verdad.
    """
    if provider in MODELOS_GRATIS:
        return 0.0

    _cargar()
    precio = _precios.get(model)
    if precio is None or tokens_input is None or tokens_output is None:
        return None

    return (
        tokens_input / 1_000_000 * precio.entrada_por_millon
        + tokens_output / 1_000_000 * precio.salida_por_millon
    )


def hay_precios() -> bool:
    """¿Hay tabla cargada? La UI lo usa para avisar si no."""
    _cargar()
    return bool(_precios)


def modelos_con_precio() -> list[str]:
    _cargar()
    return sorted(_precios)


def ultima_actualizacion() -> Optional[str]:
    """Fecha declarada en el fichero. None si no hay tabla o no la trae."""
    _cargar()
    return _actualizado
