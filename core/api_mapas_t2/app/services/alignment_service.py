"""
Servicio de alineación de imágenes MRI.

Expone AlineadorImagenes como tarea asíncrona de fondo.
Las imágenes alineadas se guardan en una subcarpeta separada;
NUNCA se modifican los archivos PNG originales.

Estructura de salida:
  RESULTS_DIR/{date}/{folder}/{algorithm}/png/{image_type}_alineadas/
    *.png               ← copias alineadas con mismos nombres
    metrics.json        ← métricas del proceso (para evitar recalcular)
  RESULTS_DIR/{date}/{folder}/{algorithm}/numpy/
    complex_alineadas/        ← MÓDULO de los complejos, alineado (sin fase)
    complex_fase_alineadas/   ← los complejos alineados CON SU FASE
    magnitude_alineadas/      ← magnitud uint16, alineada
"""

import json
import logging
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

# ── Módulos científicos (no modificar) ───────────────────────────────────────
SCIENTIFIC_SRC = Path(__file__).parent.parent.parent / "src"
if str(SCIENTIFIC_SRC) not in sys.path:
    sys.path.insert(0, str(SCIENTIFIC_SRC))

import registro_julia
from alineacion_imagenes import AlineadorImagenes, ConfiguracionAlineacion

from app.core.align_job_manager import AlignJobManager, align_job_manager
from app.core.config import RESULTS_DIR, VALID_ALGORITHMS, VALID_IMAGE_TYPES
from app.schemas.alignment import AlignMetrics


# ── Errores ───────────────────────────────────────────────────────────────────

class AlignError(Exception):
    """Error en el proceso de alineación."""


class AlignFolderNotFoundError(AlignError):
    pass


# ── Helpers de ruta ───────────────────────────────────────────────────────────


logger = logging.getLogger(__name__)

def _validate_path_components(
    date: str, folder: str, algorithm: str, image_type: str
) -> None:
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        raise ValueError(f"Formato de fecha inválido: {date}")
    if "/" in folder or "\\" in folder or ".." in folder:
        raise ValueError(f"Nombre de carpeta inválido: {folder}")
    if algorithm.lower() not in VALID_ALGORITHMS:
        raise ValueError(f"Algoritmo inválido: {algorithm}")
    if image_type.lower() not in VALID_IMAGE_TYPES:
        raise ValueError(f"Tipo de imagen inválido: {image_type}")


def get_original_folder(
    date: str, folder: str, algorithm: str, image_type: str
) -> Path:
    """Ruta a la carpeta con los PNGs originales."""
    return (
        Path(RESULTS_DIR)
        / date
        / folder
        / algorithm.lower()
        / "png"
        / image_type.lower()
    )


def get_aligned_folder(
    date: str, folder: str, algorithm: str, image_type: str
) -> Path:
    """Ruta a la carpeta de salida de imágenes alineadas."""
    return (
        Path(RESULTS_DIR)
        / date
        / folder
        / algorithm.lower()
        / "png"
        / f"{image_type.lower()}_alineadas"
    )


def get_aligned_nginx_url(
    date: str, folder: str, algorithm: str, image_type: str
) -> str:
    """URL nginx para acceder a las imágenes alineadas desde el frontend."""
    return f"/resultados/{date}/{folder}/{algorithm}/png/{image_type}_alineadas/"


def _sorted_pngs(folder: Path) -> List[Path]:
    """Retorna los PNGs ordenados por TE extraído del nombre de archivo."""

    def _te(p: Path) -> float:
        patterns = [r"TE(\d+)us", r"_(\d+)_US", r"_(\d+)US[_.]", r"TE_?(\d+)", r"echo_?(\d+)"]
        for pat in patterns:
            m = re.search(pat, p.name, re.IGNORECASE)
            if m:
                return float(m.group(1))
        return float("inf")

    return sorted(folder.glob("*.png"), key=lambda p: (_te(p),p.name))


# ── Lectura de métricas previas ───────────────────────────────────────────────

METRICS_FILE = "metrics.json"

