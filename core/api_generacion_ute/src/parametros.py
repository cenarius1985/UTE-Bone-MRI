# ===== PARÁMETROS EDITABLES DE LA SECUENCIA UTE (Etapa S1) ====================
#
# Runbook: docs/runbooks/actualizacion-secuencia.md
#
# Patrón: mismo tratamiento que los priors de relaxometría (priors.py) y los
# parámetros de la reconstrucción radial (parametros.py de api_reconstruccion)
# — DEFECTO / MIN / MAX con validación central. Los DEFAULTS son los valores
# históricos exactos: llamar sin overrides reproduce la secuencia de siempre.
#
# FUENTE ÚNICA: antes de S1 estos números vivían DUPLICADOS en
# src/inicializarParametrosSecuencia.py (ruta del script standalone) y en
# app/services/generation.py:86-92 (ruta de la API) — hoy iguales, mañana
# divergentes por descuido. Ahora ambos leen de aquí.
#
# Grupos (runbook §2):
#   A — diseño físico de la secuencia (UI básica)
#   B — modelo del escáner (simula hardware; con advertencia en el panel)
#   C — diseño del pulso RF
#   D — spoiling
#
# NO vive aquí (Grupo E del runbook): gamma, B0, adc_raster_time, center_pos
# y _MARGEN_TICK — física, hechos del escáner o metodología interna (la
# compensación de raster del TE, runbook tiempos-eco-por-raster).

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class Param:
    """Un parámetro con su defecto, rango admitido y descripción."""
    defecto: float
    min: float
    max: float
    etiqueta: str
    unidad: str          # unidad de DISPLAY (ver factor)
    nota: str
    #: Opciones discretas. Si está, min/max se ignoran.
    opciones: Optional[Tuple[float, ...]] = None
    #: Grupo del panel (S4): A = básico; B/C/D colapsados (avanzados).
    grupo: str = "A"
    #: Paso sugerido del input del panel.
    paso: float = 1.0
    #: Multiplicador interno→display (p.ej. s → ms con factor 1000).
    factor: float = 1.0
    #: True si el consumidor necesita int (range(), índices).
    es_entero: bool = False

    def validar(self, nombre: str, valor: Any) -> float:
        v = float(valor)
        if self.opciones is not None:
            if not any(abs(v - o) < 1e-9 for o in self.opciones):
                raise ValueError(
                    f"{nombre} = {v:g} inválido; opciones: {list(self.opciones)}"
                )
        elif not (self.min <= v <= self.max):
            raise ValueError(
                f"{nombre} = {v:g} fuera del rango admitido "
                f"[{self.min:g}, {self.max:g}] ({self.unidad} internas)."
            )
        return int(round(v)) if self.es_entero else v

    def a_dict(self, clave: str) -> Dict[str, Any]:
        """Serialización para `GET /sequence/defaults` (S2): el panel (S4)
        se renderiza de aquí — un solo origen para backend y frontend."""
        return {
            "clave": clave,
            "etiqueta": self.etiqueta,
            "unidad": self.unidad,
            "grupo": self.grupo,
            "defecto": self.defecto * self.factor,
            "min": self.min * self.factor,
            "max": self.max * self.factor,
            "paso": self.paso,
            "opciones": [o * self.factor for o in self.opciones] if self.opciones else None,
            "nota": self.nota,
        }


# ── Grupo A — diseño físico de la secuencia ──────────────────────────────────

RF_DURATION = Param(
    defecto=0.5e-3, min=1e-4, max=2e-3,
    etiqueta="Duración del pulso RF", unidad="ms", factor=1e3, paso=0.05,
    nota="Duración del pulso de excitación (half-pulse). Más corto = más ancho "
         "de banda de RF y menos tiempo muerto, pero peor selección de corte.")

RO_DURATION = Param(
    defecto=0.2e-3, min=5e-5, max=1e-3,
    etiqueta="Duración de lectura (RO)", unidad="ms", factor=1e3, paso=0.01,
    nota="Controla el ancho de banda de readout y el desenfoque T2* — el "
         "trade-off central de UTE. Más corto = menos desenfoque y más BW, "
         "pero menos SNR.")

NDUMMY = Param(
    defecto=20, min=0, max=100, es_entero=True,
    etiqueta="Exploraciones dummy", unidad="", paso=1,
    nota="Repeticiones ficticias antes de adquirir, para llegar al steady "
         "state. Más = estado estable más firme, scan más largo.")

RF_SPOILING_INC = Param(
    defecto=117.0, min=0.0, max=359.9,
    etiqueta="Incremento de spoiling RF", unidad="°", paso=1,
    nota="Salto de fase RF acumulado por TR. 117° es el valor clásico de la "
         "literatura para spoiling efectivo.")

RO_DISCARD = Param(
    defecto=0, min=0, max=50, es_entero=True,
    etiqueta="Muestras ADC a descartar", unidad="", paso=1,
    nota="Muestras ficticias al inicio del ADC para absorber el filtro del "
         "ADC. Suma al TE efectivo (dwell × este valor).")

RO_SPOIL = Param(
    defecto=1, min=1, max=3, es_entero=True,
    etiqueta="Extensión RO para spoiling", unidad="×", paso=1,
    opciones=(1, 2, 3),
    nota="Cuántas veces se extiende la meseta de lectura para lograr el "
         "spoiling de la trayectoria k al final del readout.")

RANDOM_SEED = Param(
    defecto=42, min=1, max=99999, es_entero=True,
    etiqueta="Semilla de submuestreo CS", unidad="", paso=1,
    nota="Semilla del patrón aleatorio de rayos (sólo con factor CS < 1). "
         "Dos .seq con igual configuración y DISTINTA semilla no son "
         "comparables: el patrón de spokes cambia.")

