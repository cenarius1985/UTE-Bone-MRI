"""
Asistente LLM del módulo libre: huella + prompt → propuesta de configuración.

ORQUESTACIÓN SIN LANGCHAIN (decisión del PRD 09 §8): la llm-api del
proyecto ya resuelve proveedor/modelo/fallback (Ollama local o API key);
acá sólo hace falta (1) construir el prompt con la huella determinista y
las recetas, (2) exigir JSON con esquema, (3) validarlo con pydantic y
reintentar UNA vez con el error como feedback. Cero dependencias nuevas.

Contrato llm-api: POST http://llm-api:8004/api/v1/analyze
    {"prompt": <usuario>, "params": {"extra_system": <sistema>,
     "use_default_system": false, "temperature": 0.1, "max_tokens": 2000}}
    headers: X-Source: core:reconstruction-api, X-Internal-Service: 1
"""

import json
import logging
import os
import re
import urllib.request
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, ValidationError
from typing import Literal

logger = logging.getLogger(__name__)

LLM_API_URL = os.environ.get("LLM_API_URL", "http://llm-api:8004")
LLM_TIMEOUT_S = float(os.environ.get("LLM_TIMEOUT_S", "240"))

#: Esquema ESTRICTO de la propuesta — es el contrato UI↔LLM.
ESQUEMA_JSON = """{
  "dims": {"kx": <INDICE del eje 0-based>, "ky": <INDICE>, "kz": <INDICE|nulo>,
           "bobina": <INDICE>, "slice": <INDICE|nulo>, "frame": <INDICE|nulo>},
  // dims mapea rol → INDICE DEL EJE (0-based según la shape reportada),
  // NUNCA el tamaño del eje. p.ej. shape [64,64,2,4] → kx:0, ky:1, bobina:2, frame:3
  "orden": "C" | "F",
  "dtype_interpretacion": "complex" | "real" | "real_imag_2up" | "real_imag_interleaved",
  "trayectoria": {
    "tipo": "cartesiana" | "radial" | "espiral" | "archivo" | "auto",
    "params": {"spokes": int, "puntos": int, "angulo_inicio_grados": float,
               "golden": bool, "vueltas": float, "interleaves": int,
               "claves": [str]}   // sólo los que apliquen al tipo
  },
  "motor": {
    "algoritmo": "fft" | "sense" | "cs" | "rss",
    "im_size": int,               // potencia de 2 razonable (128-512)
    "density": "pipe" | "none",   // compensación Pipe-Menon (no-cartesiano)
    "max_iter": int               // iteraciones CS/SENSE (10-150)
  },
  "confianza": 0.0-1.0,
  "razonamiento": "corta explicación de cada decisión",
  "inciertos": ["aspectos que el usuario debería confirmar"]
}"""


class TrayectoriaProp(BaseModel):
    tipo: Literal["cartesiana", "radial", "espiral", "archivo", "auto"]
    params: Dict = Field(default_factory=dict)


class MotorProp(BaseModel):
    engine: Literal["cuda","mrireco"] = "cuda"
    algoritmo: Literal["fft", "sense", "cs", "rss", "epi_full", "epi_pocs"] = "fft"
    epi_nx: int = Field(default=128, ge=4, le=512)
    epi_ny: int = Field(default=392, ge=2, le=1024)
    im_size: int = Field(default=256, ge=32, le=1024)
    density: Literal["pipe", "none"] = "pipe"
    max_iter: int = Field(default=50, ge=5, le=300)


class PropuestaRecon(BaseModel):
    dims: Dict[str, Optional[int]]
    orden: Literal["C", "F"] = "C"
    dtype_interpretacion: Literal[
        "complex", "real", "real_imag_2up", "real_imag_interleaved"] = "complex"
    trayectoria: TrayectoriaProp
    motor: MotorProp
    confianza: float = Field(default=0.5, ge=0.0, le=1.0)
    razonamiento: str = ""
    inciertos: List[str] = Field(default_factory=list)


