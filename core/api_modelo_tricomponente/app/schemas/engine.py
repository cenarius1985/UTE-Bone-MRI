from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import Literal


class Engine(BaseModel):
    """Opt-in complex estimator shared by analysis and the regional bank."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    echo_limit_pct: float = Field(20., gt=0., le=1000.)
    frequency_sd_hz: float = Field(4., ge=0., le=100.)
    frequency_step_hz: float = Field(8., gt=0., le=100.)
    frequency_limit_pct: float = Field(20., gt=0., le=1000.)
    compare_spectra: bool = False
    spectrum: Literal["single", "six", "marrow"] = "six"
    refit_weights: bool = True
    map_anchor_sd_hz: float = Field(8.,ge=0.,le=100.)
    weight_log_sd: float = Field(.35, ge=.01, le=2.)
    tesla: float = Field(.55, ge=.1, le=7.)
    repeats: int = Field(1, ge=1, le=50)
    starts: int = Field(4, ge=1, le=64)
    seed: int = Field(42, ge=0, le=2147483647)
    profile_steps: int = Field(3, ge=0, le=8)
    draws: int = Field(4, ge=0, le=128)
    pixel_sd_hz: float = Field(2., gt=0, le=100.)
    use_fieldmap: bool = False
    phase_sign: Literal[-1,1] = -1
    b0_span_hz: int = Field(120,ge=10,le=500)
    b0_sd_hz: float = Field(15.,ge=0,le=500.)
    spatial_tau: float = Field(.25,ge=.01,le=3.)

    @model_validator(mode="after")
    def validate_draws(self):
        if self.repeats*self.starts>256:
            raise ValueError("Máximo de 256 arranques acumulados")
        if self.draws == 1:
            raise ValueError("Use cero o al menos dos perturbaciones")
        return self

    def settings(self):
        return self.model_dump(include={"use_fieldmap","phase_sign","b0_span_hz","b0_sd_hz","spatial_tau"})
