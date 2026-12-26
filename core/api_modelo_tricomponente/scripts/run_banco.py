# -*- coding: utf-8 -*-
"""Corre el banco de pruebas completo (12 escenarios) desde la CLI.

Lo mismo que expone `POST /api/v1/test/ejecutar`, pero sin API: para validar
cambios del modelo antes de reconstruir la imagen Docker.

Corre DOS perfiles, porque "los priors de producción" ya no es uno solo:

  · fijo    — ancla declarada de 50 ms. La referencia histórica: es como se
              corría el banco desde el principio y sigue siendo un modo legal
              del modelo.
  · hibrido — roi_medula + congelar_ancla_medida + bandas libres: el perfil
              con el que se analizan los sujetos desde el 30-08. Requiere ROI
              de médula (con_medula=True), igual que la página del banco.

Sin el segundo, la CLI daba verde a un core que en producción corría en otro
modo — exactamente lo que el 26-09 hizo leer un `degrada_avisando` como fallo
del modelo cuando el banco estaba corriendo libre puro (6 libres) sin avisar.

    python scripts/run_banco.py

Sale con código 1 si algún escenario patológico FALLA sin avisar (resultado
`falla`) en CUALQUIERA de los dos perfiles: "no es lo mismo un modelo que
falla que uno que engaña".
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import simulador_t2 as sim
from app.services import test_modelo_service as svc

PERFILES = {
    "fijo": {
        "priors": {"origen_t2_bm": "fijo", "t2_bm_fijo_us": 50000.0,
                   "t2_bw_pw_split_us": 1500.0, "delta_f_hz": 82.0},
        "con_medula": False,
    },
    "hibrido": {
        "priors": {"origen_t2_bm": "roi_medula", "congelar_ancla_medida": True,
                   "t2_bm_fijo_us": None, "t2_bw_pw_split_us": 1500.0,
                   "delta_f_hz": 82.0, "modo_bandas_t2": "libre",
                   "t2_libre_suelo_us": 30.0, "t2_libre_techo_us": 120000.0,
                   "ventana_prior_relativa": 0.5},
        "con_medula": True,
    },
}


def correr_perfil(nombre: str, cfg: dict) -> list:
    priors, con_medula = cfg["priors"], cfg["con_medula"]
    print(f"\n── Perfil {nombre} · origen_t2_bm={priors['origen_t2_bm']}"
          f"{' + congelar' if priors.get('congelar_ancla_medida') else ''}"
          f"{' + libre' if priors.get('modo_bandas_t2') == 'libre' else ''} ──")
    engana = []
    for clave in sorted(sim.ESCENARIOS):
        esc_cfg = sim.ESCENARIOS[clave]
        df, verdad = sim.generar_serie(clave, dict(esc_cfg.get("params", {})),
                                       semilla=42, con_medula=con_medula)
        out = svc.ejecutar(df, "cortical", verdad, priors,
                           silencioso=True, escenario=clave)
        ev = out["evaluacion"]
        modo = out["indicadores"].modo_ajuste or "?"
        print(f"{clave:4s} [{esc_cfg['familia']:10s}] espera={esc_cfg.get('espera', '?'):16s}"
              f" → {ev.resultado:16s} · {ev.titulo} · modo: {modo}")
        if ev.resultado == "falla":
            engana.append((nombre, clave))
    return engana


def main() -> int:
    print("Banco de pruebas · 12 escenarios × 2 perfiles (fijo + híbrido)\n")
    engana = []
    for nombre, cfg in PERFILES.items():
        engana.extend(correr_perfil(nombre, cfg))

    print()
    if engana:
        for perfil, clave in engana:
            print(f"❌ [{perfil}] {clave} falla SIN avisar")
        return 1
    print("✅ Ningún escenario falla en silencio en ningún perfil.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
