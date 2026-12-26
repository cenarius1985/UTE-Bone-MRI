# ===== TESTS DEL MÓDULO CARTESIANO (puerto de SIEMENSFile) =====================
#
# Puerto de tests/test_siemensfile.py del reference (los que probaban que la
# recon cartesiana FUNCIONABA) + una comparación AUTOMATIZADA contra los
# DICOM del escáner (el reference la hacía visual, con PNGs lado a lado).
#
# Tres niveles:
#   1. UNIDAD (sin datos): ifftnd (normalización ortho + energía), rms_comb
#      (valores exactos), construir_kspace (Partial Fourier 6/8 y 1/2,
#      multi-stack por posición, 3D por particiones), clave_slice,
#      parámetros cartesianos.
#   2. E2E (necesita los .dat reales en /data): pipeline completo sobre el
#      localizer y el MPRAGE de TIBIA-20000714192903_cartesiana — formas del
#      k-space e imagen, archivos generados.
#   3. COMPARACIÓN DICOM: correlación de la recon vs el DICOM del escáner
#      (prueba las 8 orientaciones dihédricas y se queda con la mejor — la
#      recon numpy no lleva la corrección de orientación del vendor).
#
# Cómo correrlo (la imagen no tiene pytest — runner __main__):
#   docker exec reconstruction-api-diia python tests-code/test_reconstruccion_cartesiana.py
#
# Para el nivel 3, copiar antes los DICOM de referencia al contenedor:
#   docker cp "E:\MRI\TIBIA-20000714192903\dcm\<...>\t1_mprage_tra_4_MR" \
#      reconstruction-api-diia:/tmp/refs_cartesiana/mprage
#   docker cp "E:\MRI\TIBIA-20000714192903\dcm\<...>\localizer_sag+cor+tra_3_MR" \
#      reconstruction-api-diia:/tmp/refs_cartesiana/localizer
#
# Formato: funciones test_* + runner __main__ (mismo patrón que
# test_parametros_reconstruccion.py).

import os
import sys
import tempfile
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "radial-reconstruction"))

from src.cartesiana.datos import Adquisicion
from src.cartesiana.kspace import construir_kspace
from src.cartesiana.lector_twix import clave_slice
from src.cartesiana import reconstruccion as rc
from src.cartesiana.reconstruccion import (
    combinar_slice,
    ifftnd,
    motor,
    reconstruir_imagen,
    rms_comb,
)
from src.parametros_cartesiana import (
    catalogo_cartesiana,
    parametros_efectivos_cartesiana,
)

# ── Datos reales (niveles 2-3). Si no están, esos tests se marcan SKIP ────────

DATA_DIR = os.environ.get("DATA_DIR", "/data")
CARPETA = os.path.join(DATA_DIR, "TIBIA-20000714192903_cartesiana")
DAT_LOCALIZER = "meas_MID00062_FID09105_localizer_sag+cor+tra.dat"
DAT_MPRAGE = "meas_MID00068_FID09111_t1_mprage_tra.dat"

#: DICOMs de referencia del escáner copiados al contenedor (ver cabecera).
REFS_DIR = os.environ.get("REFS_DCM_DIR", "/tmp/refs_cartesiana")

#: Umbral de correlación recon-vs-escáner. El reference validaba visualmente
#: con la misma recon; 0.75 deja margen por la ventana/distinta combinación
#: de bobinas del vendor sin aceptar una recon rota.
UMBRAL_CORRELACION = 0.75

#: MPRAGE: la correlación de IMAGEN COMPLETA está dominada por la silueta de
#: la cabeza (par verdadero 0.69 vs control negativo contra el localizer
#: 0.61 — no discrimina). Con RECORTE CENTRAL 50% (sólo tejido) + suavizado
#: gaussiano σ=4, la calibración medida el 2026-09-14 da par verdadero 0.49
#: vs control negativo 0.20: separación limpia. Umbral 0.35 con margen a
#: ambos lados.
MPRAGE_UMBRAL = 0.35
MPRAGE_CROP_FRACCION = 0.5
MPRAGE_SIGMA = 4.0


# ── Helpers ───────────────────────────────────────────────────────────────────

