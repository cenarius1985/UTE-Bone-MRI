"""
Quién es el sujeto de un análisis y cómo se llama el archivo que se lleva.

LO QUE AQUÍ SE PROTEGE
----------------------
La carpeta de reconstrucción se llama `HHMMSS_<codigo_estudio>`. El prefijo
horario identifica la ADQUISICIÓN, no al sujeto: un sujeto tiene una carpeta por
adquisición, así que cruzar por la carpeta completa separa lo que es el mismo
sujeto. El id del sujeto de prueba es el `codigo_estudio` —la clave con la que
se registraron los 22 sujetos en `Paciente`—, y es el que tiene que viajar en el
historial, en el Excel y en el nombre del PDF.

Los phantoms de prueba se llaman `HHMMSS_Paciente-{id}`: ahí el id es lo que
sigue a `_Paciente-`.
"""

import re
import sys
from pathlib import Path

import pytest


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

from app.core.identidad import id_sujeto_de, nombre_archivo  # noqa: E402


# ── id_sujeto_de ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("carpeta, esperado", [
    # Nombre real de una reconstrucción del estudio.
    ("221657_TIBIA-20000921234058", "TIBIA-20000921234058"),
    # El mismo sujeto en otra adquisición sigue siendo el mismo sujeto.
    ("093015_TIBIA-20000921234058", "TIBIA-20000921234058"),
    # Ya sin prefijo: no se toca.
    ("TIBIA-20000921234058", "TIBIA-20000921234058"),
    # Phantoms de prueba.
    ("160000_Paciente-999", "999"),
    # Cinco dígitos no son una hora: el nombre queda como está.
    ("12345_TIBIA-1", "12345_TIBIA-1"),
])
def test_id_sujeto_de(carpeta, esperado):
    assert id_sujeto_de(carpeta) == esperado


@pytest.mark.parametrize("carpeta", [None, ""])
def test_id_sujeto_de_sin_carpeta_es_cadena_vacia(carpeta):
    """Nunca lanza: el llamador decide si la falta de carpeta es un error."""
    assert id_sujeto_de(carpeta) == ""


def test_dos_adquisiciones_del_mismo_sujeto_comparten_id():
    assert id_sujeto_de("221657_TIBIA-20000921234058") == id_sujeto_de("093015_TIBIA-20000921234058")
    assert id_sujeto_de("221657_TIBIA-20000921234058") != id_sujeto_de("221657_TIBIA-20250101000000")


# ── nombre_archivo ───────────────────────────────────────────────────────────


def test_nombre_lleva_analisis_y_sujeto():
    assert nombre_archivo("t2w_20261209_215201_b90b67", "TIBIA-20000921234058", "pdf") == (
        "t2w_20261209_215201_b90b67_TIBIA-20000921234058.pdf"
    )


def test_si_el_analisis_ya_contiene_al_sujeto_no_se_repite():
    assert nombre_archivo("t2_TIBIA-20000921234058_01", "TIBIA-20000921234058", "pdf") == (
        "t2_TIBIA-20000921234058_01.pdf"
    )


def test_sin_sujeto_conocido_solo_el_analisis():
    assert nombre_archivo("t2_20261209_202044_e40349", "", "xlsx") == "t2_20261209_202044_e40349.xlsx"
    assert nombre_archivo("t2_20261209_202044_e40349", None, "xlsx") == "t2_20261209_202044_e40349.xlsx"


@pytest.mark.parametrize("ext", ["pdf", ".pdf"])
def test_la_extension_acepta_con_o_sin_punto(ext):
    assert nombre_archivo("t2_1", "S-1", ext) == "t2_1_S-1.pdf"


def test_lo_que_no_va_en_una_cabecera_http_se_reemplaza():
    """El nombre viaja en `Content-Disposition`: comillas, saltos de línea o
    barras no pueden aparecer, y el resultado sigue identificando al sujeto."""
    nombre = nombre_archivo('t2_20260101_000000_ab12cd', 'sujeto con espacios/ñ', "pdf")
    assert nombre == "t2_20260101_000000_ab12cd_sujeto_con_espacios.pdf"
    assert re.fullmatch(r"[A-Za-z0-9._-]+\.pdf", nombre)


def test_el_nombre_sirve_para_cruzar_con_el_id_del_sujeto():
    """Del nombre del archivo se tiene que poder volver al sujeto sin abrirlo."""
    carpeta = "221657_TIBIA-20000921234058"
    nombre = nombre_archivo("t2f_20260912_165333_af05a6", id_sujeto_de(carpeta), "xlsx")
    assert id_sujeto_de(carpeta) in nombre
    assert nombre.startswith("t2f_20260912_165333_af05a6")
