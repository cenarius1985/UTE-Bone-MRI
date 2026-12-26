"""
Banco virtual para el REGISTRO entre ecos, con verdad conocida por construcción.

Genera una pierna sintética —óvalo de tejido con T2 largo y una tibia
DESCENTRADA con T2 corto— y le aplica un desplazamiento que decidimos nosotros.
Como la verdad se conoce exactamente, se puede decir si el registro acierta o
sólo lo parece.

QUÉ BUG MOTIVA ESTO
-------------------
El defecto era `tipo_transformacion='euclidean'` (6 DOF con rotación). Sobre un
corte de pierna —casi circular— girar 90° y compensar con una traslación deja la
silueta prácticamente encima de sí misma, así que ECC no distingue las dos
soluciones. En cuanto cae el SNR de los ecos largos, se va a ese óptimo
degenerado:

    verdad: dx=30, dy=22, rot=0
    TE= 1000us   ->   dx= 30.01  rot= 0.00     bien
    TE= 2500us   ->   dx=286.87  rot=90.01     error de 257 px

Se observó primero en datos reales (sujeto TIBIA-20000709154220: rotaciones de
85–88° que ninguna anatomía sostiene) y se reprodujo aquí con verdad conocida.
El fallo es silencioso: no lanza excepción y la silueta encaja, así que un test
de solapamiento tipo Dice NO lo ve. Sólo lo delata mirar los parámetros o la
anatomía interna, y la tibia está descentrada justo para eso.

`translation` recupera la verdad con error <= 0.1 px en todos los ecos.

POR QUÉ NO SE VIGILA EL `cc` DE ECC
-----------------------------------
Es tentador rechazar registros con correlación baja, pero no funciona: en el
fantasma SIN movimiento el `cc` cae a 0.584 con la estimación PERFECTA, y en el
caso roto vale 0.665. El `cc` mide contraste, no acierto, y aquí no separa nada.
Un umbral habría tirado registros buenos y aceptado los malos.

Estos tests ejercitan la configuración POR DEFECTO a propósito: es la que usa
producción (ningún sitio que instancia `ConfiguracionAlineacion` sobrescribe
`tipo_transformacion`), así que es la que tiene que ser segura.

Uso:
    PYTHONPATH=. pytest tests-code/modulo_mapa_t2/test_alineacion_verdad_conocida.py -v
"""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from src.alineacion_imagenes import AlineadorImagenes, ConfiguracionAlineacion


# ── Protocolo, igual que el de los estudios reales ───────────────────────────
TE_US = np.array([20, 50, 100, 200, 500, 1000, 2500, 4000,
                  8000, 12200, 20000, 25000], dtype=float)

N = 256                    # lado de la imagen

T2_TEJIDO = 30_000.0       # µs — grasa/músculo, sobrevive a todos los ecos
T2_TIBIA = 900.0           # µs — médula/hueso, desaparece pronto
A_TEJIDO = 1.0
A_TIBIA = 3.0              # la tibia arranca mucho más brillante

SIGMA_RUIDO = 0.02         # σ constante ⇒ el SNR cae solo con el eco, como en
                           # la realidad. Es justo esa caída la que rompía ECC.

#: A partir de aquí el bloque va desplazado, imitando el salto brusco que se ve
#: en los datos reales en la frontera TE 200 → 500.
TE_INICIO_DESPLAZAMIENTO = 500.0

#: Tolerancias. El registro bueno da <= 0.1 px; 1.0 px deja margen para el ruido
#: sin dejar pasar un fallo real, que se mide en centenares de píxeles.
TOL_PX = 1.0
TOL_GRADOS = 2.0


def _pierna(desplazamiento: tuple[float, float]) -> list[np.ndarray]:
    """
    Serie multi-eco de una pierna sintética.

    `desplazamiento` (dx, dy) se aplica SÓLO a los ecos con TE >=
    TE_INICIO_DESPLAZAMIENTO. Pasar (0, 0) da una serie sin ningún movimiento.
    """
    yy, xx = np.mgrid[0:N, 0:N]
    pierna = (((xx - 128) / 70.0) ** 2 + ((yy - 128) / 85.0) ** 2) < 1.0
    # Descentrada a propósito: es lo único que rompe la simetría rotacional y
    # por tanto lo único que puede delatar una rotación espuria.
    tibia = (((xx - 100) / 26.0) ** 2 + ((yy - 105) / 26.0) ** 2) < 1.0
    tejido = pierna & ~tibia

    dx, dy = desplazamiento
    rng = np.random.default_rng(0)          # semilla fija: test reproducible
    imagenes: list[np.ndarray] = []

    for te in TE_US:
        senal = (tejido * A_TEJIDO * np.exp(-te / T2_TEJIDO)
                 + tibia * A_TIBIA * np.exp(-te / T2_TIBIA))

        if te >= TE_INICIO_DESPLAZAMIENTO and (dx or dy):
            senal = cv2.warpAffine(
                senal, np.float32([[1, 0, dx], [0, 1, dy]]), (N, N),
                flags=cv2.INTER_CUBIC,
            )

        # Ruido Rician, que es el que gobierna una imagen de magnitud.
        senal = np.sqrt(
            (senal + rng.normal(0, SIGMA_RUIDO, senal.shape)) ** 2
            + rng.normal(0, SIGMA_RUIDO, senal.shape) ** 2
        )
        imagenes.append((senal / senal.max() * 65535).astype(np.uint16))

    return imagenes