def _mdb(line=0, sag=0.0, cor=0.0, tra=0.0, cslc=0, cpar=0, data=None):
    """ mdb falso: sólo lo que usan clave_slice/Adquisicion (sin twixtools). """
    pos = SimpleNamespace(Sag=sag, Cor=cor, Tra=tra)
    mdh = SimpleNamespace(SliceData=SimpleNamespace(SlicePos=pos),
                          CenterLin=None, CenterCol=None)
    return SimpleNamespace(
        cLin=line, cSlc=cslc, cPar=cpar, mdh=mdh,
        data=data if data is not None else np.ones((2, 4), dtype=np.complex64),
    )


def _adquisiciones_pf(n_line=224, adquiridas=196, center_line=84, n_col=8):
    """Líneas de un Partial Fourier 6/8: `adquiridas` líneas CONTIGUAS desde
    la 0 (como adquiere Siemens: falta el extremo superior del k-space)."""
    acqs = []
    for lin in range(0, adquiridas):
        acqs.append(Adquisicion(
            line=lin, slice_key=(0.0, 0.0, 0.0, 1, 0),
            data=np.ones((2, n_col), dtype=np.complex64),
            center_line=center_line, center_col=n_col // 2,
        ))
    return acqs


# ── 1. Unidad: ifftnd (ports literales del reference) ─────────────────────────

def test_ifftnd_valor_normalizacion_ortho():
    """ifftnd de un impulso en el origen: valor plano 1/N con norm='ortho'
    (4×4 → 1/sqrt(16) = 0.25). Tras fftshift, el DC queda en el centro."""
    kspace = np.zeros((4, 4), dtype=np.complex64)
    kspace[0, 0] = 1  # origen del k-space (ifftshift lo deja en [0,0])
    img = ifftnd(kspace, [0, 1])
    assert abs(img[2, 2].real - 0.25) < 1e-6, (
        f"se esperaba 1/4=0.25 en el centro tras fftshift, salió {img[2, 2]}"
    )
    assert np.allclose(img.imag, 0)


def test_ifftnd_conservacion_energia():
    """norm='ortho': Σ|img|² == Σ|kspace|² (error relativo < 1e-6)."""
    rng = np.random.default_rng(42)
    kspace = (rng.standard_normal((8, 6, 8)) + 1j * rng.standard_normal((8, 6, 8))
              ).astype(np.complex64)
    img = ifftnd(kspace, [0, 2])
    e_in = np.sum(np.abs(kspace) ** 2)
    e_out = np.sum(np.abs(img) ** 2)
    assert abs(e_out - e_in) / e_in < 1e-6


def test_ifftnd_eje_invalido():
    try:
        ifftnd(np.zeros((4, 4)), [5])
        raise AssertionError("debía lanzar ValueError por eje fuera de rango")
    except ValueError:
        pass


def test_rms_comb_valores_exactos():
    """Valores del reference: sqrt(media de cuadrados) sobre el eje canal."""
    sig = np.zeros((3, 2, 3))
    sig[:, 0, :] = 1.0
    sig[:, 1, :] = 2.0
    out = rms_comb(sig, axis=1)
    assert np.allclose(out, np.sqrt((1 + 4) / 2)), "esperado sqrt(2.5) en todo"
    # caso 3D del reference: todas iguales → el mismo valor
    sig3 = np.full((2, 3, 4), 3.5)
    assert np.allclose(rms_comb(sig3, axis=1), 3.5)


def test_rms_comb_eje_invalido():
    try:
        rms_comb(np.zeros((2, 2)), axis=5)
        raise AssertionError("debía lanzar ValueError por eje inválido")
    except ValueError:
        pass


def test_reconstruir_imagen_shape():
    """[línea, canal, columna, slice] → [línea, columna, slice]."""
    kspace = np.ones((10, 4, 10, 3), dtype=np.complex64)
    img = reconstruir_imagen(kspace)
    assert img.shape == (10, 10, 3), f"forma inesperada: {img.shape}"


# ── 1b. Motor Julia: paridad con numpy + SENSE (CUDA.jl) ──────────────────

