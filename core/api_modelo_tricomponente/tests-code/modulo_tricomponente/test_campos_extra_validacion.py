"""
Tests de la validacion data-driven de valores (Etapa 3 campos dinamicos).
Parse se mockea: las definiciones se inyectan con monkeypatch sobre
campos_paciente_service.list_campos.
"""

import pytest

from app.schemas.campos_paciente import (
    CampoPacienteListResponse,
    CampoPacienteResponse,
)
from app.services import campos_paciente_service as svc


def _def(fk, tipo, **kw):
    base = dict(
        object_id="x", field_key=fk, label=fk, tipo_campo=tipo,
        requerido=False, orden=0, seccion="otros", activo=True,
        es_nucleo=False, storage="campos_extra",
    )
    base.update(kw)
    return CampoPacienteResponse(**base)


DEFS = [
    _def("densidad", "numero", min=0, max=5, unidad="g/cm²"),
    _def("comentario", "texto"),
    _def("lado", "select", opciones=["Izq", "Der"]),
    _def("sintomas", "multiselect", opciones=["Dolor", "Rigidez"]),
    _def("fumador", "booleano"),
    _def("fecha_control", "fecha"),
    _def("obligatorio", "numero", requerido=True),
    _def("inactivo", "texto", activo=False),
    # Nucleo (requerido data-driven en creacion)
    _def("edad", "numero", es_nucleo=True, storage="columna", requerido=True),
    _def("frax_score", "numero", es_nucleo=True, storage="columna", requerido=False),
]


@pytest.fixture(autouse=True)
def _mock_parse(monkeypatch):
    monkeypatch.setattr(svc, "_is_configured", lambda: True)
    monkeypatch.setattr(
        svc, "list_campos",
        lambda solo_activos=False: CampoPacienteListResponse(total=len(DEFS), campos=DEFS),
    )


def _validar(extra, nucleo=None, creacion=False):
    return svc.validar_valores(nucleo or {}, extra, es_creacion=creacion)


def test_valores_validos_pasan():
    errores = _validar({
        "densidad": 1.2345, "comentario": "ok", "lado": "Izq",
        "sintomas": ["Dolor"], "fumador": False, "fecha_control": "2026-07-23",
        "obligatorio": 2,
    })
    assert errores == []


def test_precision_float_no_se_altera():
    assert _validar({"densidad": 1.234567890123, "obligatorio": 1}) == []


def test_clave_sin_definicion_rechazada():
    assert any("desconocido" in e for e in _validar({"desconocido": 1, "obligatorio": 1}))


def test_clave_de_nucleo_en_campos_extra_rechazada():
    assert any("edad" in e for e in _validar({"edad": 30, "obligatorio": 1}))


def test_campo_inactivo_rechazado():
    assert any("inactivo" in e for e in _validar({"inactivo": "x", "obligatorio": 1}))


def test_numero_fuera_de_rango():
    assert any("mayor que el maximo" in e for e in _validar({"densidad": 9, "obligatorio": 1}))
    assert any("menor que el minimo" in e for e in _validar({"densidad": -1, "obligatorio": 1}))


def test_bool_no_es_numero():
    assert any("numero" in e for e in _validar({"densidad": True, "obligatorio": 1}))


def test_select_fuera_de_opciones():
    assert any("lado" in e for e in _validar({"lado": "Centro", "obligatorio": 1}))


def test_multiselect_subconjunto():
    assert _validar({"sintomas": ["Dolor", "Rigidez"], "obligatorio": 1}) == []
    assert any("sintomas" in e for e in _validar({"sintomas": ["Fiebre"], "obligatorio": 1}))


def test_fecha_invalida():
    assert any("fecha_control" in e for e in _validar({"fecha_control": "23/07/2026", "obligatorio": 1}))


def test_requerido_dinamico_falta():
    assert any("obligatorio" in e for e in _validar({"densidad": 1}))


def test_requerido_nucleo_solo_en_creacion():
    sin_edad = {"edad": None, "frax_score": None}
    assert any("edad" in e for e in _validar({"obligatorio": 1}, nucleo=sin_edad, creacion=True))
    assert _validar({"obligatorio": 1}, nucleo=sin_edad, creacion=False) == []
    # frax no es requerido: no aparece
    assert not any("frax" in e for e in _validar({"obligatorio": 1}, nucleo=sin_edad, creacion=True))


# ── es_migracion (alta de un paciente creado en la web, 2026-09-21) ──────────

def test_migracion_no_exige_requeridos():
    """El paciente de la web trae sitio/sexo/edad y nada más: la migración no
    puede exigir los obligatorios locales (peso/talla/deporte/…) ni los
    dinámicos — el 422 dejaba el registro de Vercel fuera de local."""
    web_minimo = {}  # sin campos_extra, sin nucleo completo
    nucleo = {"edad": 32, "peso_kg": None, "talla_cm": None}
    errores = svc.validar_valores(
        nucleo, web_minimo, es_creacion=True, es_migracion=True)
    assert errores == []


def test_migracion_sigue_validando_tipos():
    """Relajar obligatorios no es relajar tipos: un valor fuera de rango
    sigue rebotando aunque venga de la web."""
    errores = svc.validar_valores(
        {}, {"densidad": 99}, es_creacion=True, es_migracion=True)
    assert any("maximo" in e for e in errores)


def test_creacion_normal_sigue_exigiendo():
    """Sin es_migracion, el alta local exige igual que antes."""
    errores = _validar({}, nucleo={"edad": None}, creacion=True)
    assert any("edad" in e for e in errores)
    assert any("obligatorio" in e for e in errores)
