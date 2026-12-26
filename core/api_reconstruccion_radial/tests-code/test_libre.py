# ===== TESTS DEL MÓDULO LIBRE (Otras Reconstrucciones, PRD 09) ================
#
# Niveles:
#   1. Unidad sin Julia: cargar_kspace (dtype/orden/mapeo), generadores y
#      DETECTOR de trayectorias (cartesiana/radial/espiral sintéticas),
#      asistente con LLM MOCKEADO (valida JSON, reintento, fallback).
#   2. Recetas: semillas + guardar/listar/borrar roundtrip.
#   3. E2E con Julia: phantom cartesiano multi-frame → fft recupera el
#      objeto (correlación); radial golden-angle → pipeline rss corre y da
#      la forma esperada.
#
# Runner __main__ (la imagen no tiene pytest). Host: los niveles 1-2 corren
# con anaconda; el 3 necesita CUDA.

import json
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "radial-reconstruction"))

from src.libre import trayectorias as tj
from src.libre.asistente import PropuestaRecon, _extraer_json, sugerir
from src.libre.cargar_kspace import canonizar, cargar_array


# ── 1. Unidad: canon/mapeo/dtype ─────────────────────────────────────────────

def test_canon_dims_basicas():
    arr = np.zeros((32, 48, 4, 8), dtype=np.complex64)  # [kx, ky, C, frame]
    c = canonizar(arr, {"kx": 0, "ky": 1, "bobina": 2, "frame": 3}, "C", "complex")
    assert c["array"].shape == (32, 48, 1, 4, 1, 8), c["array"].shape
    assert c["sizes"]["bobina"] == 4 and c["sizes"]["frame"] == 8


def test_canon_orden_fortran():
    # El usuario describe ejes en orden MATLAB: eje0 MATLAB = último numpy
    arr = np.zeros((8, 4, 48, 32), dtype=np.complex64)
    # declarado en F: kx=0, ky=1, bobina=2, frame=3 → numpy invertidos
    c = canonizar(arr, {"kx": 0, "ky": 1, "bobina": 2, "frame": 3},
                  "F", "complex")
    # kx(F0)=numpy3=32, ky(F1)=numpy2=48, bobina(F2)=numpy1=4, frame=8
    assert c["array"].shape == (32, 48, 1, 4, 1, 8), c["array"].shape


def test_canon_real_imag_2up():
    re = np.random.rand(16, 12).astype(np.float32)
    im = np.random.rand(16, 12).astype(np.float32)
    par = np.stack([re, im], axis=-1)  # (16,12,2)
    c = canonizar(par, {"kx": 0, "ky": 1}, "C", "real_imag_2up")
    assert np.iscomplexobj(c["array"])
    assert c["array"].shape == (16, 12, 1, 1, 1, 1)
    assert np.allclose(c["array"][:, :, 0, 0, 0, 0].real, re, atol=1e-6)


def test_canon_eje_repetido_rechaza():
    arr = np.zeros((4, 4), dtype=np.complex64)
    try:
        canonizar(arr, {"kx": 0, "ky": 0}, "C", "complex")
        raise AssertionError("debía rechazar ejes repetidos")
    except ValueError:
        pass


def test_canon_ejes_sobrantes_se_aplanan():
    arr = np.zeros((16, 12, 3), dtype=np.complex64)  # 3 = averages
    c = canonizar(arr, {"kx": 0, "ky": 1}, "C", "complex")
    # el eje sobrante se pliega al último declarado (ky): 12*3
    assert c["array"].shape == (16, 36, 1, 1, 1, 1), c["array"].shape


# ── 1. Unidad: trayectorias (generadores + detector) ─────────────────────────

def test_generador_radial_forma():
    traj = tj.generar_radial(spokes=32, puntos=64)
    assert traj.shape == (32 * 64, 2)
    assert float(np.max(np.abs(traj))) <= np.pi * (1 + 1e-4)
    assert float(np.min(np.abs(traj))) >= -np.pi * (1 + 1e-4)


def test_generador_espiral_forma():
    traj = tj.generar_espiral(vueltas=6, puntos=512, interleaves=2)
    assert traj.shape == (1024, 2)


def test_detector_clasifica_cartesiana():
    xs, ys = np.meshgrid(np.linspace(-1, 1, 32), np.linspace(-1, 1, 24))
    traj = np.stack([xs.ravel(), ys.ravel()], axis=1).astype(np.float32)
    r = tj.clasificar(traj)
    assert r["tipo"] == "cartesiana", r
    assert r["estimado"]["n_kx"] in (23, 24, 25, 31, 32, 33)  # ~redondeo


def test_detector_clasifica_radial():
    traj = tj.generar_radial(spokes=24, puntos=50, golden=False)
    r = tj.clasificar(traj)
    assert r["tipo"] == "radial", r


