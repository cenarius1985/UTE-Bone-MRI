# ===== PARÁMETROS EDITABLES DE LA RECONSTRUCCIÓN RADIAL (Etapa R1) ===========
#
# Runbook: docs/runbooks/actualizacion-reconstruccion-radial.md
#
# La escala cuantitativa se comparte entre ecos y no admite ganancia por archivo.

from dataclasses import dataclass, replace
from typing import Any, Dict, Optional, Tuple


@dataclass(frozen=True)
class Param:
    """Un parámetro numérico con su defecto, rango admitido y descripción."""
    defecto: float
    min: float
    max: float
    etiqueta: str
    unidad: str
    nota: str
    #: Opciones discretas (im_size, hann_width). Si está, min/max se ignoran.
    opciones: Optional[Tuple[float, ...]] = None
    #: Grupo del panel (R4): A = básico, B = avanzado, C = metadata DICOM.
    grupo: str = "A"
    #: Paso sugerido para el input del panel.
    paso: float = 1.0
    #: Escala logarítmica en la UI (tv_scale recorre décadas).
    log_scale: bool = False

    def validar(self, nombre: str, valor: Any) -> float:
        if isinstance(valor, bool) or not isinstance(valor, (int, float, str)):
            raise ValueError(f"{nombre} debe ser numérico")
        v = float(valor)
        if (nombre.endswith("_iter") or nombre.endswith("_iterations") or nombre == "walsh_steps") and not v.is_integer():
            raise ValueError(f"{nombre} debe ser entero")
        if self.opciones is not None:
            if not any(abs(v - o) < 1e-9 for o in self.opciones):
                raise ValueError(
                    f"{nombre} = {v:g}{self.unidad} inválido; "
                    f"opciones: {list(self.opciones)}"
                )
            return v
        if not (self.min <= v <= self.max):
            raise ValueError(
                f"{nombre} = {v:g}{self.unidad} fuera del rango admitido "
                f"[{self.min:g}, {self.max:g}]{self.unidad}."
            )
        return v

    def a_dict(self, clave: str) -> Dict[str, Any]:
        """Serialización para `GET /params/defaults` (el panel se renderiza
        de aquí: un solo origen para backend y frontend)."""
        return {
            "clave": clave,
            "etiqueta": self.etiqueta,
            "unidad": self.unidad,
            "grupo": self.grupo,
            "defecto": self.defecto,
            "min": self.min,
            "max": self.max,
            "paso": self.paso,
            "log_scale": self.log_scale,
            "opciones": list(self.opciones) if self.opciones else None,
            "nota": self.nota,
        }


# ── Grupo A — afectan la reconstrucción ──────────────────────────────────────

#: Peso del regularizador TV de CS sobre el problema NORMALIZADO. El 1e-4
#: histórico apenas regulariza; el barrido en fantasma sugiere 1e-3, pero no
#: está validado sobre corteza tibial — por eso es editable, no cambiado.
TV_SCALE = Param(
    defecto=1e-4, min=1e-5, max=1e-2,
    etiqueta="Peso regularizador TV (CS)", unidad="",
    nota="Subirlo suaviza más la imagen CS (menos ruido, menos texto fino). "
         "Escala logarítmica: 1e-5 casi nada, 1e-2 claramente sobre-regulado.")

#: Iteraciones de ADMM en CS. Más = mejor convergencia del problema TV,
#: a costo de tiempo proporcional.
CS_MAX_ITER = Param(
    defecto=50, min=10, max=150,
    etiqueta="Iteraciones ADMM (CS)", unidad="",
    nota="Más iteraciones afinan la solución TV; 150 cuadruplica el tiempo "
         "del defecto en casos grandes.")

#: Peso Tikhonov de SENSE sobre el problema NORMALIZADO. Invariante de
#: escala (grado 2), así que 0.2 significa lo mismo sea cual sea la
#: amplitud del eco.
TIKHONOV_PARAM = Param(
    defecto=0.2, min=0.01, max=1.0,
    etiqueta="Peso Tikhonov (SENSE)", unidad="",
    nota="Subirlo suaviza SENSE y lo hace más estable frente al ruido; "
         "bajarlo deja pasar más detalle pero amplifica artefactos.")

#: Iteraciones de gradiente conjugado en SENSE. El valor es deliberado:
#: con regularización débil, más iteraciones acercan al mínimos cuadrados
#: puro y AMPLIFICAN ruido.
SENSE_MAX_ITER = Param(
    defecto=20, min=5, max=60,
    etiqueta="Iteraciones CG (SENSE)", unidad="",
    nota="Compromiso deliberado: subir iteraciones con Tikhonov bajo "
         "amplifica ruido. Si subes esto, considera subir Tikhonov también.")

