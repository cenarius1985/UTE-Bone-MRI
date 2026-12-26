"""
Diagnóstico standalone — extracción de TE desde nombres reales.

NO usa el cliente FastAPI ni fixtures de la suite. Lee directamente la carpeta
de reconstrucción que está en el host y aplica el regex de cada servicio para
mostrar qué TE extrae cada uno.

Uso:
    PYTHONPATH=. python -m pytest tests-code/modulo_mapa_t2/test_te_extraction_diagnostic.py -v -s

El `-s` es necesario para ver el output del print en consola.
"""

import re
import sys
from pathlib import Path

import pytest


# Carpeta real reportada por el usuario
REAL_RECON_DIR = Path(
    "D:/GitHub/MRI/UTE-Bone-MRI/"
    "reconstruccion_radial/resultados/2026-04-18/"
    "212500_9aacc836-d968-44ab-aa9e-359eeaadd18f/cs/png/magnitude_alineadas"
)
FALLBACK_DIR = Path(
    "D:/GitHub/MRI/UTE-Bone-MRI/"
    "reconstruccion_radial/resultados/2026-04-18/"
    "212500_9aacc836-d968-44ab-aa9e-359eeaadd18f/cs/png/magnitude"
)


def _list_pngs() -> Path:
    """Encuentra la carpeta de PNGs (prefiere magnitude_alineadas/, fallback a magnitude/)."""
    if REAL_RECON_DIR.is_dir() and any(REAL_RECON_DIR.glob("*.png")):
        return REAL_RECON_DIR
    if FALLBACK_DIR.is_dir() and any(FALLBACK_DIR.glob("*.png")):
        return FALLBACK_DIR
    pytest.skip(
        f"No se encontró ninguna de las carpetas:\n  {REAL_RECON_DIR}\n  {FALLBACK_DIR}\n"
        "Este test requiere los datos reales del paciente en disco."
    )


# Patrones ACTUALES usados en t2_pixel_service.py / wf_separation_service.py
PATTERNS_T2_PIXEL = [
    (r"TE(\d+)us",        "TE(\\d+)us — PRIORITARIO (formato reconstructor)"),
    (r"_(\d+)_US",        "_(\\d+)_US — legacy _50_US"),
    (r"_(\d+)US[_\.]",    "_(\\d+)US[_.] — legacy _50US_"),
    (r"TE_?(\d+)",        "TE_?(\\d+) — fallback genérico"),
    (r"echo_?(\d+)",      "echo_?(\\d+)"),
]


# Patrón usado en segmentation_service.py / patient_service.py original
PATTERN_PATIENT_SERVICE = r"TE(\d+(?:\.\d+)?)us"


def extract_te_t2_service(filename: str):
    """Replica `_extract_te_us` de t2_pixel_service.py — primer match gana."""
    for pat, _ in PATTERNS_T2_PIXEL:
        m = re.search(pat, filename, re.IGNORECASE)
        if m:
            return float(m.group(1)), pat
    return None, None


def extract_te_patient_service(filename: str):
    """Replica `_extract_te_us` de patient_service.py."""
    m = re.search(PATTERN_PATIENT_SERVICE, filename, re.IGNORECASE)
    if m:
        return float(m.group(1))
    return None


