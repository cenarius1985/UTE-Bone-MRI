"""Entrada espacial del banco. Las filas son [x, y, magnitud_TE1, ...]."""
from pydantic import BaseModel, ConfigDict, Field, model_validator
from t2_julia import evaluate
import numpy as np


from app.schemas.engine import Engine


class RegionalRequest(BaseModel):
    selected: list[int] | None = Field(None,min_length=1,max_length=8)
    engine: Engine | None = None
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    synthetic: bool = False
    hierarchical: bool = False
    use_fieldmap: bool = False
    pixel_b0_hz: list[float] | None = Field(None, max_length=100000)
    marrow_b0_hz: list[float] | None = Field(None, max_length=100000)
    sim_weights: list[float] | None = Field(None,min_length=6,max_length=6)
    sim_six: bool = False
    sim_gradient_hz: float = Field(0., ge=-100., le=100.)
    use_phase: bool = False
    phase_sign: int = Field(-1)
    b0_sd_hz: float = Field(15., ge=0., le=500.)
    b0_span_hz: int = Field(120, ge=10, le=500)
    sim_b0_hz: float = Field(8., ge=-500, le=500)
    pixel_complex: list[list[float]] | None = Field(None, max_length=100000)
    marrow_complex: list[list[float]] | None = Field(None, max_length=100000)
    spatial_tau: float = Field(.25, ge=.01, le=3.)
    pw_by_sector: list[float] | None = None
    seed: int = Field(0, ge=0, le=2147483647)
    mode: str = Field("clock8", pattern="^(clock8|anatomical4)$")
    marrow_xy: list[tuple[int, int]] | None = Field(None, max_length=100000)
    bw: list[float] | None = None
    te: list[float] = Field(default_factory=lambda: [
        30, 60, 100, 200, 500, 600, 800, 1000, 2500, 4000, 8000, 10000, 12200, 16000, 20000, 25000
    ], min_length=8, max_length=128)
    sigma: float = Field(gt=0)
    coils: float = Field(1., ge=1., le=256)
    hz: float = 82.
    free: tuple[float, float] = (0., 200000.)
    anterior_deg: float = Field(180., ge=-360, le=360)
    lateral_clockwise: bool = True
    center: tuple[float, float] | None = None
    spacing: tuple[float, float] = (1., 1.)
    pixels: list[list[float]] | None = Field(None, max_length=100000)
    marrow: list[float] | None = None

    @model_validator(mode="after")
    def validate_data(self):
        if not (0 <= self.free[0] <= 5000 and 10000 <= self.free[1] <= 300000):
            raise ValueError("Rango libre en µs inválido")
        if min(self.te) < 0 or len(set(self.te)) != len(self.te) or min(self.spacing) <= 0:
            raise ValueError("Ecos o espaciado inválidos")
        if self.selected is not None:
            if not self.engine or len(set(self.selected))!=len(self.selected) or not set(self.selected)<=set(range(8)):
                raise ValueError("Elige sectores S0–S7 sin repetir y activa el motor compartido")
            self.selected.sort()
        if self.sim_weights is not None and (not self.sim_six or min(self.sim_weights)<0 or abs(sum(self.sim_weights)-1)>1e-6):
            raise ValueError("Se requieren seis pesos no negativos de suma uno para el fantoma de seis picos")
        if self.sim_six and (not self.synthetic or not self.engine):
            raise ValueError("El fantoma de seis picos requiere el motor complejo")
        if self.engine:
            self.use_phase = True
            for key,value in self.engine.settings().items():
                setattr(self,key,value)
        clock = self.mode == "clock8"
        if self.use_fieldmap:
            self.use_phase = True
            if self.synthetic:
                if self.pixel_b0_hz is not None or self.marrow_b0_hz is not None:
                    raise ValueError("El fantoma genera su propio B₀")
            elif (not self.pixel_b0_hz or not self.marrow_b0_hz
                  or len(self.pixel_b0_hz) != len(self.pixels or [])
                  or len(self.marrow_b0_hz) != len(self.marrow_xy or [])):
                raise ValueError("Se requiere un B₀ por píxel de cortical y médula")
        if self.use_phase:
            self.hierarchical = True
            if self.phase_sign not in (-1,1) or self.coils != 1:
                raise ValueError("Se requiere signo ±1 y una serie compleja combinada")
        if self.hierarchical and not clock:
            raise ValueError("El ajuste jerárquico requiere el reloj de ocho sectores")
        if self.pw_by_sector is None:
            self.pw_by_sector = [6000.] * (8 if clock else 4)
        if len(self.pw_by_sector) != (8 if clock else 4) or min(self.pw_by_sector) <= 0:
            raise ValueError("Indique un T2* PW positivo por sector")
        if self.bw is None:
            self.bw = [280., 1200., 2200., 800.] + ([400., 1600., 1000., 600.] if clock else [])
        if len(self.bw) != (8 if clock else 4):
            raise ValueError("Indique un BW por sector")
        if self.synthetic:
            if min(self.bw) <= 0 or self.coils != 1 or self.pixels or self.marrow:
                raise ValueError("Fantoma de un canal con T2* BW positivos")
        elif (not self.pixels or (not clock and self.center is None) or not self.marrow or min(self.marrow) < 0
              or max(self.marrow) <= 0 or len(self.marrow) != len(self.te)
              or any(len(p) != len(self.te)+2 or min(p[2:]) < 0 for p in self.pixels)
              or len({tuple(p[:2]) for p in self.pixels}) != len(self.pixels)):
            raise ValueError("Se requieren coordenadas únicas, magnitudes corticales y media medular por TE")
        if clock and not self.synthetic:
            if not self.marrow_xy or any(not a.is_integer() or abs(a)>65535
                                        for p in self.pixels for a in p[:2]) or any(
                    abs(a)>65535 for p in self.marrow_xy for a in p):
                raise ValueError("El reloj requiere coordenadas enteras de cortical y médula")
            if set(self.marrow_xy).intersection(tuple(p[:2]) for p in self.pixels):
                raise ValueError("Las máscaras se superponen")
        if self.use_phase and not self.synthetic:
            for rows, coords, expected, marrow in (
                    (self.pixel_complex, self.pixels, np.asarray(self.pixels)[:,2:], False),
                    (self.marrow_complex, self.marrow_xy, self.marrow, True)):
                n=len(self.te)
                if not rows or len(rows)!=len(coords) or any(len(row)!=2*n for row in rows):
                    raise ValueError("Faltan muestras de fase para cada píxel y TE")
                z=np.asarray(rows)
                mag=np.hypot(z[:,:n],z[:,n:])
                if not np.allclose(mag.mean(0) if marrow else mag, expected, rtol=1e-5, atol=0):
                    raise ValueError("Las magnitudes no corresponden a los complejos")
        return self

    def fit(self):
        result = evaluate("regional", **self.model_dump())
        if result.get("field_result"):
            result["field_result"]["source"] = getattr(
                self, "_field_source", "synthetic" if self.synthetic else "external")
        if self.engine:
            result["unified"]["source"] = (getattr(self,"_field_source","synthetic" if self.synthetic else "external")
                if self.use_fieldmap else "sin mapa")
        return result