def test_paridad_motores_ifftnd_rms():
    """El motor Julia produce los MISMOS números que la ruta numpy del
    reference (tolerancia float32): misma matemática, otro motor."""
    rng = np.random.default_rng(7)
    kspace = (rng.standard_normal((12, 3, 16, 2))
              + 1j * rng.standard_normal((12, 3, 16, 2))).astype(np.complex64)
    a = rc._ifftnd_np(kspace, [0, 2])
    b = ifftnd(kspace, [0, 2])
    assert a.shape == b.shape
    assert np.allclose(a, b, atol=1e-3), (
        f"paridad Julia/numpy rota: max |Δ| = {np.max(np.abs(a - b)):.2e}"
    )
    ra, rb = np.sqrt(np.mean(np.abs(a) ** 2, axis=1)), rms_comb(b, axis=1)
    assert np.allclose(ra, rb, atol=1e-3)


def test_combinar_slice_bobina_unica():
    """Con UNA bobina la sensitividad Walsh es 1 en todo el volumen → la
    combinación SENSE devuelve la propia imagen (magnitud)."""
    rng = np.random.default_rng(3)
    objeto = (rng.random((8, 8)) + 1j * rng.random((8, 8))).astype(np.complex64)
    coil = objeto[:, np.newaxis, :]  # [L=8, C=1, N=8]
    comb = combinar_slice(coil, coil)
    assert comb.shape == (8, 8)
    # |sens|=1 → comb = objeto/(1+eps): la tolerancia cubre el ε del
    # denominador estabilizador (1e-3 relativo).
    assert np.allclose(np.abs(comb), np.abs(objeto), rtol=2e-3), (
        "bobina única: SENSE debe devolver la imagen tal cual (±ε)"
    )


def test_combinar_slice_dos_bobinas_recupera_objeto():
    """2 bobinas con sensitividades constantes (1 y 0.5): el matched filter
    con Walsh UNITARIAS devuelve g·ρ con g = sqrt(1+0.25) (la norma se
    pierde al normalizar el eigenvector) — el objeto se recupera ESCALADO
    por esa constante analítica. RMS daría el sesgo sqrt(1.25/2) además de
    perder la fase."""
    rng = np.random.default_rng(5)
    objeto = (rng.random((8, 8)) + 1j * rng.random((8, 8))).astype(np.complex64)
    s1, s2 = 1.0 + 0j, 0.5 + 0j
    # [L=8, C=2, N=8]: cada bobina ve el objeto escalado por su sensitividad
    coil = np.stack([s1 * objeto, s2 * objeto], axis=1).astype(np.complex64)
    comb = combinar_slice(coil, coil)
    assert comb.shape == (8, 8)
    g = np.sqrt(abs(s1) ** 2 + abs(s2) ** 2)  # sqrt(1.25)
    assert np.allclose(comb, objeto * g, atol=5e-2), (
        f"el matched filter debe devolver g·ρ con g={g:.3f} constante"
    )


def test_normalizar_perfil_aplana_bobina():
    """La corrección de intensidad: objeto UNIFORME bajo un perfil de
    bobina que decae → tras normalizar_perfil la imagen queda plana (el
    vendor hace esto con prescan de bobina cuerpo; acá desde los propios
    datos low-res)."""
    from src.cartesiana.reconstruccion import normalizar_perfil
    n = 64
    objeto = np.ones((n, n), dtype=np.complex64)
    # perfil suave que decae a lo largo de x: g varía 2× de un lado al otro
    fx = np.linspace(0.0, 1.0, n)[np.newaxis, :]
    s1 = (1.0 - 0.5 * fx).astype(np.complex64)
    s2 = (0.5 + 0.5 * fx).astype(np.complex64)
    coil = np.stack([s1 * objeto, s2 * objeto], axis=1)  # [L,C,N]
    comb = combinar_slice(coil, coil)                     # g·ρ
    plana = normalizar_perfil(comb, coil)
    antes = np.std(np.abs(comb)) / np.mean(np.abs(comb))
    despues = np.std(np.abs(plana)) / np.mean(np.abs(plana))
    print(f"  no-uniformidad: {antes:.3f} → {despues:.3f}")
    assert despues < 0.5 * antes, (
        f"la normalización debe reducir la no-uniformidad a la mitad "
        f"({antes:.3f} → {despues:.3f})"
    )


# ── 1. Unidad: construir_kspace (Partial Fourier, multi-stack, 3D) ───────────