def test_diagnose_te_extraction_real_filenames():
    """
    Lista los nombres de archivos PNG de la carpeta real y aplica cada regex,
    mostrando qué TE captura cada uno. Reporta también cuál PATTERN matcheó.

    Imprime una tabla a stdout. Ejecutar con `pytest -s` para verla.
    """
    dir_pngs = _list_pngs()
    pngs = sorted(dir_pngs.glob("*.png"))

    print("\n" + "=" * 100)
    print(f"DIAGNÓSTICO TE EXTRACTION — {dir_pngs}")
    print(f"Total PNGs encontrados: {len(pngs)}")
    print("=" * 100 + "\n")

    print(f"{'Archivo':<80} {'t2_pixel':>10} {'patient_svc':>13} {'pattern':>32}")
    print("-" * 140)

    t2_pixel_values = []
    patient_svc_values = []
    pattern_counter = {}

    for p in pngs:
        te_t2, pat = extract_te_t2_service(p.name)
        te_ps = extract_te_patient_service(p.name)
        t2_pixel_values.append(te_t2)
        patient_svc_values.append(te_ps)
        if pat:
            pattern_counter[pat] = pattern_counter.get(pat, 0) + 1
        pat_short = (pat or "(no match)")[:32]
        te_t2_str = f"{te_t2:>10.0f}" if te_t2 is not None else "      None"
        te_ps_str = f"{te_ps:>13.0f}" if te_ps is not None else "         None"
        print(f"{p.name:<80} {te_t2_str} {te_ps_str}  {pat_short}")

    print("\n" + "=" * 100)
    print("RESUMEN POR PATTERN MATCHED (de t2_pixel_service):")
    for pat, count in pattern_counter.items():
        print(f"  {count:3d}x  {pat}")

    print("\nVALORES TE EXTRAÍDOS (t2_pixel_service):")
    print(f"  {[int(v) if v is not None else None for v in t2_pixel_values]}")
    print("\nVALORES TE EXTRAÍDOS (patient_service):")
    print(f"  {[int(v) if v is not None else None for v in patient_svc_values]}")

    # ── Detector de discrepancias ──────────────────────────────────────────
    print("\n" + "=" * 100)
    print("DETECTOR DE DISCREPANCIAS")
    print("=" * 100)

    # Comparar contra el patrón "TE\d+us" estricto (sólo el primer match)
    # y reportar archivos donde difiere
    discrepancies = []
    for p, te_t2, te_ps in zip(pngs, t2_pixel_values, patient_svc_values):
        if te_t2 != te_ps:
            discrepancies.append((p.name, te_t2, te_ps))

    if discrepancies:
        print(f"[!] {len(discrepancies)} archivos con discrepancia entre los 2 extractores:")
        for name, te_t2, te_ps in discrepancies:
            print(f"  {name}")
            print(f"     t2_pixel-> {te_t2}    patient_svc-> {te_ps}")
    else:
        print("[OK] Ambos extractores devuelven el mismo TE para todos los archivos.")

    # ── Verificación contra valores esperados ──────────────────────────────
    print("\n" + "=" * 100)
    print("VERIFICACIÓN CONTRA VALORES ESPERADOS (TEs redondos)")
    print("=" * 100)

    # Lista que el usuario reporta ver actualmente
    REPORTED = [20, 49, 99, 199, 500, 1000, 2500, 4000, 8000, 12199, 20000]
    # Lista que el usuario espera (TEs cerrados)
    EXPECTED = [20, 50, 100, 200, 500, 1000, 2500, 4000, 8000, 12200, 20000]

    print(f"Reportado por el sistema: {REPORTED}")
    print(f"Esperado (TEs cerrados):   {EXPECTED}")
    extracted_sorted = sorted({int(v) for v in t2_pixel_values if v is not None})
    print(f"Extraído (este test):      {extracted_sorted}")

    # Diff visual
    if extracted_sorted == EXPECTED:
        print("\n[OK] El extractor produce los TEs ESPERADOS — el bug está en otra parte.")
    elif extracted_sorted == REPORTED:
        print("\n[FAIL] El extractor reproduce el BUG REPORTADO (TEs off-by-one).")
        print("  -> Inspeccionar el regex o el formato real de los nombres.")
    else:
        print("\n? El extractor produce valores distintos a los esperados y a los reportados:")
        diff_exp = set(EXPECTED) - set(extracted_sorted)
        extra = set(extracted_sorted) - set(EXPECTED)
        if diff_exp:
            print(f"   Faltan TEs esperados: {sorted(diff_exp)}")
        if extra:
            print(f"   TEs extra (no esperados): {sorted(extra)}")

    # -- BUG REAL: round-trip float us -> s -> us con .astype(int) ---------
    import numpy as np
    print("\n" + "=" * 100)
    print("DIAGNOSTICO DEL ROUND-TRIP FLOAT (us -> s -> us)")
    print("=" * 100)
    print(
        "wf_separation_service.py convierte TE us a TE s (* 1e-6) para hmrGC,\n"
        "y luego para nombrar archivos por TE hace:\n"
        "    te_us = (TE_s * 1e6).astype(int)   <-- BUG! astype TRUNCA, no redondea\n"
        "\nDemostracion:"
    )
    arr = np.array([int(v) for v in extracted_sorted], dtype=np.float64)
    te_s = arr * 1e-6
    te_us_buggy = (te_s * 1e6).astype(int)   # reproduce el bug
    te_us_fixed = np.rint(te_s * 1e6).astype(int)
    print(f"  Entrada (us):           {arr.astype(int).tolist()}")
    print(f"  Round-trip a s:         {te_s.tolist()}")
    print(f"  Buggy ( * 1e6 .astype): {te_us_buggy.tolist()}")
    print(f"  Fix (np.rint + astype): {te_us_fixed.tolist()}")
    if te_us_buggy.tolist() == REPORTED:
        print("\n[OK] CONFIRMADO: el round-trip + astype(int) reproduce EXACTAMENTE los TEs reportados.")
        print("     -> Fix: usar np.rint(TE_s * 1e6).astype(int) en wf_separation_service.py")
    print("=" * 100)
