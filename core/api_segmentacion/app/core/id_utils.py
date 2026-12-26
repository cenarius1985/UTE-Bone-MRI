"""
Helper compartido para generar IDs únicos con el patrón documentado en
el runbook / sección "Convención de IDs":

    {prefix}_{YYYYMMDD}_{HHMMSS}_{6hex}

Replica la fórmula de `analysis_job_manager._gen_id()` de tricomponent /
`id_utils.gen_id()` de api_mapas_t2. Timestamp en UTC para sort cronológico
estable entre zonas horarias.
"""

import uuid
from datetime import datetime

import pytz


def gen_id(prefix: str) -> str:
    """
    Genera un ID con el patrón `{prefix}_{YYYYMMDD}_{HHMMSS}_{6hex}`.

    Prefijos válidos en este core (ver Layout de salidas en el runbook):
      seg_   máscara/segmentación metaheurística
      mask_  máscara consolidada (nivel + relleno + suavizado)
      thk_   medición de grosor cortical (cruz)
    """
    ts = datetime.now(tz=pytz.utc).strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{ts}_{uuid.uuid4().hex[:6]}"
