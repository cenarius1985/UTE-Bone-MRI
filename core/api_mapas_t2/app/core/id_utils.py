"""
Helper compartido para generar IDs únicos con el patrón documentado en
Etapa 1 / sección "Convención de IDs":

    {prefix}_{YYYYMMDD}_{HHMMSS}_{6hex}

Replica la fórmula de `analysis_job_manager._gen_id()` de tricomponent.
Timestamp en UTC para sort cronológico estable entre zonas horarias.
"""

import uuid
from datetime import datetime

import pytz


def gen_id(prefix: str) -> str:
    """
    Genera un ID con el patrón `{prefix}_{YYYYMMDD}_{HHMMSS}_{6hex}`.

    Prefijos válidos en este core (ver Layout de salidas en doc):
      align_  seg_  t2_  wf_  t2w_  t2f_
    """
    ts = datetime.now(tz=pytz.utc).strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{ts}_{uuid.uuid4().hex[:6]}"
