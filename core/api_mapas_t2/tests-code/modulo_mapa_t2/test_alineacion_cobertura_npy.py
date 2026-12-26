"""
La alineación NPY tiene que cubrir TODOS los ecos, o no dejar nada.

QUÉ BUG MOTIVA ESTO
-------------------
`_alinear_npy_con_transformaciones` recorre los PNG y busca el NPY del mismo TE.
Si faltan PNG, se alinean menos ecos de los que hay — y la única guarda era
`guardados == 0`, que no salta con cobertura parcial. Peor: el log decía
`guardados/len(png_files)`, así que un estudio con 4 PNG y 12 NPY registraba
"4/4" y parecía correcto.

El daño no es que falten ficheros, es que la carpeta EXISTE. El resolvedor la
elige por delante del PNG, el ajuste sale adelante con los ecos que haya, y un
T2* sobre 4 puntos en vez de 12 no se distingue de una serie corta legítima.

Caso real: 2026-07-09/203802_TIBIA-20000709154220 tenía 4 de 12 PNG en
`cs/png/magnitude` (los 8 de TE largo se borraron fuera del pipeline; la
reconstrucción sí los había escrito). La alineación produjo 4 NPY alineados sin
una sola queja.

Se prefiere abortar y borrar la salida. Es coherente con lo que ya hacía este
módulo: "una carpeta vacía es peor que ninguna".

EL SEGUNDO CASO, Y CÓMO SE ARREGLÓ MAL PRIMERO
----------------------------------------------
`{_te_de(p.name): p for p in npys}` colapsa TEs repetidos, y un estudio con 22
NPY para 11 TEs distintos alineaba la mitad eligiendo arbitrariamente cuál
sobrevivía.

El primer intento fue **abortar cuando hubiera TEs repetidos**. Era incorrecto:
daba por sentado que el TE identifica una adquisición, y el protocolo no lo
garantiza — puede ser de 12 ecos, de 20, o repetirse entero. Un TE que aparece
dos veces es **otro punto del ajuste**, no un duplicado a descartar, y el
análisis ya lo usa así. Aquella guarda dejaba sin alinear un estudio válido.

El arreglo real es emparejar por **MID**, que sí identifica la adquisición: PNG
y NPY comparten nombre base, así que cada par se empareja exacto y las
repeticiones dejan de ser un caso especial. Sólo queda como error irresoluble
que dos ficheros compartan MID.

Uso:
    PYTHONPATH=. pytest tests-code/modulo_mapa_t2/test_alineacion_cobertura_npy.py -v
"""

from __future__ import annotations

import re

import cv2
import numpy as np
import pytest

from app.services import alignment_service as svc


TE_COMPLETOS = [20, 50, 100, 200, 500, 1000, 2500, 4000, 8000, 12200, 20000, 25000]


class _AlineadorFalso:
    """Devuelve una identidad por eco. Sólo interesa el emparejamiento."""

    def __init__(self, n: int):
        self.transformaciones = [np.eye(2, 3, dtype=np.float32) for _ in range(n)]
        self.metricas_alineacion = [{"metodo": "ECC"} for _ in range(n)]

    def _aplicar_transformacion(self, img, matriz, metodo):
        return img


def _montar(tmp_path, monkeypatch, tes_npy, tes_png, sufijo=""):
    """
    Crea un estudio de mentira y redirige las rutas del servicio hacia él.

    `tes_npy` y `tes_png` son las listas de TE presentes en cada formato — es
    justo su desajuste lo que se quiere provocar.
    """
    origen = tmp_path / "numpy" / "complex"
    origen.mkdir(parents=True)
    for i, te in enumerate(tes_npy):
        extra = f"_dup{i}" if sufijo else ""
        np.save(origen / f"meas_TE{te}us{extra}_complex.npy",
                np.ones((8, 8), dtype=np.complex64))

    destino_raiz = tmp_path / "numpy"

    def _get_numpy_folder(date, folder, algorithm, subtipo="complex"):
        return origen if subtipo == "complex" else tmp_path / "numpy" / "no_existe"

    def _get_aligned_numpy_folder(date, folder, algorithm, subtipo="complex"):
        return destino_raiz / f"{subtipo}_alineadas"

    monkeypatch.setattr(svc, "get_numpy_folder", _get_numpy_folder)
    monkeypatch.setattr(svc, "get_aligned_numpy_folder", _get_aligned_numpy_folder)

    png_files = [tmp_path / f"meas_TE{te}us_magnitude.png" for te in tes_png]
    return png_files, destino_raiz / "complex_alineadas"


