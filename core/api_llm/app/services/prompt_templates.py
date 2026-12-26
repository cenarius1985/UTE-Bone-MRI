"""
Plantillas de prompt específicas por dominio.

Esta etapa: STUB intencional. La API acepta `prompt` libre — los consumidores
(frontend / cores) arman el prompt ellos mismos por ahora.

Etapa 2 (TODO): registrar plantillas estructuradas para que los consumidores
sólo manden el `template_id` + payload de datos. Ejemplos:

    t2-map-summary        → resume estadísticas de un T2_map.npy
    tricomp-roi-report    → reporta T2_bw/T2_pw/T2_bm + contaminación
    reconstruction-qa     → calidad de reconstrucción (artefactos, SNR)
    wf-separation-check   → consistencia de la separación hmrGC

Cada plantilla expondrá:
  - prompt_template:   string con placeholders Python (.format)
  - required_context:  lista de keys obligatorias del context payload
  - default_params:    AnalyzeParams sugeridos (temperatura, max_tokens, etc.)
"""

from typing import Dict


TEMPLATES: Dict[str, dict] = {}
"""Registry de plantillas — VACÍO en esta etapa."""


def get_template(template_id: str) -> dict:
    """Resuelve un template_id. Lanza KeyError si no existe."""
    return TEMPLATES[template_id]


def list_templates() -> list[str]:
    return sorted(TEMPLATES.keys())