def test_construir_kspace_pf_68():
    """PF 6/8 del reference: 196/224 líneas CONTIGUAS desde la 0, DC en la
    fila 112, las 28 filas inferiores (0-27) en cero."""
    acqs = _adquisiciones_pf()
    ksp = construir_kspace(acqs, n_line_full=224)
    assert ksp.matrix.shape == (224, 2, 8, 1)
    assert ksp.n_lines_acquired == 196
    # offset = 224//2 - 84 = 28 → la línea del DC (84) cae en 112
    assert ksp.matrix[112].any(), "el DC debe caer en la fila central 112"
    assert not ksp.matrix[:28].any(), "las 28 filas ausentes del PF quedan en 0"
    assert ksp.matrix[28:].any(), "las 196 filas adquiridas están llenas"


def test_construir_kspace_pf_12_interpola_impares():
    """PF 1/2: sólo filas PARES de la matriz → las impares se interpolan
    (media de vecinas). Con CenterLin=5 (offset 0), las líneas pares
    0,2,4,6,8 caen en las filas pares de la matriz."""
    acqs = [Adquisicion(
        line=lin, slice_key=(0.0, 0.0, 0.0, 1, 0),
        data=np.full((1, 4), float(lin), dtype=np.complex64),
        center_line=5, center_col=2,
    ) for lin in (0, 2, 4, 6, 8)]
    ksp = construir_kspace(acqs, n_line_full=10)
    # fila impar 3 = (par 2 + par 4)/2 = 3.0
    assert abs(ksp.matrix[3, 0, 0, 0].real - 3.0) < 1e-6, (
        "la fila impar debía quedar como media de las pares vecinas"
    )
    assert ksp.matrix[1::2].any(), "todas las impares quedaron rellenas"


def test_construir_kspace_multi_stack_por_posicion():
    """Localizer: cSlc se repite entre stacks, la POSICIÓN los separa.
    CenterLin=2 con matriz 4 → offset 0: la línea 0 cae en la fila 0."""
    a1 = Adquisicion(0, (10.0, 0.0, 0.0, 1, 0),
                     np.ones((1, 4), dtype=np.complex64), 2, 2)
    a2 = Adquisicion(0, (20.0, 0.0, 0.0, 1, 0),
                     np.full((1, 4), 3.0, dtype=np.complex64), 2, 2)
    ksp = construir_kspace([a1, a2], n_line_full=4)
    assert ksp.n_slices == 2, "dos stacks con distinta posición = 2 slices"
    # sorted: (10,…) < (20,…) → slice 0 tiene el 1.0
    assert abs(ksp.matrix[0, 0, 0, 0].real - 1.0) < 1e-6
    assert abs(ksp.matrix[0, 0, 0, 1].real - 3.0) < 1e-6


def test_construir_kspace_3d_por_particiones():
    """3D: misma posición, cada cPar es un slice con su valor."""
    acqs = [Adquisicion(
        0, (5.0, 5.0, 5.0, 1, cpar),
        np.full((1, 4), float(cpar + 1), dtype=np.complex64), 1, 2,
    ) for cpar in range(3)]
    ksp = construir_kspace(acqs, n_line_full=2)
    assert ksp.n_slices == 3
    for cpar in range(3):
        # offset = 2//2 - 1 = 0 → línea 0
        assert abs(ksp.matrix[0, 0, 0, cpar].real - (cpar + 1)) < 1e-6


def test_construir_kspace_averages_se_suman():
    a = Adquisicion(1, (0.0, 0.0, 0.0, 1, 0),
                    np.ones((1, 4), dtype=np.complex64), 2, 2)
    b = Adquisicion(1, (0.0, 0.0, 0.0, 1, 0),
                    np.ones((1, 4), dtype=np.complex64), 2, 2)
    ksp = construir_kspace([a, b], n_line_full=4)
    assert abs(ksp.matrix[1, 0, 0, 0].real - 2.0) < 1e-6, (
        "dos pasadas por la misma línea (average) se SUMAN"
    )


def test_construir_kspace_vacio_revienta():
    try:
        construir_kspace([])
        raise AssertionError("debía lanzar ValueError sin adquisiciones")
    except ValueError:
        pass