# ── Grupo B — modelo del escáner ─────────────────────────────────────────────
# Modela el hardware contra el que PyPulseq diseña y valida. Editarlo simula
# otro escáner: útil para planificar, peligroso si se confunde con el real.

MAX_GRAD = Param(
    defecto=18.0, min=10.0, max=35.0, grupo="B", paso=1,
    etiqueta="Gradiente máximo", unidad="mT/m",
    nota="MODELO del escáner. La lectura usa TODO este valor: bajarlo alarga "
         "el readout y baja kmax. >35 mT/m roza el límite clínico.")

MAX_SLEW = Param(
    defecto=30.0, min=10.0, max=180.0, grupo="B", paso=1,
    etiqueta="Slew rate máximo", unidad="T/m/s",
    nota="MODELO del escáner. Pendiente máxima de las rampas. >180 T/m/s "
         "roza el límite de seguridad de nervios periféricos.")

RF_RINGDOWN_TIME = Param(
    defecto=20e-6, min=5e-6, max=1e-4, grupo="B", factor=1e6, paso=1,
    etiqueta="RF ringdown", unidad="µs",
    nota="MODELO del escáner. Cola de decaimiento del RF antes de encender "
         "gradientes.")

RF_DEAD_TIME = Param(
    defecto=100e-6, min=1e-5, max=5e-4, grupo="B", factor=1e6, paso=5,
    etiqueta="RF dead time", unidad="µs",
    nota="MODELO del escáner. Tiempo muerto del canal RF (fija el TE mínimo "
         "alcanzable junto con la media pulsa).")

ADC_DEAD_TIME = Param(
    defecto=10e-6, min=1e-6, max=5e-5, grupo="B", factor=1e6, paso=1,
    etiqueta="ADC dead time", unidad="µs",
    nota="MODELO del escáner. Tiempo muerto del ADC tras apagar gradientes.")

# ── Grupo C — diseño del pulso RF ────────────────────────────────────────────

APODIZATION = Param(
    defecto=0.5, min=0.1, max=1.0, grupo="C", paso=0.05,
    etiqueta="Apodización del sinc", unidad="",
    nota="Ventana del pulso sinc: lóbulos laterales vs nitidez de corte.")

TIME_BW_PRODUCT = Param(
    defecto=2, min=1, max=6, grupo="C", paso=1,
    opciones=(1, 2, 4, 6),
    etiqueta="Producto tiempo-banda", unidad="",
    nota="Ancho de banda del RF × duración. Más = corte más limpio, pulso "
         "más selectivo en frecuencia.")

# ── Grupo D — spoiling ───────────────────────────────────────────────────────

SPOIL_AMPLITUDE_FRACTION = Param(
    defecto=0.20, min=0.05, max=0.5, grupo="D", paso=0.05,
    etiqueta="Amplitud del spoiler", unidad="× max_grad",
    nota="Amplitud de los spoilers como fracción del gradiente máximo.")

SPOIL_DURATION_CAP = Param(
    defecto=1e-3, min=2e-4, max=3e-3, grupo="D", factor=1e3, paso=0.1,
    etiqueta="Tope de duración del spoiler", unidad="ms",
    nota="Duración máxima del spoiler (compite con el resto del TR).")

SPOIL_TIME_FRACTION = Param(
    defecto=0.3, min=0.1, max=0.5, grupo="D", paso=0.05,
    etiqueta="Fracción del TR disponible", unidad="×",
    nota="Qué parte del tiempo libre del TR puede usar el spoiler "
         "(min(tope_ms, TR_disponible × esta fracción) decide la duración).")


# ── Catálogo completo ────────────────────────────────────────────────────────

PARAMETROS: Dict[str, Param] = {
    "rf_duration": RF_DURATION,
    "ro_duration": RO_DURATION,
    "Ndummy": NDUMMY,
    "rfSpoilingInc": RF_SPOILING_INC,
    "ro_discard": RO_DISCARD,
    "ro_spoil": RO_SPOIL,
    "random_seed": RANDOM_SEED,
    "max_grad": MAX_GRAD,
    "max_slew": MAX_SLEW,
    "rf_ringdown_time": RF_RINGDOWN_TIME,
    "rf_dead_time": RF_DEAD_TIME,
    "adc_dead_time": ADC_DEAD_TIME,
    "apodization": APODIZATION,
    "time_bw_product": TIME_BW_PRODUCT,
    "spoil_amplitude_fraction": SPOIL_AMPLITUDE_FRACTION,
    "spoil_duration_cap": SPOIL_DURATION_CAP,
    "spoil_time_fraction": SPOIL_TIME_FRACTION,
}


def parametros_efectivos(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Los parámetros con los que se va a generar la secuencia, ya validados y
    con los defectos donde no llegó nada.

    Es lo que hay que REGISTRAR en el metadata.json de cada secuencia (S2):
    dos .seq del mismo protocolo con estos valores distintos no son
    comparables, y sin registro no habría forma de saberlo.

    Raises:
        ValueError, con el campo y el motivo — la API lo enruta como 422.
    """
    cfg = overrides or {}
    desconocidos = set(cfg) - set(PARAMETROS)
    if desconocidos:
        raise ValueError(
            f"Parámetros no reconocidos: {sorted(desconocidos)}. "
            f"Disponibles: {sorted(PARAMETROS)}."
        )
    return {nombre: p.validar(nombre, cfg.get(nombre, p.defecto))
            for nombre, p in PARAMETROS.items()}


def catalogo() -> List[Dict[str, Any]]:
    """Catálogo serializable para `GET /sequence/defaults` (S2) — el panel
    del frontend (S4) se renderiza de aquí. Unidades ya en display."""
    return [p.a_dict(clave) for clave, p in PARAMETROS.items()]
