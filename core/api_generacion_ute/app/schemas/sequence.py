"""
Schemas Pydantic para los requests de generación de secuencias UTE-2D.
"""

from typing import Any, Dict, Literal, Optional
from pydantic import BaseModel, Field, model_validator


class SequenceRequest(BaseModel):
    """Parámetros para generar una secuencia UTE-2D única."""

    # ── Motor de generación (PRD 16) ──────────────────────────────────────────
    motor: Literal["pypulseq", "komamri"] = Field(
        default="pypulseq",
        description=(
            "Motor que compila la secuencia. 'pypulseq' = core clásico (dwell "
            "uniforme; el patrón cuadrático NO viaja en el .seq). "
            "'komamri' = core Julia/KomaMRI en koma-api: ramp sampling REAL "
            "(un evento ADC por muestra de rampa con su dwell exacto)."
        ),
    )

    # ── Adquisición ────────────────────────────────────────────────────────────
    fov: float = Field(
        default=0.180,
        ge=0.140,
        le=0.200,
        description=(
            "Field of View en metros. Rango permitido: 0.140–0.200 m (140–200 mm), "
            "ambos límites inclusive. Rango típico clínico: 0.160–0.180 m."
        ),
    )
    Nx0: int = Field(
        default=500,
        ge=100,
        le=600,
        description=(
            "Resolución inicial en la dirección x. Debe ser múltiplo de 100 "
            "(100, 200, 300, 400, 500 o 600). Equivale al número exacto de "
            "muestras por rayo adquiridas (Nx_final)."
        ),
    )
    oversamplingRadial: float = Field(
        default=1.0,
        gt=0,
        description="Factor de sobremuestreo radial.",
    )
    cs_undersampling_factor: float = Field(
        default=1.0,
        ge=0.2,
        le=1.0,
        description=(
            "Factor de submuestreo Compressed Sensing. "
            "1.0 = sin aceleración, 0.5 = 2x, 0.2 = 5x."
        ),
    )

    # ── Pulso y adquisición ────────────────────────────────────────────────────
    alpha: float = Field(
        default=20.0,
        gt=0,
        le=90,
        description="Ángulo de inversión (flip angle) en grados.",
    )
    sliceThickness: float = Field(
        default=10e-3,
        gt=0,
        description="Grosor de la rebanada en metros.",
    )
    TR: float = Field(
        default=60e-3,
        gt=0,
        description="Tiempo de repetición (TR) en segundos.",
    )
    minRF_to_ADC_time_us: float = Field(
        default=12200.0,
        # Piso fisico: half pulse + dead time del hardware -> por debajo de 30 us
        # el escaner NO puede adquirir (runbook actualizacion-tiempos-eco-por-raster).
        ge=30.0,
        le=25_000.0,
        description=(
            "Tiempo de eco mínimo (TE) en microsegundos. "
            "Este es el parámetro minRF_to_ADC_time de la secuencia UTE. "
            "Máximo 25 000 µs (25 ms)."
        ),
    )

    # ── Parámetros avanzados (S2) ─────────────────────────────────────────────
    params: Optional[Dict[str, Any]] = Field(
        default=None,
        description=(
            "Overrides de los parámetros avanzados del diseño de la secuencia "
            "(rf/ro duration, Ndummy, spoiling, modelo del escáner…). Claves y "
            "rangos en GET /sequence/defaults. None = todos los defectos "
            "(históricos exactos). El dict EFECTIVO queda registrado en el "
            "metadata.json de la secuencia."
        ),
    )

    # ── Opcional ───────────────────────────────────────────────────────────────
    sequence_name: Optional[str] = Field(
        default=None,
        max_length=80,
        description="Nombre descriptivo opcional para identificar el job.",
    )

    @model_validator(mode="after")
    def validate_nx0_multiple_of_100(self) -> "SequenceRequest":
        if self.Nx0 % 100 != 0:
            raise ValueError(
                f"Nx0={self.Nx0} debe ser múltiplo de 100 (100, 200, 300, 400, 500, 600)."
            )
        return self

    model_config = {
        "json_schema_extra": {
            "example": {
                "fov": 0.180,
                "Nx0": 500,
                "oversamplingRadial": 1.0,
                "cs_undersampling_factor": 1.0,
                "alpha": 20.0,
                "sliceThickness": 0.010,
                "TR": 0.060,
                "minRF_to_ADC_time_us": 12200.0,
                "sequence_name": "paciente_01_baseline",
            }
        }
    }