def test_cobertura_completa_no_se_queja(tmp_path, monkeypatch):
    """El caso sano: tantos PNG como NPY, y se alinean todos."""
    png_files, destino = _montar(
        tmp_path, monkeypatch, TE_COMPLETOS, TE_COMPLETOS
    )
    svc._alinear_npy_con_transformaciones(
        "2026-07-20", "estudio", "cs", _AlineadorFalso(len(png_files)), png_files
    )
    assert len(list(destino.glob("*.npy"))) == len(TE_COMPLETOS)


def test_cobertura_parcial_aborta_y_no_deja_carpeta(tmp_path, monkeypatch):
    """
    4 PNG contra 12 NPY: el caso de 203802. Tiene que abortar Y limpiar.

    Que la carpeta no quede es tan importante como la excepción: quien llama
    captura el error y sigue, así que una carpeta superviviente con 4 ecos
    seguiría siendo elegida por el resolvedor.
    """
    png_files, destino = _montar(
        tmp_path, monkeypatch, TE_COMPLETOS, TE_COMPLETOS[:4]
    )
    with pytest.raises(RuntimeError, match="Cobertura parcial"):
        svc._alinear_npy_con_transformaciones(
            "2026-07-09", "estudio", "cs", _AlineadorFalso(len(png_files)), png_files
        )
    assert not destino.exists(), (
        "Quedó la carpeta con cobertura parcial: el resolvedor la elegiría y "
        "ajustaría T2* sobre 4 ecos en vez de 12."
    )


def test_un_protocolo_repetido_se_alinea_entero(tmp_path, monkeypatch):
    """
    Un TE repetido NO es un error: es otro punto del ajuste. Se alinea y ya.

    OJO, ESTE TEST SUSTITUYE A UNO QUE EXIGÍA LO CONTRARIO.

    La primera versión de esta guarda abortaba cuando había TEs repetidos,
    dando por sentado que el TE identifica una adquisición. **No es cierto:**
    el protocolo no es fijo —puede ser de 12 ecos, de 20, o repetirse entero— y
    cuando se repite quedan dos ficheros con el mismo TE. Ambos son datos
    buenos: el ajuste ya los usa como réplicas.

    Caso real: `TIBIA-20000519211328` tiene el protocolo de 11 ecos hecho dos
    veces (MID21-31 y MID32-42), y las dos repeticiones difieren un 1-3 % en
    señal y menos de 1.4 px. Abortar dejaba sin alinear un estudio válido; y
    antes de eso, emparejar por TE se quedaba con la mitad en silencio.

    El arreglo real es emparejar por **MID**, que sí identifica la adquisición.
    Con eso las repeticiones dejan de ser un caso especial.
    """
    tes = TE_COMPLETOS[:11] * 2
    origen = tmp_path / "numpy" / "complex"
    origen.mkdir(parents=True)
    # Dos repeticiones completas, con MID distintos como en el estudio real.
    for i, te in enumerate(tes):
        mid = 21 + i
        np.save(origen / f"meas_MID{mid:05d}_TE{te}us_complex.npy",
                np.ones((8, 8), dtype=np.complex64))

    monkeypatch.setattr(svc, "get_numpy_folder",
                        lambda d, f, a, s="complex": tmp_path / "numpy" / s)
    monkeypatch.setattr(svc, "get_aligned_numpy_folder",
                        lambda d, f, a, s="complex": tmp_path / "numpy" / f"{s}_alineadas")

    png_files = [tmp_path / f"meas_MID{21 + i:05d}_TE{te}us_magnitude.png"
                 for i, te in enumerate(tes)]
    svc._alinear_npy_con_transformaciones(
        "2026-05-30", "estudio", "cs", _AlineadorFalso(len(png_files)), png_files
    )

    destino = tmp_path / "numpy" / "complex_alineadas"
    salida = sorted(p.name for p in destino.glob("*.npy"))
    assert len(salida) == 22, (
        f"Se alinearon {len(salida)} de 22. Un protocolo repetido tiene que "
        "alinearse ENTERO: cada repetición es un punto más, no un duplicado a "
        "descartar."
    )
    # Y cada MID debe aparecer exactamente una vez: nada se ha colapsado.
    mids = sorted(re.search(r"MID(\d+)", n).group(1) for n in salida)
    assert len(set(mids)) == 22, f"Se colapsaron ficheros distintos: {mids}"


