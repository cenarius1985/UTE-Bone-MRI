"""
Servicio de exportación Excel.

Adaptado del patrón de `core/api_mapas_t2/app/services/stats_service.py`
(pandas.ExcelWriter + openpyxl, multi-hoja). Aquí exporta las mediciones de
grosor cortical (Etapas 11 y 13).
"""

from pathlib import Path
from typing import Optional

import pandas as pd


def export_thickness_excel(out_path: Path, doc: dict) -> Path:
    """
    Genera un Excel multi-hoja con la medición de grosor.

    `doc` (dict) espera las claves:
      sujeto_id, analysis_id, mask_ref, fecha_reconstruccion, carpeta_reconstruccion,
      pixel_spacing_mm, center, thicknesses (dict arm→{inner_px,outer_px,thickness_px,
      thickness_mm}), summary (dict), area_px, area_mm2.
    """
    sp = doc.get("pixel_spacing_mm")
    summary = doc.get("summary", {})
    center = doc.get("center", {})

    def _cm2(mm2: Optional[float]) -> Optional[float]:
        return round(mm2 / 100.0, 4) if isinstance(mm2, (int, float)) else None

    cort_px = doc.get("area_cortical_px", doc.get("area_px"))
    cort_mm2 = doc.get("area_cortical_mm2", doc.get("area_mm2"))
    marrow_px = doc.get("area_marrow_px")
    marrow_mm2 = doc.get("area_marrow_mm2")
    modo_label = {"manual": "Manual", "metaheuristic": "Metaheurístico"}.get(
        doc.get("modo"), doc.get("modo")
    )

    resumen_rows = [
        ("Sujeto", doc.get("sujeto_id")),
        ("Análisis", doc.get("analysis_id")),
        ("Máscara (ref)", doc.get("mask_ref")),
        ("Modo de segmentación", modo_label),
        ("Fecha reconstrucción", doc.get("fecha_reconstruccion")),
        ("Carpeta reconstrucción", doc.get("carpeta_reconstruccion")),
        ("FOV (mm)", doc.get("fov_mm")),
        ("Nx (puntos por rayo)", doc.get("nx")),
        ("PixelSpacing = FOV/Nx (mm/px)", str(sp) if sp else "N/D"),
        ("Centro cruz (x, y)", f"({center.get('x')}, {center.get('y')})"),
        ("Grosor medio (mm)", summary.get("mean_mm")),
        ("Grosor mínimo (mm)", summary.get("min_mm")),
        ("Grosor máximo (mm)", summary.get("max_mm")),
        ("Desv. estándar (mm)", summary.get("std_mm")),
        ("Grosor medio (px)", summary.get("mean_px")),
        ("Área cortical (px)", cort_px),
        ("Área cortical (mm²)", cort_mm2),
        ("Área cortical (cm²)", _cm2(cort_mm2)),
        ("Área médula (px)", marrow_px),
        ("Área médula (mm²)", marrow_mm2),
        ("Área médula (cm²)", _cm2(marrow_mm2)),
    ]
    df_resumen = pd.DataFrame(resumen_rows, columns=["Métrica", "Valor"])

    arm_labels = {"up": "Arriba", "down": "Abajo", "left": "Izquierda", "right": "Derecha"}
    grosor_rows = []
    for arm, label in arm_labels.items():
        t = doc.get("thicknesses", {}).get(arm, {})
        grosor_rows.append({
            "Brazo": label,
            "Borde interno (px)": t.get("inner_px"),
            "Borde externo (px)": t.get("outer_px"),
            "Grosor (px)": t.get("thickness_px"),
            "Grosor (mm)": t.get("thickness_mm"),
            "Nota": t.get("note"),
        })
    df_grosor = pd.DataFrame(grosor_rows)

    with pd.ExcelWriter(out_path, engine="openpyxl") as xl:
        df_resumen.to_excel(xl, sheet_name="Resumen", index=False)
        df_grosor.to_excel(xl, sheet_name="Grosores", index=False)

        # Hoja "Máscara" (trazabilidad: metaheurística, morfología, área) — opcional
        mask_info = doc.get("mask_info")
        if mask_info:
            mask_rows = [
                ("Segmentación (ref)", mask_info.get("seg_ref")),
                ("Modo de segmentación", modo_label),
                ("FOV (mm)", doc.get("fov_mm")),
                ("Nx (puntos por rayo)", doc.get("nx")),
                ("Metaheurística", mask_info.get("metaheuristic")),
                ("Función objetivo", mask_info.get("objective")),
                ("Dimensión (umbrales)", mask_info.get("dimension")),
                ("Nivel elegido", mask_info.get("level_index")),
                ("Niveles combinados", str(mask_info.get("combine_levels"))),
                ("Cierre (fill close_kernel)", mask_info.get("close_kernel")),
                ("Conservar médula", mask_info.get("keep_marrow")),
                ("Apertura (smooth open_kernel)", mask_info.get("open_kernel")),
                ("Blur (smooth blur_ksize)", mask_info.get("blur_ksize")),
                ("Es anillo (is_ring)", mask_info.get("is_ring")),
                ("Área cortical (px)", cort_px),
                ("Área cortical (mm²)", cort_mm2),
                ("Área médula (px)", marrow_px),
                ("Área médula (mm²)", marrow_mm2),
            ]
            pd.DataFrame(mask_rows, columns=["Atributo", "Valor"]).to_excel(
                xl, sheet_name="Mascara", index=False
            )

    return out_path
