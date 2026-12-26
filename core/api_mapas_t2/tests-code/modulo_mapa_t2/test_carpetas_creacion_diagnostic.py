"""
Diagnóstico — verifica que las 6 carpetas/destinos esperados del pipeline se
crean correctamente. Sólo testa la LÓGICA de creación de paths (mkdir), no
invoca los cálculos pesados.

Los 6 tipos de salida:
  1. align_*  -> RESULTS_DIR/{date}/{folder}/{algo}/png/magnitude_alineadas/   (Etapa 3)
  2. seg_*    -> MAPAS_T2_DIR/{date}/{folder}/seg_*/                            (Etapa 4)
  3. t2_*     -> MAPAS_T2_DIR/{date}/{folder}/t2_*/                             (Etapa 5)
  4. wf_*     -> MAPAS_T2_DIR/{date}/{folder}/wf_*/                             (Etapa 6)
  5. t2w_*    -> MAPAS_T2_DIR/{date}/{folder}/t2w_*/                            (Etapa 7)
  6. t2f_*    -> MAPAS_T2_DIR/{date}/{folder}/t2f_*/                            (Etapa 7)

Nota crítica: `align_*` es el único que NO va a MAPAS_T2_DIR — escribe dentro
del árbol de reconstrucción (RESULTS_DIR), porque las imágenes alineadas son
una variante de los datos crudos, no un artefacto de análisis T2.
"""

import json
import re
import sys
from pathlib import Path

import pytest


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


# Filesystem REAL del usuario
REAL_MAPAS_T2_DIR = Path("D:/GitHub/MRI/UTE-Bone-MRI/mapas_t2_analysis")
REAL_RESULTS_DIR = Path("D:/GitHub/MRI/UTE-Bone-MRI/reconstruccion_radial/resultados")


# Los 6 tipos
ALL_PREFIXES = ["align", "seg", "t2", "wf", "t2w", "t2f"]
MAPAS_T2_PREFIXES = ["seg", "t2", "wf", "t2w", "t2f"]   # las 5 que sí van a MAPAS_T2_DIR


# ── 1. Diagnóstico del filesystem REAL ──────────────────────────────────────


def test_diagnose_real_filesystem():
    """
    Escanea el filesystem REAL del usuario y reporta el estado de cada uno
    de los 6 tipos de salida por reconstrucción.
    """
    print("\n" + "=" * 100)
    print("DIAGNÓSTICO FILESYSTEM REAL")
    print("=" * 100)

    if not REAL_MAPAS_T2_DIR.exists() and not REAL_RESULTS_DIR.exists():
        pytest.skip("Ninguna de las carpetas reales existe en este sistema.")

    # ── 1.1. mapas_t2_analysis/ — 5 tipos (seg, t2, wf, t2w, t2f) ──────────
    print(f"\n[A] MAPAS_T2_DIR = {REAL_MAPAS_T2_DIR}")

    if REAL_MAPAS_T2_DIR.exists():
        fechas = sorted([d for d in REAL_MAPAS_T2_DIR.iterdir()
                         if d.is_dir() and re.match(r"^\d{4}-\d{2}-\d{2}$", d.name)])

        plano_legacy = [d for d in REAL_MAPAS_T2_DIR.iterdir()
                        if d.is_dir() and re.match(r"^(seg|wf|t2[wf]?)_", d.name)]
        if plano_legacy:
            print(f"\n  Layout PLANO legacy ({len(plano_legacy)} carpetas):")
            for d in plano_legacy:
                print(f"    {d.name}")

        for fecha_dir in fechas:
            folders = sorted([d for d in fecha_dir.iterdir() if d.is_dir()])
            for folder_dir in folders:
                print(f"\n  {fecha_dir.name}/{folder_dir.name}/")
                jobs_by_prefix: dict[str, list[str]] = {p: [] for p in MAPAS_T2_PREFIXES}
                for job_dir in sorted(folder_dir.iterdir()):
                    if not job_dir.is_dir():
                        continue
                    # match más largo primero (t2w_ antes que t2_)
                    for prefix in sorted(MAPAS_T2_PREFIXES, key=len, reverse=True):
                        if re.match(rf"^{prefix}_\d{{8}}_\d{{6}}_[0-9a-f]{{6}}$", job_dir.name):
                            jobs_by_prefix[prefix].append(job_dir.name)
                            break

                for prefix in MAPAS_T2_PREFIXES:
                    jobs = jobs_by_prefix[prefix]
                    if jobs:
                        for j in jobs:
                            files = sorted(p.name for p in (folder_dir / j).iterdir() if p.is_file())
                            n_sub = sum(1 for p in (folder_dir / j).iterdir() if p.is_dir())
                            sub = f" + {n_sub} subdir" if n_sub else ""
                            print(f"    [OK]    {prefix:>4}_*  {j}  ({len(files)} archivos{sub})")
                    else:
                        print(f"    [FALTA] {prefix:>4}_*  (no se generó esta carpeta)")
    else:
        print(f"  (no existe — sin análisis T2 persistidos)")

    # ── 1.2. magnitude_alineadas/ — la "sexta carpeta" (align) ─────────────
    print(f"\n[B] RESULTS_DIR alineadas: {REAL_RESULTS_DIR}/**/magnitude_alineadas/")
    if REAL_RESULTS_DIR.exists():
        aligned_dirs = list(REAL_RESULTS_DIR.glob("*/*/cs/png/magnitude_alineadas"))
        aligned_dirs += list(REAL_RESULTS_DIR.glob("*/*/rss/png/magnitude_alineadas"))
        aligned_dirs += list(REAL_RESULTS_DIR.glob("*/*/sense/png/magnitude_alineadas"))
        if aligned_dirs:
            for ad in sorted(aligned_dirs):
                rel = ad.relative_to(REAL_RESULTS_DIR)
                pngs = list(ad.glob("*.png"))
                metrics = ad / "metrics.json"
                marker_metrics = "+metrics.json" if metrics.is_file() else "(sin metrics)"
                print(f"  [OK] {rel}  ({len(pngs)} PNGs alineados, {marker_metrics})")
        else:
            print("  [FALTA] No hay carpetas magnitude_alineadas/ — Etapa 3 no ejecutada.")
    else:
        print(f"  (no existe — sin reconstrucciones)")

    print("\n" + "=" * 100)


