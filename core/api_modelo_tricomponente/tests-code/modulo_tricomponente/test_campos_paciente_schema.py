"""
Tests de los validadores de CampoPacienteCreate (Etapa 2 campos dinamicos).
No requieren Parse: validan solo la capa Pydantic.
"""

import pytest
from pydantic import ValidationError

from app.schemas.campos_paciente import (
    FIELD_KEYS_RESERVADOS,
    CampoPacienteCreate,
    TipoCampo,
)


def _base(**kw):
    datos = {"field_key": "densidad_osea", "label": "Densidad ósea", "tipo_campo": "numero"}
    datos.update(kw)
    return datos


def test_campo_numero_valido():
    c = CampoPacienteCreate(**_base(unidad="g/cm²", min=0, max=5))
    assert c.tipo_campo == TipoCampo.NUMERO
    assert c.min == 0 and c.max == 5


@pytest.mark.parametrize("fk", ["Densidad", "1abc", "con-guion", "a", "con espacio", "ñu"])
def test_field_key_slug_invalido(fk):
    with pytest.raises(ValidationError):
        CampoPacienteCreate(**_base(field_key=fk))


@pytest.mark.parametrize("fk", sorted(FIELD_KEYS_RESERVADOS)[:5] + ["codigo_estudio", "imc", "campos_extra"])
def test_field_key_reservado_rechazado(fk):
    with pytest.raises(ValidationError):
        CampoPacienteCreate(**_base(field_key=fk))


def test_select_requiere_opciones():
    with pytest.raises(ValidationError):
        CampoPacienteCreate(**_base(tipo_campo="select"))


def test_select_opciones_duplicadas_rechazadas():
    with pytest.raises(ValidationError):
        CampoPacienteCreate(**_base(tipo_campo="select", min=None, max=None,
                                    opciones=["A", "A", "B"]))


def test_select_valido_limpia_opciones():
    c = CampoPacienteCreate(**_base(tipo_campo="multiselect", min=None, max=None,
                                    opciones=[" A ", "B "]))
    assert c.opciones == ["A", "B"]


def test_opciones_en_tipo_no_select_rechazadas():
    with pytest.raises(ValidationError):
        CampoPacienteCreate(**_base(opciones=["A", "B"]))


def test_min_max_solo_para_numero():
    with pytest.raises(ValidationError):
        CampoPacienteCreate(**_base(tipo_campo="texto", min=0))


def test_min_mayor_que_max_rechazado():
    with pytest.raises(ValidationError):
        CampoPacienteCreate(**_base(min=10, max=1))


# ── Generador de codigo_estudio (paridad con la web, 2026-09-21) ──────────────

from app.schemas.registro_paciente import PacienteCreate
from app.services import registro_paciente_service as reg_svc


class TestGenerarCodigoEstudio:
    def test_sitio_fecha_utc(self):
        """SITIO-YYYYMMDDHHMMSS, como /api/pacientes de MRI-US (Vercel)."""
        cod = reg_svc._generar_codigo_estudio(PacienteCreate(sitio_anatomico="Tibia"))
        prefijo, _, stamp = cod.partition("-")
        assert prefijo == "TIBIA"
        assert len(stamp) == 14 and stamp.isdigit()
        import re as _re
        assert _re.fullmatch(r"TIBIA-\d{14}", cod)

    def test_sitio_compuesto_solo_letras_max6(self):
        """'Tibia+Radio' → TIBIAR (solo letras ASCII, máx 6), igual que la web."""
        cod = reg_svc._generar_codigo_estudio(PacienteCreate(sitio_anatomico="Tibia+Radio"))
        assert cod.startswith("TIBIAR-")

    def test_sin_sitio_cae_a_uuid(self):
        """Sin sitio no se inventa prefijo: UUID (comportamiento legado)."""
        cod = reg_svc._generar_codigo_estudio(PacienteCreate())
        import uuid as _uuid
        _uuid.UUID(cod)  # no revienta = es un UUID válido