#: Matriz de salida. Discreto: 128/256/512 (512² = 4× píxeles y ~4× tiempo).
IM_SIZE = Param(
    defecto=256, min=128, max=512,
    etiqueta="Matriz de salida", unidad="px",
    nota="Resolución de la imagen reconstruida. 512 es costoso (4× píxeles); "
         "el PixelSpacing del DICOM es fov_mm dividido por esto.",
    opciones=(128, 256, 512),
)

# ── Grupo B — normalización y evaluación ─────────────────────────────────────

#: Percentil de referencia para la normalización 16-bit global. 99.9 ignora
#: el 0.1% más brillante (streaking radial); 100 = máximo absoluto.
NORM_PERCENTILE = Param(
    defecto=99.9, min=95.0, max=100.0,
    etiqueta="Percentil de visualización PNG", unidad="%",
    nota="Solo afecta al PNG. Bajarlo comprime "
         "los picos; 100 usa el máximo absoluto (sensible a artefactos).")

#: Tope de amplificación por eco (protección anti-ruido en ecos tardíos).
ECHO_MAX_AMP = Param(
    defecto=1.0, min=1.0, max=16.0,
    etiqueta="Amplificación por eco (solo PNG)", unidad="×",
    nota="Cuánto se puede amplificar un eco tardío para preservar contraste "
         "visual. Más amplificación = más ruido amplificado en ecos tardíos.")

#: Ancho del filtro Hann sobre k-space para la imagen low-res de la que se
#: estiman las sensibilidades Walsh. Discreto, impar.
HANN_WIDTH = Param(
    defecto=5, min=3, max=9,
    etiqueta="Ancho filtro Hann (sensibilidades)", unidad="×",
    nota="Ancho del filtro para estimar sensibilidades de bobina. Más ancho "
         "= sensibilidad más nítida pero más ruido en el mapa.",
    opciones=(3, 5, 7, 9),
)

#: Perfil de pesos para elegir el "mejor método" (string, no numérico).
SCORE_PROFILE_DEFECTO = "research"
SCORE_PROFILE_OPCIONES = ("balanced", "clinical", "research", "speed")

# ── Grupo C — metadata DICOM (correcciones colaterales) ─────────────────────

#: FOV en mm: PixelSpacing = fov_mm / im_size.
FOV_MM = Param(
    defecto=256.0, min=50.0, max=600.0,
    etiqueta="FOV", unidad="mm",
    nota="Campo de visión para el PixelSpacing del DICOM de salida. "
         "Debe coincidir con la adquisición real.")

#: TR en ms para la metadata DICOM. El TE NO vive aquí: se parsea del nombre
#: del archivo (TE<valor>us) — es un dato de adquisición, no un ajuste.
TR_MS = Param(
    defecto=40.0, min=1.0, max=5000.0,
    etiqueta="TR (metadata DICOM)", unidad="ms",
    nota="Tiempo de repetición escrito en los DICOM de salida. No afecta "
         "los píxeles; es metadata para los visores.")

#: Intensidad de campo del escáner. Corrige el bug C3: los DICOM
#: from-scratch declaraban 3.0 T en un escáner de 0.55 T.
FIELD_T = Param(
    defecto=0.55, min=0.1, max=7.0,
    etiqueta="Campo del escáner", unidad="T",
    nota="MagneticFieldStrength escrito en los DICOM. Este sistema es 0.55 T "
         "(antes se escribía 3.0 T por un hardcode erróneo).",
)

# ── Catálogo completo ────────────────────────────────────────────────────────

PARAMETROS: Dict[str, Param] = {
    "tv_scale": TV_SCALE,
    "cs_max_iter": CS_MAX_ITER,
    "filter_corners": Param(1, 0, 1, "Filtro circular CS y SENSE", "", "0 desactiva el filtro y 1 lo aplica.", opciones=(0, 1)),
    "cg_tolerance": Param(1e-5, 1e-7, 1e-2, "Tolerancia CG", "", "Residuo relativo en SENSE y CG interno de CS.", log_scale=True),
    "admm_tolerance": Param(1e-5, 1e-7, 1e-2, "Tolerancia ADMM", "", "Umbral de parada primal y dual de CS.", log_scale=True),
    "cs_cg_iterations": Param(20, 1, 100, "CG interno de CS", "", "Máximo por paso ADMM."),
    "pipe_iterations": Param(50, 1, 100, "Pipe de CS y SENSE", "", "Iteraciones para los pesos de densidad."),
    "rss_pipe_iterations": Param(10, 1, 100, "Pipe de RSS", "", "Iteraciones de densidad del adjunto."),
    "walsh_steps": Param(10, 1, 50, "Iteraciones Walsh", "", "Estimación de sensibilidad de bobinas."),
    "tikhonov_param": TIKHONOV_PARAM,
    "sense_max_iter": SENSE_MAX_ITER,
    "im_size": IM_SIZE,
    "norm_percentile": NORM_PERCENTILE,
    "echo_max_amp": ECHO_MAX_AMP,
    "hann_width": HANN_WIDTH,
    "fov_mm": FOV_MM,
    "tr_ms": TR_MS,
    "field_t": FIELD_T,
}