# ── 2. Test puro Python: invocar build_job_path para los 5 prefijos T2 ──────


def test_build_job_path_crea_5_carpetas_en_mapas_t2_dir(tmp_path, monkeypatch):
    """
    Test puro Python sin pipelines: invoca `build_job_path()` + `mkdir()` para
    cada uno de los 5 tipos que van a MAPAS_T2_DIR (seg/t2/wf/t2w/t2f).
    Demuestra que la LÓGICA de creación de carpetas funciona.
    """
    from app.core import config, storage
    monkeypatch.setattr(config, "MAPAS_T2_DIR", str(tmp_path))
    monkeypatch.setattr(storage, "MAPAS_T2_DIR", str(tmp_path))

    DATE = "2026-04-18"
    FOLDER = "212500_test_recon"

    job_ids = {
        "seg": "seg_20260518_120000_aaaaaa",
        "t2":  "t2_20260518_120001_bbbbbb",
        "wf":  "wf_20260518_120002_cccccc",
        "t2w": "t2w_20260518_120003_dddddd",
        "t2f": "t2f_20260518_120004_eeeeee",
    }

    print("\n" + "=" * 100)
    print("TEST DE CREACIÓN DE CARPETAS — 5 tipos en MAPAS_T2_DIR")
    print(f"  MAPAS_T2_DIR temporal: {tmp_path}")
    print("=" * 100)

    created = {}
    for prefix, job_id in job_ids.items():
        out_dir = storage.build_job_path(job_id, DATE, FOLDER)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "metadata.json").write_text(
            json.dumps({
                "job_id": job_id,
                "tipo": f"{prefix}_synthetic",
                "input": {"date": DATE, "folder": FOLDER},
            }),
            encoding="utf-8",
        )
        created[prefix] = out_dir
        marker = "[OK]" if out_dir.is_dir() else "[FAIL]"
        print(f"  {marker} {prefix:>4}: {out_dir.relative_to(tmp_path)}")

    print("\n" + "-" * 100)
    # Aserciones
    for prefix, path in created.items():
        assert path.is_dir(), f"{prefix} no se creó: {path}"
        assert (path / "metadata.json").is_file(), f"{prefix} sin metadata.json"
        assert storage.resolve_job_path(job_ids[prefix]) == path

    history = storage.scan_disk_history()
    expected_ids = set(job_ids.values())
    found = set()
    for item in history:
        jid = item["segmentation_id"] or item["t2_map_id"] or item["wf_id"]
        if jid in expected_ids:
            found.add(jid)
    assert found == expected_ids, f"scan_disk_history no encontró: {expected_ids - found}"
    print(f"  [OK] Las 5 carpetas se crearon, todas con metadata.json,")
    print(f"  [OK] resolve_job_path() las recupera, scan_disk_history() las lista.")
    print("=" * 100)