#: Clave de `metrics.json` con cuántos ecos complejos CON FASE quedaron
#: alineados (`numpy/complex_fase_alineadas/`). Va junto a las métricas pero NO
#: es un campo de `AlignMetrics`: ese schema es copia literal del de
#: tricomponent y un test lo exige byte a byte. Ausente = esta alineación es
#: anterior a la serie, o no pudo escribirla.
CLAVE_COMPLEJOS_ALINEADOS = "complejos_alineados"


def _load_saved_metrics(aligned_folder: Path) -> Optional[AlignMetrics]:
    """Carga métricas desde metrics.json si existe."""
    metrics_path = aligned_folder / METRICS_FILE
    if not metrics_path.exists():
        return None
    try:
        data = json.loads(metrics_path.read_text(encoding="utf-8"))
        return AlignMetrics(**data)
    except Exception:
        return None


def _save_metrics(
    aligned_folder: Path,
    metrics: AlignMetrics,
    extra: Optional[Dict[str, object]] = None,
) -> None:
    """Escribe metrics.json. `extra` son claves propias de este módulo, que van
    al lado de las métricas sin tocar `AlignMetrics` (ver
    `CLAVE_COMPLEJOS_ALINEADOS`)."""
    datos = metrics.model_dump()
    if extra:
        datos.update(extra)
    metrics_path = aligned_folder / METRICS_FILE
    metrics_path.write_text(
        json.dumps(datos, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _complejos_alineados_guardados(aligned_folder: Path) -> Optional[int]:
    """Cuántos ecos complejos con fase dejó escritos esta alineación.

    Se lee del JSON, no de `AlignMetrics`, que no conoce la clave. None si la
    clave falta o no trae un entero."""
    try:
        datos = json.loads(
            (aligned_folder / METRICS_FILE).read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    valor = datos.get(CLAVE_COMPLEJOS_ALINEADOS) if isinstance(datos, dict) else None
    if isinstance(valor, bool) or not isinstance(valor, int):
        return None
    return valor


# ── Verificación de alineación previa ────────────────────────────────────────

def check_existing_alignment(
    date: str, folder: str, algorithm: str, image_type: str
) -> Tuple[bool, Optional[AlignMetrics]]:
    """
    Retorna (existe, métricas) si la carpeta _alineadas ya existe, contiene PNGs
    y la alineación dejó escrita la serie compleja con fase.

    Esa serie (`numpy/complex_fase_alineadas/`) es la única entrada de la
    separación agua/grasa. Una alineación anterior a ella tiene los PNG pero no
    la serie, así que NO cuenta como existente: se repite (es determinista, los
    PNG alineados salen iguales) y así los estudios ya alineados la consiguen
    sin que nadie tenga que acordarse de forzar nada.
    """
    aligned_folder = get_aligned_folder(date, folder, algorithm, image_type)
    if not aligned_folder.exists():
        return False, None
    pngs = list(aligned_folder.glob("*.png"))
    if not pngs:
        return False, None
    metrics = _load_saved_metrics(aligned_folder)
    if metrics is None or _complejos_alineados_guardados(aligned_folder) is None:
        logger.info(
            "Alineación previa sin la serie compleja con fase: se repite (%s).",
            aligned_folder,
        )
        return False, metrics
    original = get_original_folder(date,folder,algorithm,image_type)
    if original.is_dir():
        try:
            raw = _sorted_pngs(original)
            if (not raw or metrics.n_imagenes!=len(raw) or
                    {p.name for p in raw}!={p.name for p in pngs}):
                return False, metrics
            stamp=(aligned_folder/METRICS_FILE).stat().st_mtime_ns
            if any(p.stat().st_mtime_ns>stamp for p in raw):
                return False, metrics
            if any(cv2.imread(str(p),cv2.IMREAD_UNCHANGED) is None for p in pngs):
                return False, metrics
            for kind in ("complex","magnitude"):
                inputs=list(get_numpy_folder(date,folder,algorithm,kind).glob("*.npy"))
                if any(p.stat().st_mtime_ns>stamp for p in inputs):
                    return False, metrics
                if not inputs:
                    if kind=="complex" and _complejos_alineados_guardados(aligned_folder):
                        return False, metrics
                    continue
                expected={p.name for p in inputs}
                for target in (("complex","complex_fase") if kind=="complex" else ("magnitude",)):
                    dest=get_aligned_numpy_folder(date,folder,algorithm,target)
                    outputs=list(dest.glob("*.npy"))
                    if target=="complex_fase":
                        expected={p.name for p in inputs if _es_complejo(p)}
                        if _complejos_alineados_guardados(aligned_folder)!=len(expected):
                            return False, metrics
                    if {p.name for p in outputs}!=expected:
                        return False, metrics
                    for file in outputs:
                        data=np.load(file,allow_pickle=False)
                        if data.ndim!=2 or not np.isfinite(data).all() or (
                                target=="complex_fase" and not np.iscomplexobj(data)):
                            return False, metrics
        except (OSError,ValueError,EOFError):
            return False, metrics
    return True, metrics


# ── Tarea de fondo: proceso de alineación ────────────────────────────────────

def get_numpy_folder(
    date: str, folder: str, algorithm: str, subtipo: str = "complex"
) -> Path:
    """Carpeta NPY de origen. `complex` es el crudo, sin echo_scale_factor."""
    return Path(RESULTS_DIR) / date / folder / algorithm.lower() / "numpy" / subtipo


#: Subtipo de salida de los complejos alineados CON su fase →
#: `numpy/complex_fase_alineadas/`. Es la entrada de la separación agua/grasa.
SUBTIPO_COMPLEJO_CON_FASE = "complex_fase"


def get_aligned_numpy_folder(
    date: str, folder: str, algorithm: str, subtipo: str = "complex"
) -> Path:
    """Carpeta de salida de los NPY alineados."""
    return (
        Path(RESULTS_DIR) / date / folder / algorithm.lower()
        / "numpy" / f"{subtipo}_alineadas"
    )


def get_aligned_complex_folder(date: str, folder: str, algorithm: str) -> Path:
    """`numpy/complex_fase_alineadas/`: los ecos complejos alineados, con su fase."""
    return get_aligned_numpy_folder(
        date, folder, algorithm, SUBTIPO_COMPLEJO_CON_FASE
    )


def _es_complejo(path: Path) -> bool:
    """Dice si un `.npy` guarda complejos, leyendo sólo la cabecera."""
    try:
        return np.load(str(path), mmap_mode="r").dtype.kind == "c"
    except Exception:
        # Ilegible aquí: se deja pasar para que falle al leerlo, con su nombre.
        return True


def _alinear_npy_con_transformaciones(
    date: str, folder: str, algorithm: str,
    alineador, png_files: List[Path],
) -> int:
    """
    Aplica al NPY las transformaciones YA calculadas sobre los PNG.

    POR QUÉ ESTIMAR EN PNG Y APLICAR AL NPY
    ---------------------------------------
    El PNG tiene mejor contraste —para eso lleva el `echo_scale_factor`— y la
    ECC registra mejor sobre él. El NPY es el que se mide. Estimar y aplicar no
    tienen por qué usar la misma imagen, y así se aprovecha lo bueno de cada
    una.

    Se REUTILIZAN las matrices en vez de volver a registrar: una sola
    registración aplicada a los dos formatos, de modo que no puedan divergir.

    SIN ESTO, alinear en mapas-t2 dejaba `numpy/complex_alineadas/` inexistente,
    así que el resolvedor de la Etapa 2 nunca podía elegir su primera opción y
    el mapa T2 seguía calculándose sobre PNG. El mecanismo estaba, pero no había
    de dónde leer.

    Portado de `api_modelo_tricomponente/app/services/alignment_service.py`,
    donde ya estaba resuelto y probado.

    Se empareja por el TE del nombre, no por orden de directorio, para no
    depender de que ambos listados coincidan.

    TRES salidas, con la misma registración:

      complex_alineadas        MÓDULO de los complejos. `cv2.warpAffine` no admite
                               dtype complejo, y el mapa T2* total mide la magnitud.
      complex_fase_alineadas   los complejos CON su fase. La misma transformación
                               aplicada a la parte real y a la imaginaria por
                               separado, que es lo único que `warpAffine` admite:
                               interpolar un campo complejo es interpolar sus dos
                               componentes. Es la entrada de la separación
                               agua/grasa (hmrGC), que sin la fase no distingue
                               grasa de agua.
      magnitude_alineadas      la magnitud en cuentas.

    El contenido de `complex_alineadas` NO se toca: es la que leen el mapa T2*
    total y el tricomponente, y esperan una magnitud.

    Retorna cuántos ecos complejos con fase quedaron escritos; 0 si la
    reconstrucción no guarda complejos.
    """
    def _te_de(nombre: str) -> float:
        for pat in (r"TE(\d+)us", r"_(\d+)_US", r"_(\d+)US[_.]", r"TE_?(\d+)"):
            m = re.search(pat, nombre, re.IGNORECASE)
            if m:
                return float(m.group(1))
        return float("inf")

    def _clave(nombre: str):
        """
        Clave de emparejamiento PNG <-> NPY. Se prefiere el MID.

        Emparejar por TE parecía natural, pero el TE NO identifica una
        adquisición: un protocolo repetido deja dos ficheros con el mismo TE.
        Medido en una serie con el protocolo de 11 ecos hecho
        dos veces seguidas (MID21-31 y MID32-42): 22 ficheros para 11 TEs.
        Emparejando por TE, la mitad se perdía sin decir nada.

        El MID sí es único por adquisición, y PNG y NPY comparten nombre base,
        así que empareja exactamente el par correcto y las repeticiones dejan de
        ser un caso especial. Las dos repeticiones de ese sujeto son válidas
        —difieren un 1-3 % en señal y menos de 1.4 px— y el ajuste ya las usa
        como réplicas, así que descartar una habría tirado datos buenos.

        Se cae a TE sólo si no hay MID en el nombre, para no romper series
        antiguas nombradas de otra forma.
        """
        m = re.search(r"MID(\d+)", nombre, re.IGNORECASE)
        return ("mid", m.group(1)) if m else ("te", _te_de(nombre))

    # Los fallos se ACUMULAN en vez de abortar el bucle. Con `raise` directo, un
    # fallo en `complex` salía de la función y `magnitude` no se procesaba nunca,
    # de modo que una salida parcial suya de una ejecución anterior sobrevivía
    # intacta. Es el mismo descuido que ya costó B4 —limpiar lo de delante y
    # olvidar lo de al lado—, aquí entre subtipos en vez de entre ejecuciones.
    # Medido: 4 estudios con `complex_alineadas` ausente y `magnitude_alineadas`
    # con 11 ecos. Ahora cada subtipo limpia lo suyo pase lo que pase, y se lanza
    # al final con el resumen de todos.
    fallos: List[str] = []
    con_fase_escritos = 0

    # `complex_fase` sale del MISMO crudo que `complex`: es el mismo fichero leído
    # de otra manera, no otra adquisición.
    for subtipo, origen_subtipo, con_fase in (
        ("complex", "complex", False),
        (SUBTIPO_COMPLEJO_CON_FASE, "complex", True),
        ("magnitude", "magnitude", False),
    ):
        origen = get_numpy_folder(date, folder, algorithm, origen_subtipo)
        if not origen.exists():
            continue
        npys = list(origen.glob("*.npy"))
        if con_fase:
            # Sin fase no hay nada que conservar: una reconstrucción que guardó
            # sólo magnitudes no deja esta carpeta, y la separación lo dirá.
            npys = [p for p in npys if _es_complejo(p)]
        if not npys:
            continue

        # `destino` se resuelve ANTES de cualquier validación: si se aborta, hay
        # que barrer también lo que dejara una ejecución anterior. Abortar sin
        # limpiar dejaría en pie una carpeta parcial de antes del arreglo, que es
        # exactamente el estado que se quiere eliminar.
        destino = get_aligned_numpy_folder(date, folder, algorithm, subtipo)

        # Se empareja por MID, que identifica la adquisición. NO por TE.
        #
        # El número de ecos NO es fijo: un protocolo puede ser de 12, de 20, o
        # repetirse entero. Un TE que aparece dos veces es simplemente OTRO
        # PUNTO del ajuste, no un error — se alinea y se usa como cualquier
        # otro. Emparejar por TE colapsaba esos pares y perdía la mitad de los
        # ficheros en silencio, que era el fallo real.
        #
        # Una versión anterior "arreglaba" esto abortando cuando había TEs
        # repetidos. Estaba MAL: daba por sentado que el TE es único, cosa que
        # el protocolo no garantiza, y dejaba sin alinear un estudio cuyos datos
        # son perfectamente válidos. Con clave por MID el caso deja de ser
        # especial y no hace falta ninguna guarda.
        por_clave: Dict[tuple, Path] = {}
        ambiguos: Dict[tuple, int] = {}
        for p in npys:
            k = _clave(p.name)
            if k in por_clave:
                ambiguos[k] = ambiguos.get(k, 1) + 1
            por_clave[k] = p
        if ambiguos:
            # Dos ficheros con el MISMO MID sí es irresoluble: son la misma
            # adquisición por duplicado y no hay forma de saber cuál vale.
            shutil.rmtree(destino, ignore_errors=True)
            fallos.append(
                f"Claves repetidas en {subtipo}: "
                + ", ".join(f"{k[0]}={k[1]} x{n}" for k, n in sorted(ambiguos.items()))
                + f" ({len(npys)} ficheros para {len(por_clave)} claves distintas). "
                "No se puede decidir qué fichero corresponde a cada transformación."
            )
            continue

        destino.mkdir(parents=True, exist_ok=True)

        # Only the phase series is exclusively managed by hmrGC.
        if con_fase:
            esperados = {p.name for p in npys}
            for huerfano in destino.glob("*.npy"):
                if huerfano.name not in esperados:
                    logger.warning("Complejo alineado huérfano: %s. Se borra.", huerfano.name)
                    huerfano.unlink()

        guardados = 0
        for idx, png_path in enumerate(png_files):
            src = por_clave.get(_clave(png_path.name))
            if src is None or idx >= len(alineador.transformaciones):
                continue

            datos = np.load(str(src))
            img = (np.abs(datos) if np.iscomplexobj(datos) else datos).astype(np.float32)

            matriz = alineador.transformaciones[idx]
            metodo = ""
            if idx < len(alineador.metricas_alineacion):
                metodo = alineador.metricas_alineacion[idx].get("metodo", "")

            # La imagen de REFERENCIA guarda `np.eye(3)` —una identidad 3x3—
            # mientras el resto guarda matrices 2x3 de ECC. `cv2.warpAffine`
            # sólo acepta 2x3 y aborta con "M0.rows == 2 && M0.cols == 3".
            #
            # Medido: la primera versión de esto reventaba en el primer eco y la
            # excepción se tragaba entera, dejando `complex_alineadas/` creada
            # pero VACÍA — con lo que el resolvedor caía a PNG y nada delataba
            # que la alineación NPY no había hecho nada.
            #
            # Se recorta a 2x3, que para una identidad es exactamente lo mismo.
            if matriz.shape == (3, 3):
                matriz = matriz[:2, :]

            if con_fase:
                real = alineador._aplicar_transformacion(
                    datos.real.astype(np.float32), matriz, metodo
                )
                imag = alineador._aplicar_transformacion(
                    datos.imag.astype(np.float32), matriz, metodo
                )
                np.save(str(destino / src.name), (real + 1j * imag).astype(np.complex64))
                con_fase_escritos += 1
            else:
                np.save(str(destino / src.name),
                        alineador._aplicar_transformacion(img, matriz, metodo))
            guardados += 1

        if guardados < len(por_clave):
            # Cobertura PARCIAL, no sólo vacía. Es el caso peligroso: la carpeta
            # existe, el resolvedor la elige, y el ajuste sale adelante sobre los
            # ecos que hubiera — con menos puntos de los que el informe dice.
            #
            # Medido: un estudio con 4 PNG y 12 NPY alineaba 4 y registraba
            # "4/4" en el log, porque se comparaba contra len(png_files) en vez
            # de contra los NPY que había que cubrir. Parecía correcto.
            #
            # Se compara contra los NPY que hay, sin suponer ningún número de
            # ecos: el protocolo puede ser de 12, de 20 o repetirse entero.
            #
            # Se borra lo escrito: dejar una parte es peor que no dejar nada,
            # porque no hay forma de distinguirlo de una serie corta legítima.
            shutil.rmtree(destino, ignore_errors=True)
            if con_fase:
                con_fase_escritos = 0
            fallos.append(
                f"Cobertura parcial en {subtipo}: {guardados} de {len(por_clave)} "
                f"ficheros ({len(png_files)} PNG disponibles para estimar). Faltan "
                "transformaciones para el resto, típicamente porque la carpeta "
                "de PNG está incompleta. Se descarta la alineación NPY entera."
            )
            continue

        logger.info("NPY alineados (%s): %d/%d -> %s",
                    subtipo, guardados, len(por_clave), destino.name)

    if fallos:
        raise RuntimeError(" | ".join(fallos))
    return con_fase_escritos


def run_alignment(job_id, date, folder, algorithm, image_type, manager=align_job_manager, force=False):
    """The shared reconstruction mount coordinates Mapas and Analysis workers."""
    import os
    try:
        original=get_original_folder(date,folder,algorithm,image_type)
        if not original.is_dir():
            raise AlignFolderNotFoundError(f"Carpeta de imágenes no encontrada: {original}")
        with (original.parent/".alignment.lock").open("a+b") as lock:
            if os.name=="nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(),msvcrt.LK_LOCK,1)
            else:
                import fcntl
                fcntl.flock(lock,fcntl.LOCK_EX)
            args=(date,folder,algorithm,image_type)
            if not force:
                valid,metrics=check_existing_alignment(*args)
                if valid:
                    manager.mark_completed(job_id,aligned_folder=get_aligned_nginx_url(*args),metrics=metrics)
                    return
            # A failed forced run must not leave the previous completion marker.
            (get_aligned_folder(*args)/METRICS_FILE).unlink(missing_ok=True)
            _compute_alignment(job_id,*args,manager)
    except Exception as exc:
        manager.mark_failed(job_id,error=str(exc))


def ensure_alignment(date,folder,algorithm,image_type="magnitude"):
    args=(date,folder,algorithm,image_type)
    _validate_path_components(*args)
    if not check_existing_alignment(*args)[0]:
        job=align_job_manager.create(*args)
        run_alignment(job.job_id,*args)
        if job.error or not check_existing_alignment(*args)[0]:
            raise AlignError("No hay imágenes alineadas completas: "+(job.error or "cobertura incompleta"))


def _compute_alignment(
    job_id: str,
    date: str,
    folder: str,
    algorithm: str,
    image_type: str,
    manager: AlignJobManager = align_job_manager,
) -> None:
    """
    Ejecuta la alineación como tarea de fondo (BackgroundTasks de FastAPI).

    1. Lee PNGs originales (sorted by TE).
    2. Llama AlineadorImagenes.alinear_serie().
    3. Guarda los PNGs alineados en la carpeta _alineadas/.
    4. Escribe metrics.json.
    5. Actualiza el job con estado COMPLETED o FAILED.
    """
    manager.mark_running(job_id)

    try:
        original_folder = get_original_folder(date, folder, algorithm, image_type)
        if not original_folder.exists():
            raise AlignFolderNotFoundError(
                f"Carpeta de imágenes no encontrada: {original_folder}"
            )

        png_files = _sorted_pngs(original_folder)
        if not png_files:
            raise AlignError(f"No se encontraron PNGs en: {original_folder}")

        # Leer imágenes preservando bit-depth original
        imagenes: List[np.ndarray] = []
        for p in png_files:
            img = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
            if img is None:
                raise AlignError(f"No se pudo leer: {p.name}")
            imagenes.append(img)

        # Ejecutar alineación (sin verbose para no mezclar logs)
        config = ConfiguracionAlineacion(metodo="ecc")
        alineador = AlineadorImagenes(config=config)
        imagenes_alineadas, metricas_raw = alineador.alinear_serie(
            imagenes, verbose=False
        )

        if any(not r.get("exitoso",True) for r in alineador.metricas_alineacion):
            raise AlignError("ECC no convergió en todos los ecos. No se publica una serie parcial.")

        # Crear carpeta de salida (dentro del árbol de /results)
        aligned_folder = get_aligned_folder(date, folder, algorithm, image_type)
        aligned_folder.mkdir(parents=True, exist_ok=True)

        # Guardar PNGs alineados con los mismos nombres
        for png_path, img_alineada in zip(png_files, imagenes_alineadas):
            out_path = aligned_folder / png_path.name
            cv2.imwrite(str(out_path), img_alineada)

        # La carpeta de destino NO se vacía antes de escribir, así que un PNG de
        # una ejecución anterior con OTRO nombre de TE se quedaba para siempre.
        # Medido: tres estudios con 13 PNG alineados sobre 12 de origen, el
        # sobrante con TE=812200us —812 ms en una serie que acaba en 25 ms—,
        # residuo de un nombre que después se corrigió en el origen.
        #
        # Importa porque `png/{tipo}_alineadas` es candidato de `resolver_serie`:
        # en un estudio sin `numpy/`, el ajuste T2* leería ese eco fantasma y
        # daría un número plausible y mal, sin avisar de nada.
        #
        # Se borran SÓLO los PNG huérfanos. Aquí viven también `metrics.json` y
        # los previews de ROI, que no son nuestros: un rmtree se los llevaría.
        esperados = {p.name for p in png_files}
        for huerfano in aligned_folder.glob("*.png"):
            if huerfano.name not in esperados:
                logger.warning(
                    "PNG alineado huérfano: %s no existe en %s. Se borra para "
                    "que no entre en el ajuste como un eco más.",
                    huerfano.name, original_folder.name,
                )
                huerfano.unlink()

        # Construir métricas de respuesta
        metrics = AlignMetrics(
            desplazamiento_promedio=float(
                metricas_raw.get("desplazamiento_promedio", 0.0)
            ),
            desplazamiento_max=float(
                metricas_raw.get("desplazamiento_max", 0.0)
            ),
            n_imagenes=int(metricas_raw.get("num_imagenes", len(imagenes))),
        )
        _save_metrics(aligned_folder, metrics)

        # Propagar la MISMA alineación al NPY, que es la ruta de cuantificación.
        # Mantener el contrato de previsualización incluso sin cobertura NPY.
        audit = {"backend": registro_julia.backend(),
                 "matrices": [x[:2].tolist() for x in alineador.transformaciones],
                 "orden_png": [p.name for p in png_files]}
        try:
            audit["complejos"] = _alinear_npy_con_transformaciones(
                date, folder, algorithm, alineador, png_files
            )
        except RuntimeError as exc:
            if "Cobertura parcial" not in str(exc):
                raise
            audit["error_npy"] = str(exc)
            logger.warning("Alineación sin cobertura NPY completa: %s", exc)
        else:
            _save_metrics(aligned_folder, metrics, {CLAVE_COMPLEJOS_ALINEADOS: audit["complejos"]})
        (aligned_folder / "registro.json").write_text(
            json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")

        nginx_url = get_aligned_nginx_url(date, folder, algorithm, image_type)
        manager.mark_completed(job_id, aligned_folder=nginx_url, metrics=metrics)

    except Exception as exc:
        manager.mark_failed(job_id, error=str(exc))