def test_mismo_MID_dos_veces_si_aborta(tmp_path, monkeypatch):
    """
    Lo que sí es irresoluble: dos ficheros con el MISMO MID.

    Es la misma adquisición por duplicado, y no hay forma de saber a cuál
    corresponde cada transformación. Aquí abortar y limpiar sigue siendo lo
    correcto — a diferencia del TE repetido, que es dato legítimo.
    """
    origen = tmp_path / "numpy" / "complex"
    origen.mkdir(parents=True)
    for suf in ("a", "b"):
        np.save(origen / f"meas_MID00021_TE20us_{suf}_complex.npy",
                np.ones((8, 8), dtype=np.complex64))

    monkeypatch.setattr(svc, "get_numpy_folder",
                        lambda d, f, a, s="complex": tmp_path / "numpy" / s)
    monkeypatch.setattr(svc, "get_aligned_numpy_folder",
                        lambda d, f, a, s="complex": tmp_path / "numpy" / f"{s}_alineadas")

    png_files = [tmp_path / "meas_MID00021_TE20us_magnitude.png"]
    with pytest.raises(RuntimeError, match="Claves repetidas"):
        svc._alinear_npy_con_transformaciones(
            "2026-05-30", "estudio", "cs", _AlineadorFalso(len(png_files)), png_files
        )
    assert not (tmp_path / "numpy" / "complex_alineadas").exists()


def test_abortar_barre_una_salida_ANTERIOR(tmp_path, monkeypatch):
    """
    Abortar tiene que limpiar también lo que dejó una ejecución previa.

    La primera versión de esta guarda validaba ANTES de resolver `destino`, así
    que al abortar no borraba nada y una carpeta parcial escrita antes del
    arreglo sobrevivía intacta — justo el estado que se quería eliminar. Se
    detectó al re-alinear 2026-05-30/193540, que siguió mostrando 11 de 22
    después de desplegar el arreglo.
    """
    tes = TE_COMPLETOS[:11] * 2
    png_files, destino = _montar(
        tmp_path, monkeypatch, tes, TE_COMPLETOS[:11], sufijo="dup"
    )

    # Salida parcial de una ejecución anterior, como la que había en disco.
    destino.mkdir(parents=True)
    for te in TE_COMPLETOS[:11]:
        np.save(destino / f"viejo_TE{te}us.npy", np.ones((8, 8), dtype=np.float32))

    with pytest.raises(RuntimeError, match="Claves repetidas"):
        svc._alinear_npy_con_transformaciones(
            "2026-05-30", "estudio", "cs", _AlineadorFalso(len(png_files)), png_files
        )
    assert not destino.exists(), (
        "Sobrevivió la salida de la ejecución anterior: el resolvedor la "
        "seguiría eligiendo pese a que la alineación se rechazó."
    )


def test_fallar_en_complex_no_deja_intacto_magnitude(tmp_path, monkeypatch):
    """
    Un fallo en `complex` no puede dejar sin barrer la salida de `magnitude`.

    El bucle es `for subtipo in ("complex", "magnitude")`. Cuando la guarda hacía
    `raise` directo, la excepción salía de la función entera y `magnitude` no se
    procesaba NUNCA, así que una salida parcial suya de una ejecución anterior
    sobrevivía intacta. Mismo descuido que B4 —limpiar lo de delante y olvidar lo
    de al lado—, pero entre subtipos en vez de entre ejecuciones.

    Medido en disco: 4 estudios con `complex_alineadas` ausente y
    `magnitude_alineadas` con 11 ecos (2026-05-30/193540, 2026-06-13/153711,
    /155005 y /160727).

    No tenía impacto clínico porque `resolver_serie` no lee
    `numpy/magnitude_alineadas` — pero deja en disco un estado que aparenta
    alineación válida, y bastaría añadir ese subtipo al resolvedor para que lo
    fuera de verdad.
    """
    # `complex` lleva un TE corrupto que no casa con ningún PNG -> cobertura
    # parcial -> aborta. Es exactamente el caso de 153711 (TE812200us).
    tes_rotos = TE_COMPLETOS[:11] + [812200]
    for sub, tes in (("complex", tes_rotos), ("magnitude", tes_rotos)):
        d = tmp_path / "numpy" / sub
        d.mkdir(parents=True)
        for te in tes:
            np.save(d / f"meas_TE{te}us_{sub}.npy", np.ones((8, 8), dtype=np.float32))

    # Salida PREVIA parcial de magnitude, como la que había en disco.
    previa = tmp_path / "numpy" / "magnitude_alineadas"
    previa.mkdir(parents=True)
    for te in TE_COMPLETOS[:11]:
        np.save(previa / f"viejo_TE{te}us.npy", np.ones((8, 8), dtype=np.float32))

    monkeypatch.setattr(svc, "get_numpy_folder",
                        lambda d, f, a, s="complex": tmp_path / "numpy" / s)
    monkeypatch.setattr(svc, "get_aligned_numpy_folder",
                        lambda d, f, a, s="complex": tmp_path / "numpy" / f"{s}_alineadas")

    png_files = [tmp_path / f"meas_TE{te}us_magnitude.png" for te in TE_COMPLETOS]
    with pytest.raises(RuntimeError, match="Cobertura parcial"):
        svc._alinear_npy_con_transformaciones(
            "2026-06-13", "estudio", "cs", _AlineadorFalso(len(png_files)), png_files
        )

    assert not (tmp_path / "numpy" / "complex_alineadas").exists()
    assert not previa.exists(), (
        "Sobrevivió `magnitude_alineadas` porque el fallo de `complex` abortó el "
        "bucle antes de llegar a ella. Cada subtipo debe limpiar lo suyo."
    )