class BatchSequenceRequest(BaseModel):
    """
    Parámetros para generar un lote de secuencias UTE-2D con barrido de TE.

    El único parámetro que varía entre secuencias del lote es
    minRF_to_ADC_time (TE). Se especifica como barrido lineal:
    te_start_us → te_end_us con paso te_step_us.
    Todos los valores de TE deben estar en microsegundos y ≤ 25 000 µs.
    """

    # ── Motor (PRD 16): se aplica a TODO el lote ──────────────────────────────
    motor: Literal["pypulseq", "komamri"] = "pypulseq"

    # ── Parámetros fijos (iguales para todas las secuencias del batch) ─────────
    fov: float = Field(
        default=0.180,
        ge=0.140,
        le=0.200,
        description=(
            "Field of View en metros. Rango permitido: 0.140–0.200 m (140–200 mm), "
            "ambos límites inclusive. Rango típico clínico: 0.160–0.180 m."
        ),
    )
    Nx0: int = Field(default=500, ge=100, le=600)
    oversamplingRadial: float = Field(default=1.0, gt=0)
    cs_undersampling_factor: float = Field(default=1.0, ge=0.2, le=1.0)
    alpha: float = Field(default=20.0, gt=0, le=90)
    sliceThickness: float = Field(default=10e-3, gt=0)
    TR: float = Field(default=60e-3, gt=0)

    # ── Barrido de TE (en microsegundos) ──────────────────────────────────────
    te_start_us: float = Field(
        gt=0,
        le=25_000.0,
        description="TE inicial del barrido en microsegundos.",
    )
    te_end_us: float = Field(
        gt=0,
        le=25_000.0,
        description="TE final del barrido en microsegundos.",
    )
    te_step_us: float = Field(
        gt=0,
        description="Paso del barrido de TE en microsegundos.",
    )

    # ── Parámetros avanzados (S2): iguales para TODAS las del lote ────────────
    params: Optional[Dict[str, Any]] = Field(
        default=None,
        description=(
            "Overrides de parámetros avanzados (ver GET /sequence/defaults), "
            "aplicados idénticos a cada secuencia del barrido."
        ),
    )

    # ── Opcional ───────────────────────────────────────────────────────────────
    batch_name: Optional[str] = Field(
        default=None,
        max_length=80,
        description="Nombre descriptivo opcional para el batch.",
    )

    @model_validator(mode="after")
    def validate_batch(self) -> "BatchSequenceRequest":
        if self.Nx0 % 100 != 0:
            raise ValueError(
                f"Nx0={self.Nx0} debe ser múltiplo de 100 (100, 200, 300, 400, 500, 600)."
            )
        if self.te_start_us >= self.te_end_us:
            raise ValueError(
                "te_start_us debe ser menor que te_end_us."
            )
        # Calcular cuántas secuencias se generarían
        import math
        n = math.floor((self.te_end_us - self.te_start_us) / self.te_step_us) + 1
        from app.core.config import BATCH_MAX_SEQUENCES
        if n > BATCH_MAX_SEQUENCES:
            raise ValueError(
                f"El barrido generaría {n} secuencias, superando el máximo de "
                f"{BATCH_MAX_SEQUENCES}. Aumenta te_step_us o reduce el rango."
            )
        return self

    def te_values(self) -> list[float]:
        """Retorna la lista de valores de TE (µs) del barrido."""
        import math
        n = math.floor((self.te_end_us - self.te_start_us) / self.te_step_us) + 1
        return [self.te_start_us + i * self.te_step_us for i in range(n)]

    model_config = {
        "json_schema_extra": {
            "example": {
                "fov": 0.180,
                "Nx0": 500,
                "oversamplingRadial": 1.0,
                "cs_undersampling_factor": 1.0,
                "alpha": 20.0,
                "sliceThickness": 0.010,
                "TR": 0.060,
                "te_start_us": 100.0,
                "te_end_us": 10000.0,
                "te_step_us": 1000.0,
                "batch_name": "barrido_TE_paciente_01",
            }
        }
    }