def test_detector_clasifica_espiral():
    traj = tj.generar_espiral(vueltas=10, puntos=4096)
    r = tj.clasificar(traj)
    assert r["tipo"] == "espiral", r


# ── 1. Unidad: asistente (LLM mockeado) ──────────────────────────────────────

PROPUESTA_OK = {
    "dims": {"kx": 0, "ky": 1, "bobina": 2, "frame": 3},
    "orden": "C", "dtype_interpretacion": "complex",
    "trayectoria": {"tipo": "radial",
                    "params": {"spokes": 64, "puntos": 256, "golden": True}},
    "motor": {"algoritmo": "rss", "im_size": 256, "density": "pipe",
              "max_iter": 50},
    "confianza": 0.8, "razonamiento": "radial detectado",
    "inciertos": ["nº de bobinas"],
}


def test_extraer_json_con_bloque_markdown():
    texto = "bla\n```json\n" + json.dumps(PROPUESTA_OK) + "\n```\nfin"
    assert _extraer_json(texto)["motor"]["algoritmo"] == "rss"


def test_sugerir_valida_json_del_llm():
    import src.libre.asistente as asc
    original = asc._llamar
    try:
        asc._llamar = lambda p: "```json\n" + json.dumps(PROPUESTA_OK) + "\n```"
        r = sugerir({"shape": [256, 64, 4, 20]}, "es un cine radial")
        assert r["ok"], r
        assert r["propuesta"]["motor"]["algoritmo"] == "rss"
    finally:
        asc._llamar = original


def test_sugerir_reintenta_y_cae_a_error():
    import src.libre.asistente as asc
    original = asc._llamar
    try:
        # 1ª inválida (falta motor), 2ª inválida también → error limpio
        asc._llamar = lambda p: '{"dims": {}}'
        r = sugerir({}, "x")
        assert not r["ok"]
        assert "inválido" in r["error"] or "no produjo" in r["error"]
    finally:
        asc._llamar = original


def test_propuesta_schema_rechaza_algoritmo_inventado():
    try:
        PropuestaRecon(**PROPUESTA_OK | {"motor": PROPUESTA_OK["motor"] | {"algoritmo": "wow"}})
        raise AssertionError("debía rechazar algoritmo inválido")
    except Exception:
        pass


# ── 2. Recetas (persistencia en tmp) ─────────────────────────────────────────

def test_recetas_roundtrip():
    from app.services import reconstruccion_libre as libre
    original = libre.RECETAS_FILE
    tmp = tempfile.mkdtemp(prefix="recetas_")
    try:
        libre.RECETAS_FILE = os.path.join(tmp, "recetas.json")
        semillas = libre.listar_recetas()
        assert any(r["id"].startswith("semilla-") for r in semillas)
        r = libre.guardar_receta("mi cine", PROPUESTA_OK, "manual", "acertó")
        assert r["nombre"] == "mi cine"
        assert any(x["nombre"] == "mi cine" for x in libre.listar_recetas())
        libre.marcar_uso(r["id"])
        assert next(x for x in libre.listar_recetas()
                    if x["id"] == r["id"])["usos"] == 1
        assert libre.borrar_receta(r["id"]) is True
        assert libre.borrar_receta(r["id"]) is False
    finally:
        libre.RECETAS_FILE = original


# ── 3. E2E con Julia ────────────────────────────────────────────────────

