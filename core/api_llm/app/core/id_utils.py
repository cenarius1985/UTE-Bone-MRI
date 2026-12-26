"""
Generador de IDs `{prefix}_{YYYYMMDD}_{HHMMSS}_{6hex}` — mismo patrón que
los demás cores (mapas_t2, tricomponente). Timestamp en UTC para sort estable.
"""

import uuid
from datetime import datetime

import pytz


def gen_id(prefix: str = "llm") -> str:
    """
    Genera un ID con el patrón `{prefix}_{YYYYMMDD}_{HHMMSS}_{6hex}`.

    Prefijo único de este core: `llm_`.
    """
    ts = datetime.now(tz=pytz.utc).strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{ts}_{uuid.uuid4().hex[:6]}"