#: Grupo del panel (R4) + paso de input + escala log, por clave. Se aplica
#: con replace() para no repetir las notas largas arriba.
_EXTRAS: Dict[str, Dict[str, Any]] = {
    "tv_scale":       {"grupo": "A", "paso": 1e-4, "log_scale": True},
    "cs_max_iter":    {"grupo": "A", "paso": 5},
    "tikhonov_param": {"grupo": "A", "paso": 0.01},
    "sense_max_iter": {"grupo": "A", "paso": 5},
    "im_size":        {"grupo": "A", "paso": 128},
    "norm_percentile": {"grupo": "B", "paso": 0.1},
    "echo_max_amp":   {"grupo": "B", "paso": 0.5},
    "hann_width":     {"grupo": "B", "paso": 2},
    "fov_mm":         {"grupo": "C", "paso": 1},
    "tr_ms":          {"grupo": "C", "paso": 5},
    "field_t":        {"grupo": "C", "paso": 0.05},
}
PARAMETROS.update({
    "joint_ecc": Param(1,0,1,"Registro ECC","", "Registro por traslación sobre CS antes de proyectar. Control omite el desplazamiento.", (0,1)),
    "joint_phase": Param(1,0,1,"Alinear fase","", "Fase de referencia en la región UTE del protocolo original.", (0,1)),
    "subspace_rank": Param(4,1,12,"Rango temporal","", "Uniforme, ponderada y Fisher. No puede superar el número de ecos.", tuple(range(1,13))),
    "early_weight": Param(4,0,100,"Peso temprano","", "Para M4, W4D y ponderada. Cero equivale a uniforme.", paso=0.1),
    "early_tau_ms": Param(0.6,0.001,100,"Constante del peso temprano","ms","Peso temporal 1 + peso temprano × exp(−TE/τ).", paso=0.01),
})
PARAMETROS = {k: replace(p, **_EXTRAS.get(k, {"grupo": "B"})) for k, p in PARAMETROS.items()}


def catalogo() -> list:
    """
    Catálogo serializable de los parámetros para `GET /params/defaults`:
    defectos + rangos + etiquetas + notas. El panel del frontend (R4) se
    renderiza de aquí — un solo origen de verdad para ambos lados.
    """
    campos = [p.a_dict(clave) for clave, p in PARAMETROS.items()]
    campos.append({
        "clave": "score_profile",
        "etiqueta": "Perfil de evaluación",
        "unidad": "",
        "grupo": "B",
        "defecto": SCORE_PROFILE_DEFECTO,
        "min": None,
        "max": None,
        "paso": None,
        "log_scale": False,
        "opciones": list(SCORE_PROFILE_OPCIONES),
        "nota": "Pesos con los que se puntúa cada algoritmo para elegir el "
                "'mejor método': balanced (equilibrado), clinical (nitidez y "
                "SNR), research (información y uniformidad), speed (tolera "
                "artefactos). No cambia los píxeles — sólo el veredicto.",
    })
    campos.insert(0, dict(clave="engine", etiqueta="Motor NUFFT", grupo="A", unidad="",
        defecto="cuda", min=None, max=None, paso=None, log_scale=False, opciones=["cuda","mrireco"],
        nota="cuda usa NFFT.jl. mrireco usa MRIReco.jl NFFTOp. Ambos usan CUDA."))
    return campos


def parametros_efectivos(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Los parámetros con los que se va a reconstruir, ya validados y con los
    defectos puestos donde no llegó nada.

    Es lo que hay que REGISTRAR con la reconstrucción (metadata.json en la
    Etapa R2): dos salidas del mismo input con parámetros distintos no son
    comparables, y sin el registro no habría forma de saber cuál es cuál.

    Raises:
        ValueError, con el campo y el motivo — la API lo enruta como 422.
    """
    out: Dict[str, Any] = {}
    cfg = overrides or {}
    desconocidos = set(cfg) - set(PARAMETROS) - {"score_profile","engine"}
    if desconocidos:
        raise ValueError(
            f"Parámetros no reconocidos: {sorted(desconocidos)}. "
            f"Disponibles: {sorted(PARAMETROS)} + score_profile, engine."
        )
    for nombre, p in PARAMETROS.items():
        out[nombre] = p.validar(nombre, cfg.get(nombre, p.defecto))

    out["engine"] = cfg.get("engine", "cuda")
    if out["engine"] not in ("cuda", "mrireco"):
        raise ValueError("engine debe ser cuda o mrireco")
    perfil = cfg.get("score_profile", SCORE_PROFILE_DEFECTO)
    if perfil not in SCORE_PROFILE_OPCIONES:
        raise ValueError(
            f"score_profile = {perfil!r} inválido; "
            f"opciones: {list(SCORE_PROFILE_OPCIONES)}"
        )
    out["score_profile"] = perfil
    return out