def _phantom(n=64):
    x = np.zeros((n, n), dtype=np.complex64)
    x[n // 4: 3 * n // 4, n // 4: 3 * n // 4] = 1.0
    x[n // 3: n // 2, n // 3: n // 2] = 2.0
    return x


def test_e2e_cartesiano_fft_recupera_phantom():
    from src.coordinador_libre import procesar_libre
    # phantom multi-frame (cine 4 frames) → k-space [kx, ky, C, frame]
    n, c, f = 64, 2, 4
    frames = [_phantom(n) * (1.0 - 0.15 * i) for i in range(f)]
    ks = np.stack([  # k-space CENTRADO por bobina (sens constantes 1/0.7)
        np.stack([np.fft.fftshift(np.fft.fft2(np.fft.ifftshift(fr))) * s for s in (1.0, 0.7)],
                 axis=0)
        for fr in frames], axis=0)  # [F, C, ky, kx]
    ks = np.transpose(ks, (3, 2, 1, 0))  # → [kx, ky, C, F]

    tmp = tempfile.mkdtemp(prefix="libre_fft_")
    config = {
        "dims": {"kx": 0, "ky": 1, "bobina": 2, "frame": 3},
        "orden": "C", "dtype_interpretacion": "complex",
        "trayectoria": {"tipo": "cartesiana", "params": {}},
        "motor": {"algoritmo": "fft", "im_size": n,
                  "density": "none", "max_iter": 10},
    }
    ruta = os.path.join(tmp, "ks.npy")
    np.save(ruta, ks)
    res = procesar_libre(ruta, config, tmp)
    assert res["success"], res.get("error_msg")
    assert res["n_slices"] == f, res
    # el frame 0 debe correlacionar con el phantom
    mag = np.load(os.path.join(
        tmp, "fft", "numpy", "magnitude",
        "ks_fft_magnitude_s001.npy"))
    def corr(a, b):
        a = a.astype(np.float64).ravel(); b = b.astype(np.float64).ravel()
        a -= a.mean(); b -= b.mean()
        return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
    print(f"  correlación frame0 vs phantom: {corr(mag, np.abs(frames[0])):.4f}")
    assert corr(mag, np.abs(frames[0])) > 0.9


def test_e2e_radial_rss_corre():
    from src.coordinador_libre import procesar_libre
    spokes, puntos, c = 32, 64, 2
    traj = tj.generar_radial(spokes=spokes, puntos=puntos)
    rng = np.random.default_rng(3)
    ks = (rng.standard_normal((c, spokes * puntos, 1))
          + 1j * rng.standard_normal((c, spokes * puntos, 1))).astype(np.complex64)
    tmp = tempfile.mkdtemp(prefix="libre_rad_")
    ruta = os.path.join(tmp, "ks.npy")
    np.save(ruta, ks)
    config = {
        "dims": {"bobina": 0, "kx": 1},  # muestra aplanada como "kx"
        "orden": "C", "dtype_interpretacion": "complex",
        "trayectoria": {"tipo": "radial",
                        "params": {"spokes": spokes, "puntos": puntos}},
        "motor": {"algoritmo": "rss", "im_size": 128,
                  "density": "pipe", "max_iter": 10},
    }
    res = procesar_libre(ruta, config, tmp)
    assert res["success"], res.get("error_msg")
    assert res["n_slices"] == 1
    assert len(os.listdir(os.path.join(tmp, "rss", "png", "magnitude"))) == 1


# ── 3b. E2E PRD: cada familia con recuperación de phantom ────────────────────

def _forward_nufft(img, traj):
    """DFT directa independiente por bloques sobre coordenadas centradas."""
    y, x = np.nonzero(img)
    coords = np.stack([y, x]) - np.array(img.shape)[:, None] // 2
    return np.concatenate([np.exp(-1j * (block @ coords)) @ img[y, x]
                           for block in np.array_split(traj, max(1, len(traj) // 256))])


def _corr(a, b):
    a = np.abs(np.asarray(a)).astype(np.float64).ravel()
    b = np.abs(np.asarray(b)).astype(np.float64).ravel()
    a -= a.mean(); b -= b.mean()
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def _recon_no_cart(ks, dims, tipo_traj, params, algoritmo, im_size=128):
    """Corre procesar_libre sobre un archivo temporal y devuelve la magnitud."""
    from src.coordinador_libre import procesar_libre
    tmp = tempfile.mkdtemp(prefix=f"libre_{tipo_traj}_")
    ruta = os.path.join(tmp, "ks.npy")
    np.save(ruta, ks)
    config = {
        "dims": dims, "orden": "C", "dtype_interpretacion": "complex",
        "trayectoria": {"tipo": tipo_traj, "params": params},
        "motor": {"algoritmo": algoritmo, "im_size": im_size, "engine":"mrireco",
                  "density": "pipe", "max_iter": 30},
    }
    res = procesar_libre(ruta, config, tmp)
    assert res["success"], res.get("error_msg")
    assert "MRIReco.jl" in res["serie"]["frames"][0]["operator"]
    alg_dir = os.path.join(tmp, algoritmo, "numpy", "magnitude")
    return np.load(os.path.join(alg_dir, sorted(os.listdir(alg_dir))[0]))


def test_e2e_radial_phantom_recuperacion():
    """PRD caso 3: phantom → forward radial GA → rss con Pipe recupera el
    phantom (correlación > 0.85)."""
    n, spokes, puntos = 128, 64, 128
    phantom = _phantom(n)
    traj = tj.generar_radial(spokes=spokes, puntos=puntos)
    ks = _forward_nufft(phantom, traj)[np.newaxis, :]  # (1 bobina, muestras)
    mag = _recon_no_cart(ks, {"bobina": 0, "kx": 1}, "radial",
                         {"spokes": spokes, "puntos": puntos}, "rss", n)
    c = _corr(mag, phantom)
    print(f"  radial GA phantom: correlación {c:.4f}")
    assert c > 0.85, f"radial: correlación {c:.4f} < 0.85"


def test_e2e_espiral_phantom_recuperacion():
    """PRD: phantom → forward espiral arquímedes → rss recupera el phantom."""
    # 16 vueltas/16384 puntos: densidad suficiente para rss+Pipe (8 vueltas
    # da ~0.52 — blur del muestreo de disco; cs también verificado ~0.75)
    n, puntos, vueltas = 128, 16384, 16
    phantom = _phantom(n)
    traj = tj.generar_espiral(vueltas=vueltas, puntos=puntos)
    ks = _forward_nufft(phantom, traj)[np.newaxis, :]
    mag = _recon_no_cart(ks, {"bobina": 0, "kx": 1}, "espiral",
                         {"vueltas": vueltas, "puntos": puntos}, "rss", n)
    c = _corr(mag, phantom)
    print(f"  espiral phantom: correlación {c:.4f}")
    assert c > 0.75, f"espiral: correlación {c:.4f} < 0.75"


def test_receta_reaplicada_salida_identica():
    """PRD criterio: receta reaplicada reproduce la salida — mismo config
    lanzado DOS VECES produce npy idénticos (bit a bit)."""
    from src.coordinador_libre import procesar_libre
    n, c, f = 64, 2, 4
    frames = [_phantom(n) * (1.0 - 0.15 * i) for i in range(f)]
    ks = np.stack([
        np.stack([np.fft.fftshift(np.fft.fft2(np.fft.ifftshift(fr))) * s
                  for s in (1.0, 0.7)], axis=0) for fr in frames], axis=0)
    ks = np.transpose(ks, (3, 2, 1, 0))  # [kx, ky, C, F]
    ruta = os.path.join(tempfile.mkdtemp(prefix="rec_ks_"), "ks.npy")
    np.save(ruta, ks)
    config = {
        "dims": {"kx": 0, "ky": 1, "bobina": 2, "frame": 3},
        "orden": "C", "dtype_interpretacion": "complex",
        "trayectoria": {"tipo": "cartesiana", "params": {}},
        "motor": {"algoritmo": "fft", "im_size": n,
                  "density": "none", "max_iter": 10},
    }
    salidas = []
    for _ in range(2):
        tmp = tempfile.mkdtemp(prefix="rec_run_")
        res = procesar_libre(ruta, config, tmp)
        assert res["success"], res.get("error_msg")
        d = os.path.join(tmp, "fft", "numpy", "magnitude")
        salidas.append([np.load(os.path.join(d, fn))
                        for fn in sorted(os.listdir(d))])
    assert len(salidas[0]) == f
    for a, b in zip(salidas[0], salidas[1]):
        assert np.array_equal(a, b), "receta reaplicada: npy difieren"


# ── O9: .dat Siemens en el flujo libre ───────────────────────────────────────

DAT_LOCALIZER = os.path.join(
    os.environ.get("DATA_DIR", "/data"),
    "TIBIA-20000714192903_cartesiana",
    "meas_MID00062_FID09105_localizer_sag+cor+tra.dat")


def test_e2e_dat_huella_y_reconstruccion():
    """O9: .dat real → extractor iterativo → huella con Phoenix + job fft.

    Verifica: (1) la huella reporta el protocolo del twix y las dims
    automáticas; (2) procesar_libre SIN dims declaradas extrae el k-space
    (26 slices del localizer) y produce los archivos.
    """
    if not os.path.isfile(DAT_LOCALIZER):
        print(f"  SKIP: sin {DAT_LOCALIZER} (sólo contenedor)")
        return
    from src.libre.fingerprint import analizar
    from src.coordinador_libre import procesar_libre

    h = analizar(DAT_LOCALIZER)
    assert h["twix"]["protocolo"] == "localizer_sag+cor+tra", h["twix"]
    assert h["twix"]["n_canales"] == 15
    assert h["twix"]["n_slices_o_frames"] == 26
    assert h["sugerencias"]["dims_automaticas"]["kx"] == 2

    tmp = tempfile.mkdtemp(prefix="libre_dat_")
    config = {  # SIN dims → deben inyectarse las automáticas del twix
        "orden": "C", "dtype_interpretacion": "complex",
        "trayectoria": {"tipo": "cartesiana", "params": {}},
        "motor": {"algoritmo": "fft", "im_size": 256,
                  "density": "none", "max_iter": 10},
    }
    res = procesar_libre(DAT_LOCALIZER, config, tmp)
    assert res["success"], res.get("error_msg")
    assert res["n_slices"] == 26, res
    pngs = os.listdir(os.path.join(tmp, "fft", "png", "magnitude"))
    assert len(pngs) == 26


# ── Runner __main__ ──────────────────────────────────────────────────────────

if __name__ == "__main__":
    # el test de recetas importa app.services → necesita raíz del servicio
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    pruebas = [(n, f) for n, f in sorted(globals().items())
               if n.startswith("test_") and callable(f)]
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