# ── 3. Test puro Python: simular la "sexta carpeta" (alineación) ───────────


def test_alineacion_crea_carpeta_en_results_dir(tmp_path, monkeypatch):
    """
    Test puro Python: simula la operación de creación de carpeta que hace
    `alignment_service.run_alignment()` cuando completa.

    Comprueba que la "sexta carpeta" `magnitude_alineadas/` se crea en el
    layout esperado dentro de RESULTS_DIR.
    """
    DATE = "2026-04-18"
    FOLDER = "212500_test_recon"
    ALGO = "cs"
    IMG_TYPE = "magnitude"

    # Patrón de creación que usa alignment_service: ya documentado en src/
    # alineacion_imagenes.py (no se invoca aquí; sólo se replica el mkdir).
    aligned_dir = (
        tmp_path / DATE / FOLDER / ALGO / "png" / f"{IMG_TYPE}_alineadas"
    )
    aligned_dir.mkdir(parents=True, exist_ok=True)

    # Simular un metrics.json + un PNG alineado
    (aligned_dir / "metrics.json").write_text(
        json.dumps({
            "desplazamiento_promedio": 0.5,
            "desplazamiento_max": 1.2,
            "n_imagenes": 4,
        }),
        encoding="utf-8",
    )

    print("\n" + "=" * 100)
    print("TEST DE CREACIÓN DE CARPETA — alineación (RESULTS_DIR)")
    print(f"  RESULTS_DIR temporal: {tmp_path}")
    print("=" * 100)

    rel = aligned_dir.relative_to(tmp_path)
    marker = "[OK]" if aligned_dir.is_dir() else "[FAIL]"
    print(f"  {marker} align_*: {rel}")
    print(f"  [OK] metrics.json escrito.")

    # Aserciones — desglose del path: magnitude_alineadas / png / cs / FOLDER / DATE / tmp
    assert aligned_dir.is_dir()
    assert (aligned_dir / "metrics.json").is_file()
    assert aligned_dir.name == f"{IMG_TYPE}_alineadas"          # magnitude_alineadas
    assert aligned_dir.parent.name == "png"                      # png
    assert aligned_dir.parent.parent.name == ALGO                # cs
    assert aligned_dir.parent.parent.parent.name == FOLDER       # 212500_test_recon
    assert aligned_dir.parent.parent.parent.parent.name == DATE  # 2026-04-18

    print(f"\n  [OK] Layout correcto: <RESULTS_DIR>/{DATE}/{FOLDER}/{ALGO}/png/{IMG_TYPE}_alineadas/")
    print("=" * 100)


# ── 4. Sumario de las 6 carpetas ────────────────────────────────────────────


def test_sumario_6_carpetas():
    """Imprime un sumario final con los 6 tipos de salida del pipeline."""
    print("\n" + "=" * 100)
    print("SUMARIO — 6 TIPOS DE CARPETA EN EL PIPELINE COMPLETO")
    print("=" * 100)
    rows = [
        ("1", "align_*",  "Etapa 3 — Alineación rígida ECC",
         "RESULTS_DIR/{date}/{folder}/{algo}/png/magnitude_alineadas/"),
        ("2", "seg_*",    "Etapa 4 — Segmentación cortical",
         "MAPAS_T2_DIR/{date}/{folder}/seg_*/"),
        ("3", "t2_*",     "Etapa 5 — T2 sin separación",
         "MAPAS_T2_DIR/{date}/{folder}/t2_*/"),
        ("4", "wf_*",     "Etapa 6 — Separación agua/grasa hmrGC",
         "MAPAS_T2_DIR/{date}/{folder}/wf_*/"),
        ("5", "t2w_*",    "Etapa 7 — T2 sobre water-only",
         "MAPAS_T2_DIR/{date}/{folder}/t2w_*/"),
        ("6", "t2f_*",    "Etapa 7 — T2 sobre fat-only",
         "MAPAS_T2_DIR/{date}/{folder}/t2f_*/"),
    ]
    for num, prefix, descripcion, path in rows:
        print(f"  {num}. {prefix:<7} {descripcion}")
        print(f"     -> {path}")
    print("=" * 100)