def _parametros(alineador: AlineadorImagenes, idx: int) -> tuple[float, float, float]:
    """Devuelve (dx, dy, rotación en grados) del eco `idx`."""
    matriz = np.asarray(alineador.transformaciones[idx], dtype=float)[:2, :]
    rotacion = np.degrees(np.arctan2(matriz[1, 0], matriz[0, 0]))
    return float(matriz[0, 2]), float(matriz[1, 2]), float(rotacion)


def _alinear(imagenes: list[np.ndarray]) -> AlineadorImagenes:
    """Alinea con la configuración POR DEFECTO — la que usa producción."""
    alineador = AlineadorImagenes(config=ConfiguracionAlineacion(metodo="ecc"))
    alineador.alinear_serie(imagenes, verbose=False)
    return alineador


def test_sin_movimiento_no_inventa_desplazamiento():
    """
    Con la pierna quieta, el registro debe devolver cero.

    Es el caso normal —la pierna está fija en el soporte— y también descarta que
    ECC confunda el DECAIMIENTO con movimiento: entre el primer eco y el último
    la tibia pasa de ser lo más brillante a no existir, un cambio de contraste
    enorme que podría arrastrar un registro mal planteado.
    """
    alineador = _alinear(_pierna((0.0, 0.0)))

    for idx, te in enumerate(TE_US):
        if alineador.metricas_alineacion[idx].get("es_referencia"):
            continue
        dx, dy, rot = _parametros(alineador, idx)
        assert np.hypot(dx, dy) < TOL_PX, (
            f"TE={te:.0f}µs: se inventó un desplazamiento de "
            f"{np.hypot(dx, dy):.2f} px sobre una serie SIN movimiento."
        )
        assert abs(rot) < TOL_GRADOS, (
            f"TE={te:.0f}µs: se inventó una rotación de {rot:.2f}° sobre una "
            f"serie SIN movimiento."
        )


@pytest.mark.parametrize("dx,dy", [(30.0, 22.0), (12.0, -9.0)])
def test_recupera_un_desplazamiento_conocido(dx: float, dy: float):
    """
    Con un desplazamiento conocido, el registro debe recuperarlo — en TODOS los
    ecos, incluidos los de SNR bajo, que es donde `euclidean` se rompía.

    Se compara la MAGNITUD del desplazamiento, no sus componentes con signo: el
    convenio de signo de la matriz de ECC (mapea referencia→móvil o al revés)
    es una decisión interna, y lo que este test defiende es que el registro no
    se va a centenares de píxeles ni inventa rotaciones.
    """
    alineador = _alinear(_pierna((dx, dy)))
    esperado = np.hypot(dx, dy)

    for idx, te in enumerate(TE_US):
        if alineador.metricas_alineacion[idx].get("es_referencia"):
            continue
        rec_dx, rec_dy, rot = _parametros(alineador, idx)
        verdad = esperado if te >= TE_INICIO_DESPLAZAMIENTO else 0.0

        assert abs(np.hypot(rec_dx, rec_dy) - verdad) < TOL_PX, (
            f"TE={te:.0f}µs: se esperaba |d|={verdad:.2f} px y se obtuvo "
            f"{np.hypot(rec_dx, rec_dy):.2f} px."
        )
        assert abs(rot) < TOL_GRADOS, (
            f"TE={te:.0f}µs: rotación espuria de {rot:.2f}°. La pierna sólo se "
            f"trasladó."
        )


def test_euclidean_documenta_el_optimo_degenerado():
    """
    Deja constancia de POR QUÉ el defecto no es `euclidean`.

    No es un test de una regresión: es la prueba que justifica la elección. Si
    algún día ECC deja de caer en el óptimo degenerado, este test fallará y
    entonces habrá que decidir a conciencia si se reabre `euclidean` — no
    reabrirlo por descuido.
    """
    alineador = AlineadorImagenes(
        config=ConfiguracionAlineacion(metodo="ecc", tipo_transformacion="euclidean")
    )
    alineador.alinear_serie(_pierna((30.0, 22.0)), verbose=False)

    rotaciones = [
        abs(_parametros(alineador, idx)[2])
        for idx in range(len(TE_US))
        if not alineador.metricas_alineacion[idx].get("es_referencia")
    ]
    assert max(rotaciones) > 45.0, (
        "Se esperaba que 'euclidean' cayera en el óptimo degenerado de ~90° y "
        f"no lo hizo (máx {max(rotaciones):.1f}°). Revisar si sigue "
        "justificándose que el defecto sea 'translation'."
    )