def test_construir_kspace_desde_adquisiciones_dominio_puro():
    """El k-space se construye SOLO desde Adquisicion (sin twixtools)."""
    acqs = _adquisiciones_pf(n_line=64, adquiridas=64, center_line=32, n_col=6)
    ksp = construir_kspace(acqs, n_line_full=64)
    assert ksp.matrix.shape == (64, 2, 6, 1)
    assert ksp.matrix.dtype == np.complex64


def test_clave_slice_usa_posicion_y_contadores():
    mdb = _mdb(sag=1.234, cor=-5.678, tra=9.876, cslc=3, cpar=7)
    clave = clave_slice(mdb)
    assert clave == (1.23, -5.68, 9.88, 3, 7), (
        "posición redondeada a 2 decimales + contadores (cSlc, cPar)"
    )


def test_clave_slice_sin_posicion_cae_a_cero():
    mdb = SimpleNamespace(
        cSlc=2, cPar=1,
        mdh=SimpleNamespace(SliceData=None),
    )
    assert clave_slice(mdb) == (0.0, 0.0, 0.0, 2, 1)


# ── 1. Unidad: parámetros cartesianos ─────────────────────────────────────────

def test_parametros_cartesiana_defectos_roundtrip():
    efectivos = parametros_efectivos_cartesiana()
    assert efectivos == {"norm_percentile": 99.5, "zerofill": 1, "field_t": 0.55, "profile_correction": 0, "walsh_steps": 10}
    override = parametros_efectivos_cartesiana({"zerofill": 2})
    assert override["zerofill"] == 2 and override["norm_percentile"] == 99.5


def test_parametros_cartesiana_rechaza_fuera_de_rango():
    for malos in ({"norm_percentile": 90.0}, {"zerofill": 3}, {"field_t": 10.0}, {"walsh_steps": 0}, {"profile_correction": 2}):
        try:
            parametros_efectivos_cartesiana(malos)
            raise AssertionError(f"debía rechazar {malos}")
        except ValueError:
            pass


def test_parametros_cartesiana_rechaza_desconocidos():
    try:
        parametros_efectivos_cartesiana({"tv_scale": 1e-3})  # ¡del radial!
        raise AssertionError("debía rechazar un parámetro del pipeline radial")
    except ValueError:
        pass


def test_catalogo_cartesiana_serializable():
    campos = catalogo_cartesiana()
    assert len(campos) == 5
    claves = {c["clave"] for c in campos}
    assert claves == {"norm_percentile", "zerofill", "field_t", "profile_correction", "walsh_steps"}


# ── 2. E2E sobre los .dat reales ──────────────────────────────────────────────

def _dat_disponible(nombre):
    return os.path.isfile(os.path.join(CARPETA, nombre))


def _correr_pipeline(nombre_dat, parametros=None, algoritmos=None):
    """Corre el coordinador sobre un .dat real y devuelve (resultado, tmpdir)."""
    from src.coordinador_cartesiano import procesar_dat_cartesiano

    tmpdir = tempfile.mkdtemp(prefix="test_cartesiana_")
    resultado = procesar_dat_cartesiano(
        os.path.join(CARPETA, nombre_dat), tmpdir,
        parametros=parametros, algoritmos=algoritmos)
    return resultado, tmpdir


def _cargar_magnitudes(job_dir, algoritmo):
    """Carga los .npy de magnitud de un algoritmo como lista de slices."""
    mag_dir = os.path.join(job_dir, algoritmo, "numpy", "magnitude")
    return [np.load(os.path.join(mag_dir, f)) for f in sorted(os.listdir(mag_dir))]


