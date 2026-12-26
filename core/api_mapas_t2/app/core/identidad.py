"""
Quién es el sujeto de un análisis y cómo se llama el archivo que se lleva.

POR QUÉ
-------
La carpeta de reconstrucción se llama `HHMMSS_<codigo_estudio>` (p. ej.
`221657_TIBIA-20000921234058`). El prefijo horario identifica la ADQUISICIÓN,
no al sujeto: un mismo sujeto tiene varias carpetas (reconstrucciones de
distintas fechas), así que la carpeta completa no sirve para cruzar datos entre
análisis ni contra la ficha de `Paciente`. El id del sujeto de prueba es el
`codigo_estudio` (`TIBIA-20000921234058`), que es la clave con la que se
registraron los 22 sujetos.

Hasta ahora nada en este módulo lo usaba: el historial llevaba la carpeta
completa y el Excel salía como `t2_2026…_e40349.xlsx`, sin forma de saber de
quién era sin abrirlo. Todo lo que se exporta lleva ahora este id.
"""

from __future__ import annotations

import re
from typing import Optional


# `^\d{6}_` — la hora de adquisición al inicio de la carpeta.
_PREFIJO_HORA_RE = re.compile(r"^\d{6}_")

# Los phantoms de prueba se llaman `HHMMSS_Paciente-{id}` (misma marca que
# `parse_service._extract_patient_id`).
_MARCA_PACIENTE = "_Paciente-"

# Un nombre de archivo de cabecera HTTP no admite cualquier carácter; lo que
# no sea alfanumérico, punto, guión o guión bajo se reemplaza.
_NO_PERMITIDOS_RE = re.compile(r"[^A-Za-z0-9._-]+")


def id_sujeto_de(carpeta: Optional[str]) -> str:
    """
    Id del sujeto de prueba a partir del nombre de la carpeta de reconstrucción.

        221657_TIBIA-20000921234058  →  TIBIA-20000921234058
        160000_Paciente-999          →  999
        TIBIA-20000921234058         →  TIBIA-20000921234058   (ya sin prefijo)

    Cadena vacía si no hay carpeta: el llamador decide si eso es un error.
    """
    if not carpeta:
        return ""
    if _MARCA_PACIENTE in carpeta:
        return carpeta.split(_MARCA_PACIENTE)[-1]
    return _PREFIJO_HORA_RE.sub("", carpeta, count=1)


def _sanitizar(texto: str) -> str:
    return _NO_PERMITIDOS_RE.sub("_", texto).strip("._")


def nombre_archivo(id_analisis: str, id_sujeto: str, ext: str) -> str:
    """
    `<id_análisis>_<id_sujeto>.<ext>`.

    Si el id del análisis ya contiene el del sujeto, sólo `<id_análisis>.<ext>`:
    repetirlo no añade información y alarga el nombre. Sin sujeto conocido
    (carpeta ilegible) también se devuelve sólo el del análisis.
    """
    analisis = _sanitizar(id_analisis)
    sujeto = _sanitizar(id_sujeto or "")
    extension = _sanitizar(ext).lstrip(".")
    if sujeto and sujeto not in analisis:
        return f"{analisis}_{sujeto}.{extension}"
    return f"{analisis}.{extension}"
