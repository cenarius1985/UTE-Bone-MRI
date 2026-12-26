# ===== PARÁMETROS EDITABLES DE LA RECONSTRUCCIÓN CARTESIANA =====================
#
# Módulo cartesiano (puerto de SIEMENSFile). Mucho más chico que el radial:
# la reconstrucción cartesiana NO tiene grados de libertad metodológicos
# tipo densidad Pipe o sensibilidades Walsh — la matriz, el FOV y los TEs
# salen del PROTOCOLO del .dat (Phoenix), no se piden a mano. Sólo viven
# acá la ventana de normalización, el zerofill opcional y el campo del
# escáner para el DICOM.
#
# Grupos:
#   A — afectan la imagen
#   C — metadata DICOM (mismo criterio que el radial)
#
# Lo que NO vive aquí y por qué: TR/TE (dato de adquisición del Phoenix,
# nunca un ajuste), PixelSpacing/FOV (del protocolo), la IFFT ortho
# centrada y la combinación RMS de bobinas — metodología del reference,
# no grados de libertad.

from dataclasses import dataclass, replace
from typing import Any, Dict, Optional, Tuple

from .parametros import Param


@dataclass(frozen=True)
class ParamStr:
    """Parámetro de texto con opciones discretas (para el select del panel)."""

    defecto: str
    opciones: Tuple[str, ...]
    etiqueta: str
    unidad: str
    nota: str
    grupo: str = "A"

    def validar(self, nombre: str, valor: Any) -> str:
        v = str(valor)
        if v not in self.opciones:
            raise ValueError(
                f"{nombre} = {v!r} inválido; opciones: {list(self.opciones)}"
            )
        return v

    def a_dict(self, clave: str) -> Dict[str, Any]:
        return {
            "clave": clave,
            "etiqueta": self.etiqueta,
            "unidad": self.unidad,
            "grupo": self.grupo,
            "defecto": self.defecto,
            "min": None,
            "max": None,
            "paso": None,
            "log_scale": False,
            "opciones": list(self.opciones),
            "nota": self.nota,
        }


# ── Grupo A — afectan la imagen ──────────────────────────────────────────────

#: Percentil superior de la ventana global del volumen (solo PNG).
#: 99.5 = mismo criterio que el reference SIEMENSFile.
NORM_PERCENTILE = Param(
    defecto=99.5, min=95.0, max=100.0,
    etiqueta="Percentil de ventana PNG", unidad="%",
    nota="Tope de la ventana global del volumen (el piso es su complemento "
         "0.5%). Bajarlo comprime los picos; 100 = máximo absoluto.",
)
replace_defaults = {"grupo": "A", "paso": 0.1}
NORM_PERCENTILE = replace(NORM_PERCENTILE, **replace_defaults)

#: Zerofill del k-space en (línea, columna) antes de la IFFT. 1 = NO
#: zerofill, comportamiento exacto del reference. 2 = interpola a matriz
#: doble (imagen más suave, PixelSpacing se ajusta solo).
ZEROFILL = Param(
    defecto=1, min=1, max=2,
    etiqueta="Zerofill k-space", unidad="×",
    nota="1 = fiel al reference (sin relleno). 2 interpola la matriz al "
         "doble antes de la IFFT: más suavidad, misma información.",
    opciones=(1, 2),
)
ZEROFILL = replace(ZEROFILL, grupo="A", paso=1)

# ── Grupo C — metadata DICOM ─────────────────────────────────────────────────

#: Campo del escáner para MagneticFieldStrength (mismo C3 del radial).
FIELD_T = Param(
    defecto=0.55, min=0.1, max=7.0,
    etiqueta="Campo del escáner", unidad="T",
    nota="MagneticFieldStrength escrito en los DICOM. Este sistema es 0.55 T.",
)
FIELD_T = replace(FIELD_T, grupo="C", paso=0.05)

# ── Catálogo ─────────────────────────────────────────────────────────────────

PARAMETROS_CARTESIANA = {
    "norm_percentile": NORM_PERCENTILE,
    "profile_correction": Param(0, 0, 1, "Corrección de perfil SENSE", "",
                                "0 conserva la intensidad. 1 divide por la envolvente de bobina estimada.",
                                opciones=(0, 1)),
    "walsh_steps": Param(10, 1, 50, "Iteraciones Walsh", "", "Estimación de sensibilidades SENSE."),
    "zerofill": ZEROFILL,
    "field_t": FIELD_T,
}


def catalogo_cartesiana() -> list:
    """Catálogo serializable para `GET /params/defaults?tipo=cartesiana`."""
    return [p.a_dict(clave) for clave, p in PARAMETROS_CARTESIANA.items()]


def parametros_efectivos_cartesiana(
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Parámetros efectivos de la recon cartesiana, validados.

    Raises:
        ValueError con campo y motivo — la API lo enruta como 422.
    """
    out: Dict[str, Any] = {}
    cfg = overrides or {}
    desconocidos = set(cfg) - set(PARAMETROS_CARTESIANA)
    if desconocidos:
        raise ValueError(
            f"Parámetros no reconocidos: {sorted(desconocidos)}. "
            f"Disponibles: {sorted(PARAMETROS_CARTESIANA)}."
        )
    for nombre, p in PARAMETROS_CARTESIANA.items():
        out[nombre] = p.validar(nombre, cfg.get(nombre, p.defecto))
    return out