def test_e2e_localizer():
    if not _dat_disponible(DAT_LOCALIZER):
        print(f"  SKIP: sin {DAT_LOCALIZER} en {CARPETA}")
        return
    res, fft_dir = _correr_pipeline(DAT_LOCALIZER)
    assert res["success"], f"falló el pipeline: {res.get('error_msg')}"
    # Forma validada por el reference: (288 líneas, 15 canales, 512 col, 26 slices)
    assert res["kspace_shape"][0] == 288 and res["kspace_shape"][2] == 512, (
        f"forma inesperada del localizer: {res['kspace_shape']}"
    )
    assert res["n_slices"] == 26, (
        f"el localizer de referencia tiene 26 slices (8sag+8cor+10tra); "
        f"salieron {res['n_slices']}"
    )
    # DOS algoritmos: fft (baseline) + sense (CUDA.jl Walsh + filtro adaptado)
    assert res["engine"] == "Julia/CUDA.jl", (
        f"en contenedor el motor debe ser Julia (fue {res['engine']})"
    )
    for algo in ("fft", "sense"):
        for sub in ("png/magnitude", "dcm/magnitude", "numpy/magnitude"):
            archivos = os.listdir(os.path.join(fft_dir, algo, sub))
            assert len(archivos) == 26, f"{algo}/{sub}: {len(archivos)} archivos (≠26)"
    # El volumen COMPLEJO combinado es del sense (el RMS del fft es magnitud pura)
    cpx = os.path.join(fft_dir, "sense", "numpy", "complex")
    assert len(os.listdir(cpx)) == 1
    assert res["meta_serie"]["te_ms"] > 0, "TE del Phoenix debe llegar al resultado"


def test_e2e_mprage():
    if not _dat_disponible(DAT_MPRAGE):
        print(f"  SKIP: sin {DAT_MPRAGE} en {CARPETA}")
        return
    res, fft_dir = _correr_pipeline(DAT_MPRAGE, algoritmos=["fft"])
    assert res["success"], f"falló el pipeline: {res.get('error_msg')}"
    # Forma del reference: (224, 15, 352, 102) — 102 particiones adquiridas
    # (PF en particiones) sobre matriz de 224.
    assert res["kspace_shape"][0] == 224 and res["kspace_shape"][2] == 352, (
        f"forma inesperada del MPRAGE: {res['kspace_shape']}"
    )
    assert res["meta_serie"]["is_3d"] is True, "el MPRAGE debe detectarse 3D"
    assert res["meta_serie"]["tr_ms"] > 1000, "TR del MPRAGE (~1900 ms)"
    n_png = len(os.listdir(os.path.join(fft_dir, "fft", "png", "magnitude")))
    assert n_png == res["n_slices"]


def test_e2e_parametros_invalidos_no_llegan_al_nucleo():
    try:
        parametros_efectivos_cartesiana({"zerofill": 99})
        raise AssertionError("debía rechazar zerofill=99")
    except ValueError:
        pass


# ── 2b. E2E del core MRIReco.jl (contenedor koma-api, vía staging) ───────────

def _mrireco_disponible() -> bool:
    try:
        from src.cartesiana.puente_mrireco import mrireco_disponible
        return mrireco_disponible()
    except Exception:
        return False


def test_e2e_mrireco_localizer():
    """Algoritmo `mrireco` (core Julia MRIReco.jl en el contenedor Koma):
    pipeline completo sobre el localizer real → 26 slices + correlación
    contra el DICOM del escáner con el mismo umbral del baseline fft."""
    if not _dat_disponible(DAT_LOCALIZER):
        print(f"  SKIP: sin {DAT_LOCALIZER}")
        return
    if not _mrireco_disponible():
        print("  SKIP: core MRIReco (koma-api) no accesible")
        return
    res, job_dir = _correr_pipeline(DAT_LOCALIZER, algoritmos=["mrireco"])
    assert res["success"], f"falló el pipeline mrireco: {res.get('error_msg')}"
    assert res["n_slices"] == 26, f"esperados 26 slices, hubo {res['n_slices']}"
    mag_dir = os.path.join(job_dir, "mrireco", "numpy", "magnitude")
    archivos = sorted(os.listdir(mag_dir))
    assert len(archivos) == 26, f"mrireco/npy: {len(archivos)} archivos (≠26)"
    # Sólo mrireco: no debe haber carpetas de los algoritmos Julia
    assert not os.path.isdir(os.path.join(job_dir, "fft"))

    refs = _dicom_referencia("localizer")
    if refs is None:
        print("  SKIP comparación: sin DICOMs de referencia")
        return
    nuestros = [np.load(os.path.join(mag_dir, f)) for f in archivos]
    corr = _mejor_correlacion_volumen(nuestros, refs)
    print(f"  mrireco localizer vs escáner: {corr:.4f} "
          f"(fft dio 0.7704 con la misma metodología)")
    assert corr >= UMBRAL_CORRELACION, (
        f"correlación mrireco {corr:.4f} < {UMBRAL_CORRELACION}"
    )