# ── B6: la carpeta PNG alineada acumulaba huérfanos ──────────────────────────

class _ManagerFalso:
    """Recoge el desenlace del job sin depender del manager real."""

    def __init__(self):
        self.estado = None
        self.error = None

    def mark_running(self, job_id):
        self.estado = "running"

    def mark_completed(self, job_id, aligned_folder=None, metrics=None):
        self.estado = "completed"

    def mark_failed(self, job_id, error=None):
        self.estado = "failed"
        self.error = error


def test_png_alineados_huerfanos_se_borran(tmp_path, monkeypatch):
    """
    Un PNG alineado que ya no existe en el origen no puede quedarse.

    La carpeta de destino no se vaciaba antes de escribir, así que un fichero de
    una ejecución anterior con OTRO nombre de TE se quedaba para siempre. Medido:
    tres estudios con 13 PNG alineados sobre 12 de origen, el sobrante con
    `TE812200us` — 812 ms en una serie que acaba en 25 ms.

    Esto SÍ está en la ruta de lectura: `png/{tipo}_alineadas` es candidato de
    `resolver_serie`. En un estudio sin `numpy/`, ese eco fantasma entraría en el
    ajuste T2* y daría un número plausible y mal.

    Se comprueba además que NO se toca lo que no es nuestro: en esa carpeta viven
    `metrics.json` y los previews de ROI, y un rmtree se los llevaría por delante.
    """
    origen = tmp_path / "png" / "magnitude"
    destino = tmp_path / "png" / "magnitude_alineadas"
    origen.mkdir(parents=True)
    destino.mkdir(parents=True)

    tes = [20, 50, 100]
    for te in tes:
        img = np.zeros((64, 64), dtype=np.uint16)
        img[20:44, 20:44] = 40000
        cv2.imwrite(str(origen / f"meas_TE{te}us_magnitude.png"), img)

    # Residuo de una ejecución anterior, con un TE que ya no existe en el origen.
    huerfano = destino / "meas_TE812200us_magnitude.png"
    cv2.imwrite(str(huerfano), np.zeros((64, 64), dtype=np.uint16))
    # Vecinos que NO son nuestros y deben sobrevivir.
    preview = destino / "preview_rois_cortical_20260613_213149.jpg"
    cv2.imwrite(str(preview), np.zeros((32, 32), dtype=np.uint8))

    monkeypatch.setattr(svc, "get_original_folder", lambda *a, **k: origen)
    monkeypatch.setattr(svc, "get_aligned_folder", lambda *a, **k: destino)
    monkeypatch.setattr(svc, "get_aligned_nginx_url", lambda *a, **k: "/x")
    # La rama NPY no interviene aquí: sin carpeta de origen, se salta sola.
    monkeypatch.setattr(svc, "get_numpy_folder",
                        lambda d, f, a, s="complex": tmp_path / "no_existe" / s)

    manager = _ManagerFalso()
    svc.run_alignment("job", "2026-06-13", "estudio", "cs", "magnitude", manager)

    assert manager.estado == "completed", f"La alineación falló: {manager.error}"
    assert not huerfano.exists(), (
        "El PNG huérfano sobrevivió: entraría en el ajuste como un eco más, con "
        "un TE de 812 ms en una serie que acaba en 25 ms."
    )
    assert preview.exists(), (
        "Se borró el preview de ROI. Sólo deben barrerse los PNG huérfanos: en "
        "esta carpeta también viven metrics.json y los previews."
    )
    quedan = sorted(p.name for p in destino.glob("*.png"))
    assert quedan == sorted(p.name for p in origen.glob("*.png")), (
        f"La carpeta alineada no refleja el origen: {quedan}"
    )
