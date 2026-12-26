"""
Servicio de clasificacion de archivos para carga masiva.

Recibe metadatos de archivos desde el frontend (nombres + tamanos)
y los clasifica segun tipo y criterio de nombre.

CONVENCION DE UNIDADES:
  Todos los valores de TE se almacenan y retornan en MICROSEGUNDOS (us),
  consistente con la convencion Siemens y el resto del sistema.

  Los patrones _US / us / micros ya estan en us → se usan directo.
  Los patrones ms → se convierten a us (* 1000).
  Los patrones TE{N} sin unidad → se asume us (convencion Siemens).

Criterios de clasificacion por archivo:
  .dat  → extraer TE del nombre (en us); si falta → te_faltante=True
  .npz  → primer archivo = trayectoria de reconstruccion (ktraj_data.npz)
  .dcm  → imagenes DICOM (van a otros/)
  *     → otros (van a otros/)
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

from app.schemas.scan import (
    ArchivoMeta,
    DatInfo,
    EstadoEscaneo,
    NpzInfo,
    OtroArchivo,
    ScanResult,
    TeAsignacion,
)

_MAX_DAT_BYTES   = 500 * 1024 * 1024       # 500 MB por .dat
_MAX_TOTAL_BYTES = 10 * 1024 * 1024 * 1024  # 10 GB por sesion


# ── Patrones de extraccion de TE (resultado en microsegundos) ─────────────────
#
# El escaner Siemens guarda el TE en microsegundos.
# Ejemplos de nombres de archivo .dat de salida:
#
#   meas_MID00027_FID01916_10000_US_raw_data.dat   → 10000 us
#   rawdata_10000US.dat                            → 10000 us
#   scan_10000us.dat                               → 10000 us
#   scan_10000micros.dat                           → 10000 us
#   TE-10000_scan.dat                              → 10000 us (asumido us)
#   rawdata_TE10000.dat                            → 10000 us (asumido us)
#   scan_echo10000.dat                             → 10000 us (asumido us)
#   rawdata_10.5ms.dat                             → 10500 us (ms * 1000)
#   TE-10ms_scan.dat                               → 10000 us (ms * 1000)

# Grupo 1: valor en MICROSEGUNDOS con sufijo US/us/micros → retornar directo
_PATTERNS_US: list = [
    re.compile(r'[_\-](\d+)[_\-]US(?:[_\.\s]|$)', re.IGNORECASE),  # _10000_US_
    re.compile(r'[_\-](\d+)US(?:[_\.\s]|$)',        re.IGNORECASE),  # _10000US_
    re.compile(r'[_\-](\d+)US$',                    re.IGNORECASE),  # _10000US
    re.compile(r'[Tt][Ee][-_]?(\d+)[Uu][Ss]',       re.IGNORECASE),  # TE10000us
    re.compile(r'[_\-](\d+)[Uu][Ss](?:[_\.\s]|$)',  re.IGNORECASE),  # _10000us_
    re.compile(r'[_\-](\d+)micros(?:[_\.\s]|$)',    re.IGNORECASE),  # _10000micros_
]

# Grupo 2: valor en MILISEGUNDOS con sufijo ms → convertir a us (* 1000)
_PATTERNS_MS: list = [
    re.compile(r'[_\-](\d+(?:\.\d+)?)ms(?:[_\.\s]|$)', re.IGNORECASE),  # _10.5ms_
    re.compile(r'[Tt][Ee][-_]?(\d+(?:\.\d+)?)ms',       re.IGNORECASE),  # TE-10.5ms
]

# Grupo 3: valor sin unidad explicita → asumir microsegundos (Siemens)
_PATTERNS_UNIT_LESS: list = [
    re.compile(r'[Tt][Ee][-_]?(\d+(?:\.\d+)?)(?:[_\.\s]|$)'),              # TE10000_
    re.compile(r'(?:^|[_\-])(?:echo|eco)[-_]?(\d+(?:\.\d+)?)',              # _echo10000
               re.IGNORECASE),
]


def _extract_te(nombre: str) -> Optional[float]:
    """
    Extrae el tiempo de eco en MICROSEGUNDOS desde el nombre del archivo.

    Prioridad de patrones:
      1. Sufijo US/us/micros → valor ya esta en us
      2. Sufijo ms → convertir a us (* 1000)
      3. TE/echo/eco sin unidad → asumir us (convencion Siemens)

    Retorna None si ningún patron coincide.
    """
    # 1. Microsegundos explícitos
    for pat in _PATTERNS_US:
        m = pat.search(nombre)
        if m:
            return float(m.group(1))

    # 2. Milisegundos → convertir a microsegundos
    for pat in _PATTERNS_MS:
        m = pat.search(nombre)
        if m:
            return round(float(m.group(1)) * 1000.0, 0)

    # 3. Sin unidad → asumir microsegundos
    for pat in _PATTERNS_UNIT_LESS:
        m = pat.search(nombre)
        if m:
            return float(m.group(1))

    return None


def _nombre_destino(nombre: str, te_us: float) -> str:
    """
    Construye el nombre del .dat en destino con TE zero-padeado en microsegundos.

    Ejemplos:
      nombre='rawdata.dat', te_us=10000  → 'rawdata_TE10000us_TE10000.dat'
      nombre='pase.dat',    te_us=500    → 'pase_TE500us_TE00500.dat'
      nombre='scan.dat',    te_us=1000   → 'scan_TE1000us_TE01000.dat'

    El zero-pad es de 5 digitos para mantener orden alfabetico = TE ascendente.
    Rango tipico UTE Siemens: 100 – 50000 us.
    """
    stem = re.sub(r"(?i)(?:_TE[0-9]{5,6})?\.dat$", "", nombre)
    te_int = int(round(te_us))
    # Los consumidores de imagen leen TE...us, no solo el sufijo del registro.
    token = r"(?i)(?<![a-z0-9])TE[-_]?\d+(?:\.\d+)?(?:us|ms)?(?=_|$)"
    stem, count = re.subn(token, f"TE{te_int}us", stem)
    if not count:
        stem += f"_TE{te_int}us"
    return f"{stem}_TE{te_int:05d}.dat"


def _validar_nombres_destino_unicos(dat_list: List[DatInfo]) -> List[str]:
    """Verifica que no haya colisiones de nombre destino entre los .dat."""
    vistos: dict = {}
    errores = []
    for d in dat_list:
        if d.nombre_destino:
            if d.nombre_destino in vistos:
                errores.append(
                    f"TE duplicado: '{d.nombre}' y '{vistos[d.nombre_destino]}' "
                    f"generan el mismo nombre destino '{d.nombre_destino}'."
                )
            else:
                vistos[d.nombre_destino] = d.nombre
    return errores


# ── Funcion principal ─────────────────────────────────────────────────────────

def classify_files(archivos: List[ArchivoMeta]) -> ScanResult:
    """
    Clasifica una lista de metadatos de archivos.

    Returns:
        ScanResult con estado 'listo', 'requiere_intervencion' o 'error'.
    """
    dats:    List[DatInfo]     = []
    npz:     Optional[NpzInfo] = None
    dcms:    List[OtroArchivo] = []
    otros:   List[OtroArchivo] = []
    errores: List[str]         = []
    advertencias: List[str]    = []

    total_bytes = sum(a.tamano_bytes for a in archivos)

    if total_bytes > _MAX_TOTAL_BYTES:
        errores.append(
            f"Tamano total ({total_bytes / 1024**3:.1f} GB) excede el limite de 10 GB."
        )
        return ScanResult(
            estado=EstadoEscaneo.ERROR,
            archivos_dat=[], archivo_npz=None,
            archivos_dcm=[], archivos_otros=[],
            tamano_total_mb=round(total_bytes / 1024**2, 1),
            errores=errores,
        )

    for archivo in archivos:
        nombre = archivo.nombre
        mb  = round(archivo.tamano_bytes / 1024**2, 2)
        ext = nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''

        if ext == 'dat':
            if archivo.tamano_bytes > _MAX_DAT_BYTES:
                advertencias.append(
                    f"'{nombre}' supera 500 MB ({mb:.1f} MB). Verificar que sea correcto."
                )
            te = _extract_te(nombre)
            suffix = re.search(r"_TE(\d{5,6})\.dat$", nombre, re.I)
            conflicto = suffix and te is not None and int(suffix[1]) != te
            if conflicto or ("UTE2DCS" in nombre.upper() and te in (20, 50)):
                advertencias.append(f"'{nombre}' requiere confirmar el TE efectivo en microsegundos.")
                te = None
            faltante = te is None
            destino  = _nombre_destino(nombre, te) if not faltante else None
            dats.append(DatInfo(
                nombre=nombre, tamano_mb=mb,
                te_us=te, te_faltante=faltante,
                nombre_destino=destino,
            ))

        elif ext == 'npz':
            if npz is None:
                npz = NpzInfo(nombre=nombre, tamano_mb=mb)
            else:
                advertencias.append(
                    f"Multiples .npz encontrados; se usara '{npz.nombre}'. "
                    f"'{nombre}' sera ignorado."
                )

        elif ext == 'dcm':
            dcms.append(OtroArchivo(nombre=nombre, tamano_mb=mb, extension='dcm'))

        else:
            otros.append(OtroArchivo(nombre=nombre, tamano_mb=mb, extension=ext or 'sin_ext'))

    if not dats:
        errores.append("No se encontraron archivos .dat en la seleccion.")
    if npz is None:
        errores.append(
            "No se encontro archivo .npz de trayectorias. "
            "Se requiere para la reconstruccion."
        )

    if errores:
        return ScanResult(
            estado=EstadoEscaneo.ERROR,
            archivos_dat=dats, archivo_npz=npz,
            archivos_dcm=dcms, archivos_otros=otros,
            tamano_total_mb=round(total_bytes / 1024**2, 1),
            errores=errores, advertencias=advertencias,
        )

    colisiones = _validar_nombres_destino_unicos(dats)
    if colisiones:
        return ScanResult(
            estado=EstadoEscaneo.ERROR,
            archivos_dat=dats, archivo_npz=npz,
            archivos_dcm=dcms, archivos_otros=otros,
            tamano_total_mb=round(total_bytes / 1024**2, 1),
            errores=colisiones, advertencias=advertencias,
        )

    tiene_faltantes = any(d.te_faltante for d in dats)
    estado = (
        EstadoEscaneo.REQUIERE_INTERVENCION if tiene_faltantes
        else EstadoEscaneo.LISTO
    )

    return ScanResult(
        estado=estado,
        archivos_dat=dats, archivo_npz=npz,
        archivos_dcm=dcms, archivos_otros=otros,
        tamano_total_mb=round(total_bytes / 1024**2, 1),
        errores=[], advertencias=advertencias,
    )


def apply_te_asignaciones(
    resultado: ScanResult,
    asignaciones: List[TeAsignacion],
) -> Tuple[ScanResult, List[str]]:
    """
    Aplica los TEs ingresados por el usuario (en us) a los .dat con te_faltante=True.
    Retorna (resultado_actualizado, errores).
    """
    asig_map = {a.nombre_original: a.te_us for a in asignaciones}
    errores: List[str] = []
    dats_actualizados: List[DatInfo] = []

    for dat in resultado.archivos_dat:
        if dat.te_faltante:
            if dat.nombre not in asig_map:
                errores.append(f"Falta TE (us) para el archivo '{dat.nombre}'.")
                dats_actualizados.append(dat)
                continue
            te_us   = asig_map[dat.nombre]
            destino = _nombre_destino(dat.nombre, te_us)
            dats_actualizados.append(DatInfo(
                nombre=dat.nombre, tamano_mb=dat.tamano_mb,
                te_us=te_us, te_faltante=False,
                nombre_destino=destino,
            ))
        else:
            dats_actualizados.append(dat)

    if errores:
        return resultado, errores

    colisiones = _validar_nombres_destino_unicos(dats_actualizados)
    if colisiones:
        return resultado, colisiones

    resultado_actualizado = ScanResult(
        estado=EstadoEscaneo.LISTO,
        archivos_dat=dats_actualizados,
        archivo_npz=resultado.archivo_npz,
        archivos_dcm=resultado.archivos_dcm,
        archivos_otros=resultado.archivos_otros,
        tamano_total_mb=resultado.tamano_total_mb,
        errores=[], advertencias=resultado.advertencias,
    )
    return resultado_actualizado, []