SYSTEM_PROMPT = (
    "Eres un configurador experto de reconstrucción MRI. Recibes la HUELLA "
    "determinista de un k-space (hechos medidos: formas, ceros por eje, "
    "clasificación de trayectoria con evidencia) y el pedido libre del "
    "usuario. Tu trabajo: proponer la configuración de reconstrucción "
    "EXACTAMENTE como un objeto JSON con este esquema (responde SOLO el "
    "JSON, sin texto alrededor):\n" + ESQUEMA_JSON + "\n\n"
    "Reglas: usa los ejes según la shape reportada (índices 0-based, orden "
    "numpy). En modo F los índices que describes se refieren al orden "
    "Fortran/MATLAB del archivo original. 'rss' = adjoint+SoS (rápido), "
    "'fft' = IFFT cartesiana+SoS, 'sense' = Walsh+filtro adaptado "
    "(cartesiano) o SENSE CG (no-cartesiano), 'cs' = TV+ADMM. Cine/MOLLI: "
    "declara el eje temporal como 'frame'. Si la evidencia no alcanza, "
    "baja la confianza y lista la duda en 'inciertos' — nunca inventes "
    "dimensiones que contradigan la shape."
)


def _llamar(prompt_usuario: str) -> str:
    """POST síncrono a la llm-api. Raises: RuntimeError con detalle."""
    body = json.dumps({
        "prompt": prompt_usuario,
        "params": {
            "extra_system": SYSTEM_PROMPT,
            "use_default_system": False,
            "temperature": 0.1,
            "max_tokens": 2000,
        },
        "persist": False,
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{LLM_API_URL}/api/v1/analyze", data=body,
        headers={
            "Content-Type": "application/json",
            "X-Source": "core:reconstruction-api",
            "X-Internal-Service": "1",
        }, method="POST")
    with urllib.request.urlopen(req, timeout=LLM_TIMEOUT_S) as r:
        resp = json.loads(r.read().decode("utf-8"))
    return resp.get("response", "")


def _extraer_json(texto: str) -> dict:
    """Extrae el primer objeto JSON del texto (con o sin ```json)."""
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", texto, re.S)
    if not m:
        m = re.search(r"(\{.*\})", texto, re.S)
    if not m:
        raise ValueError("la respuesta no contiene JSON")
    return json.loads(m.group(1))


def _validar_indices(propuesta: dict, huella: Dict) -> None:
    """dims debe contener ÍNDICES de eje (< ndim), no tamaños."""
    ndim = int(huella.get("ndim") or 0)
    for rol, v in (propuesta.get("dims") or {}).items():
        if v is None:
            continue
        if ndim and int(v) >= ndim:
            raise ValueError(
                f"dims.{rol}={v}: se esperaba el ÍNDICE del eje (0..{ndim-1}), "
                "no el tamaño. Corrige usando índices 0-based.")


def sugerir(
    huella: Dict,
    prompt_usuario: str,
    recetas: Optional[List[Dict]] = None,
) -> Dict:
    """Huella + prompt (+ recetas few-shot) → propuesta validada.

    Returns:
        {"ok": True, "propuesta": {...}, "modelo": str} o
        {"ok": False, "error": str} — el llamador cae a formulario manual.
    """
    contexto = {
        "huella": huella,
        "prompt_usuario": prompt_usuario,
    }
    if recetas:
        contexto["recetas_guardadas"] = [
            {"nombre": r.get("nombre"),
             "config": r.get("config"),
             "veredicto": r.get("veredicto")}
            for r in recetas[:6]  # few-shot acotado
        ]
    prompt = ("HUELLA DEL DATO (hechos medidos):\n"
              + json.dumps(contexto, ensure_ascii=False, indent=1,
                           default=str)[:12000]
              + "\n\nPEDIDO DEL USUARIO:\n" + prompt_usuario)

    modelo = None
    ultimo_error = None
    for intento in (1, 2):
        try:
            texto = _llamar(prompt if intento == 1 else
                            prompt + "\n\nTu respuesta anterior fue "
                            f"INVÁLIDA ({ultimo_error}). Corrígela y "
                            "responde SOLO el JSON válido.")
            propuesta = PropuestaRecon(**_extraer_json(texto))
            d = propuesta.model_dump() if hasattr(propuesta, "model_dump") else propuesta.dict()
            return {"ok": True, "propuesta": d, "modelo": modelo}
        except ValidationError as exc:
            ultimo_error = str(exc)[:400]
            logger.warning("asistente: propuesta inválida (intento %d): %s",
                           intento, ultimo_error)
        except Exception as exc:  # llm-api caída, timeout, JSON roto
            return {"ok": False, "error": f"asistente no disponible: {exc}"}
    return {"ok": False,
            "error": f"el modelo no produjo JSON válido: {ultimo_error}"}
