"""
El TE se lee del NOMBRE del fichero, y sólo del nombre.

POR QUÉ ESTO IMPORTA MÁS DE LO QUE PARECE
-----------------------------------------
El TE real **sólo vive en el nombre**: `alTE[0]` vale 1070 µs en toda la serie y
los metadatos de `.dat`/`.seq` están mal. Así que el extractor de nombres es la
única fuente de esa magnitud en toda la plataforma. Si lee mal, todo lo demás
—ajuste, mapas, informes— parte de un eje X equivocado, y **no se nota**: la
serie sigue teniendo doce puntos y el ajuste converge.

LO QUE SE DEFIENDE, Y ES UNA SOLA COSA
--------------------------------------
**Que lea lo que pone, sea el número que sea.** El protocolo NO es fijo: el
número de ecos varía, un TE puede repetirse, y puede aparecer cualquier valor.
Por eso aquí se prueban TE que **no** están en el protocolo habitual (7, 13750,
99999): si alguien introdujera una lista de valores esperados —para «validar», o
para «corregir» un TE raro— estos tests lo dirían.

Un TE se corrige cambiando el NOMBRE del fichero, nunca ajustándolo a un valor
preestablecido.

Uso:
    pytest tests-code/modulo_tricomponente/test_extraccion_te_nombre.py -v
"""
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZ = os.path.abspath(os.path.join(_AQUI, "..", ".."))
for _p in (_RAIZ, os.path.join(_RAIZ, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.services.patient_service import _extract_te_us                # noqa: E402
from app.services.scan_service import _extract_te                      # noqa: E402


#: Nombres reales de la plataforma, tal cual están en disco.
REALES = [
    ("meas_MID00450_FID07169_UTE2DCS_TE12200us_TE12200_kspace_data_Python_cs_magnitude.png", 12200),
    ("meas_MID00419_FID07138_UTE2DCS_TE12200us_TE12200.dat", 12200),
    ("meas_MID00023_FID00034_UTE2DCS_TE20us_TE00020.dat", 20),
    ("meas_MID00211_FID08814_UTE2DCS_TE25000us_TE25000.dat", 25000),
    ("meas_MID00031_FID00042_UTE2DCS_TE8000us_TE08000.dat", 8000),
]

#: TE que NO existen en el protocolo habitual. Deben leerse igual de bien.
FUERA_DE_PROTOCOLO = [
    ("meas_MID00099_FID09999_UTE2DCS_TE13750us_TE13750.dat", 13750),
    ("meas_MID00099_FID09999_UTE3D_TE7us_TE00007.dat", 7),
    ("meas_MID00099_FID09999_UTE2DCS_TE99999us_TE99999.dat", 99999),
    ("meas_MID00001_FID00001_UTE2DCS_TE333us_TE00333.dat", 333),
]


@pytest.mark.parametrize("nombre,esperado", REALES)
def test_lee_los_nombres_reales(nombre, esperado):
    assert _extract_te_us(nombre) == esperado
    assert _extract_te(nombre) == esperado


@pytest.mark.parametrize("nombre,esperado", REALES + FUERA_DE_PROTOCOLO)
def test_no_hay_valores_preestablecidos(nombre, esperado):
    """
    El extractor devuelve **lo que pone el nombre**, no el valor del protocolo
    más cercano. Si alguien añadiera una lista de TE esperados para «corregir»
    los raros, 7 µs o 13750 µs dejarían de leerse tal cual y esto fallaría.
    """
    assert _extract_te(nombre) == esperado


def test_el_nombre_de_la_secuencia_no_confunde_al_extractor():
    """
    `UTE2DCS` lleva un «TE» seguido de un dígito justo antes del TE de verdad.
    Un patrón descuidado leería el «2» de `UTE2DCS` en vez del TE real — y daría
    un eje X absurdo sin que nada avisara.
    """
    nombre = "meas_MID00450_FID07169_UTE2DCS_TE12200us_TE12200.dat"
    assert _extract_te_us(nombre) == 12200
    assert _extract_te(nombre) == 12200

    # Y con otras secuencias que también acaban en dígito:
    assert _extract_te("meas_MID1_FID1_UTE3D_TE500us_TE00500.dat") == 500
    assert _extract_te("meas_MID1_FID1_GRE2D_TE1000us_TE01000.dat") == 1000


def test_un_te_repetido_se_lee_igual():
    """
    Un TE repetido no es un error: el protocolo puede repetirlo y es un punto
    más. El extractor no tiene por qué saberlo — sólo leer.
    """
    a = "meas_MID00024_FID07801_UTE2DCS_TE20us_TE00020.dat"
    b = "meas_MID00025_FID07802_UTE2DCS_TE20us_TE00020.dat"
    assert _extract_te(a) == _extract_te(b) == 20


def test_los_dos_extractores_coinciden():
    """
    Hay dos caminos —el de carga (`scan_service`) y el de listado
    (`patient_service`)— y deben leer lo mismo. Si divergieran, el TE de un
    fichero dependería de por dónde se hubiera mirado.
    """
    for nombre, esperado in REALES + FUERA_DE_PROTOCOLO:
        assert _extract_te_us(nombre) == esperado, nombre
        assert _extract_te(nombre) == esperado, nombre


def test_sin_te_en_el_nombre_devuelve_none_y_no_inventa():
    """
    No hay valor por defecto. Un fichero sin TE en el nombre **no tiene TE**, y
    decir que vale 0 —o el primero del protocolo— sería inventarse un dato.
    """
    assert _extract_te_us("cualquier_cosa.dat") is None
    assert _extract_te("cualquier_cosa.dat") is None


@pytest.mark.parametrize("nombre,esperado", [
    ("scan_TE12.5ms.dat", 12500),      # milisegundos → µs
    ("scan_TE3300.dat", 3300),         # sin unidad → se asumen µs
    ("scan_10000us.dat", 10000),
])
def test_la_carga_admite_otros_formatos_de_nombre(nombre, esperado):
    """
    `scan_service` acepta más formatos porque recibe ficheros de fuera, que no
    siguen la convención de la plataforma. Aun así **convierte**, no adivina.
    """
    assert _extract_te(nombre) == esperado