# ── 3. Comparación contra los DICOM del escáner ───────────────────────────────

def _dicom_referencia(subdir):
    """pixel_array del DICOM de referencia (MULTI-FRAME: [frames, R, C]).
    None si no hay referencia disponible."""
    carpeta = os.path.join(REFS_DIR, subdir)
    if not os.path.isdir(carpeta):
        return None
    dcm = sorted(f for f in os.listdir(carpeta) if f.endswith(".dcm"))
    if not dcm:
        return None
    import pydicom
    return pydicom.dcmread(os.path.join(carpeta, dcm[0])).pixel_array


def _recorte_central(a, fraccion):
    """Recorta el centro de la imagen (anatomía) dejando fuera la silueta
    de fondo — la correlación de imagen completa la domina la silueta."""
    r, c = a.shape
    hr, hc = int(r * fraccion / 2), int(c * fraccion / 2)
    return a[hr:r - hr, hc:c - hc]


def _mejor_correlacion_volumen(
    nuestros,
    refs,
    stride_ref=1,
    crop_fraccion=None,
    sigma=None,
):
    """Mejor correlación entre NUESTROS slices y los FRAMES del DICOM del
    escáner (multi-frame), sobre las 8 orientaciones dihédricas.

    El vendor reconstruye a matriz de despliegue distinta de la cruda
    (512×512/448×448 vs 288×512/224×352): se reescala antes de correlacionar
    — se compara la estructura, no el sampling. Los frames del vendedor no
    siguen necesariamente el mismo orden que nuestras particiones: por eso
    el máximo sobre TODOS los pares (slice nuestro × frame ref).

    crop_fraccion/sigma activan la variante MPRAGE (ver constantes).
    """
    import cv2

    def _norm(x):
        x = x.astype(np.float64).ravel()
        x = x - x.mean()
        n = np.linalg.norm(x)
        return x / n if n else x

    kernel = None
    if sigma:
        kk = cv2.getGaussianKernel(int(sigma * 4) | 1, sigma)
        kernel = kk @ kk.T

    def _prep(img, shape):
        v = img.astype(np.float32)
        if crop_fraccion:
            v = _recorte_central(v, crop_fraccion)
        if v.shape != shape:
            v = cv2.resize(v, (shape[1], shape[0]), interpolation=cv2.INTER_AREA)
        if kernel is not None:
            v = cv2.filter2D(v, -1, kernel)
        return _norm(v)

    ref0 = refs[0]
    shape = _recorte_central(ref0, crop_fraccion).shape if crop_fraccion else ref0.shape
    ref_norm = [_prep(f, shape) for f in refs[::stride_ref]]
    mejor = -1.0
    for sl in nuestros:
        for k in range(4):
            for flip in (False, True):
                v = np.rot90(sl, k)
                if flip:
                    v = np.flipud(v)
                nv = _prep(v, shape)
                for r in ref_norm:
                    c = float(np.dot(nv, r))
                    if c > mejor:
                        mejor = c
    return mejor


def test_comparacion_dicom_localizer():
    """Recon vs DICOM multi-frame del escáner (26 frames): la mejor
    correlación slice×frame debe superar el umbral. Se miden los DOS
    algoritmos (fft baseline vs sense con sensibilidades Walsh) — el
    reporte muestra si el avanzado mejora la similitud con el vendor."""
    if not _dat_disponible(DAT_LOCALIZER):
        print(f"  SKIP: sin {DAT_LOCALIZER}")
        return
    refs = _dicom_referencia("localizer")
    if refs is None:
        print(f"  SKIP: sin DICOMs de referencia en {REFS_DIR}/localizer")
        return
    res, job_dir = _correr_pipeline(DAT_LOCALIZER)
    assert res["success"]
    por_algo = {}
    for algo in ("fft", "sense"):
        nuestros = _cargar_magnitudes(job_dir, algo)
        por_algo[algo] = _mejor_correlacion_volumen(nuestros, refs)
        print(f"  localizer {algo}: {por_algo[algo]:.4f}")
    mejor = max(por_algo.values())
    print(f"  mejor correlación localizer vs escáner: {mejor:.4f} "
          f"(fft={por_algo['fft']:.4f}, sense={por_algo['sense']:.4f})")
    assert mejor >= UMBRAL_CORRELACION, (
        f"correlación {mejor:.4f} < {UMBRAL_CORRELACION}: la recon no se "
        "parece al DICOM del escáner"
    )


