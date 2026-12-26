"""Fixtures para tests de api_modelo_tricomponente (capa API, no código científico)."""

import sys
from pathlib import Path

# Core importable (raíz del microservicio: .../api_modelo_tricomponente)
_CORE = Path(__file__).resolve().parents[2]
if str(_CORE) not in sys.path:
    sys.path.insert(0, str(_CORE))