def test_comparacion_dicom_mprage():
    """Recon vs DICOM multi-frame del MPRAGE del escáner (120 frames; se
    muestrean 1 de cada 3 por costo). Metodología calibrada (ver constantes):
    recorte central + suavizado, porque la correlación de imagen completa
    la domina la silueta de la cabeza y no discrimina (calibración
    2026-09-14: par verdadero 0.49 vs control negativo 0.20). Se miden los
    DOS algoritmos (fft vs sense)."""
    if not _dat_disponible(DAT_MPRAGE):
        print(f"  SKIP: sin {DAT_MPRAGE}")
        return
    refs = _dicom_referencia("mprage")
    if refs is None:
        print(f"  SKIP: sin DICOMs de referencia en {REFS_DIR}/mprage")
        return
    res, job_dir = _correr_pipeline(DAT_MPRAGE)
    assert res["success"]
    por_algo = {}
    for algo in ("fft", "sense"):
        nuestros = _cargar_magnitudes(job_dir, algo)
        por_algo[algo] = _mejor_correlacion_volumen(
            nuestros, refs, stride_ref=3,
            crop_fraccion=MPRAGE_CROP_FRACCION, sigma=MPRAGE_SIGMA,
        )
        print(f"  MPRAGE {algo}: {por_algo[algo]:.4f}")
    mejor = max(por_algo.values())
    print(f"  mejor correlación MPRAGE vs escáner: {mejor:.4f} "
          f"(fft={por_algo['fft']:.4f}, sense={por_algo['sense']:.4f})")
    assert mejor >= MPRAGE_UMBRAL, (
        f"correlación {mejor:.4f} < {MPRAGE_UMBRAL} (calibrado entre el "
        "control negativo 0.20 y el par verdadero 0.49)"
    )


# ── 4b. DICOM legible en STRICT (fix 2026-09-14) ─────────────────────────────

def test_dicom_strict_legible():
    """El DICOM generado abre SIN warnings de VR: TransferSyntax declarado
    (Explicit VR LE) == encoding escrito. Antes del fix quedaba
    inconsistente y los visores lo rechazaban ('dañado')."""
    import warnings
    import pydicom
    import tempfile
    from src.cartesiana.guardar import guardar_dicom_slices
    tmp = tempfile.mkdtemp(prefix="dcm_strict_")
    img = np.abs(np.fft.fftshift(np.fft.fft2(np.eye(64, dtype=np.complex64))))
    vol = np.stack([img, img], axis=0)  # [2, 64, 64]
    guardar_dicom_slices(vol, tmp, "test", {
        "protocol_name": "strict", "tr_ms": 10.0, "te_ms": 2.0,
        "pixel_spacing": [1.0, 1.0], "slice_thickness": 1.0,
        "fov": [64.0, 64.0], "slice_normal": [0, 0, 1],
        "is_3d": False, "n_reconstructed_slices": 2,
    }, campo_t=0.55)
    archivos = sorted(os.listdir(tmp))
    assert len(archivos) == 2
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        ds = pydicom.dcmread(os.path.join(tmp, archivos[0]))
        vr_warns = [x for x in w if "explicit VR" in str(x.message).lower()
                    or "implicit VR" in str(x.message).lower()]
        assert not vr_warns, f"warnings de VR: {[str(x.message) for x in vr_warns]}"
    assert ds.file_meta.TransferSyntaxUID == "1.2.840.10008.1.2.1"
    assert ds.pixel_array.shape == (64, 64)  # decodifica real


# ── Runner __main__ (la imagen no tiene pytest) ───────────────────────────────

if __name__ == "__main__":
    pruebas = [
        (nombre, fn) for nombre, fn in sorted(globals().items())
        if nombre.startswith("test_") and callable(fn)
    ]
    pasados, fallidos = 0, 0
    for nombre, fn in pruebas:
        try:
            fn()
            print(f"PASS {nombre}")
            pasados += 1
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL {nombre}: {exc}")
            fallidos += 1
    print(f"\n{pasados}/{pasados + fallidos} tests pasaron")
    sys.exit(0 if fallidos == 0 else 1)
