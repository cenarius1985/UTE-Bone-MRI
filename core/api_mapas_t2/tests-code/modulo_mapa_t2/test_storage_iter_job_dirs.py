"""
Recorrido de los jobs de disco (`storage.iter_job_dirs`).

LO QUE AQUÍ SE PROTEGE
----------------------
· Encuentra los jobs de las dos disposiciones: la jerárquica
  `{date}/{folder}/{job_id}` y la plana antigua `{job_id}`.
· Un job es una carpeta con nombre de job Y con `metadata.json` dentro: las
  demás carpetas no cuentan (falsos positivos).
· No entra en las carpetas de imágenes de cada job: ahí el recorrido costaba
  casi todo el tiempo de un historial, un Excel, un informe o las gráficas
  (1,7 s para 26 jobs en el volumen de Docker sobre Windows).
· Un job que estuviera en las dos disposiciones se lista una sola vez.
"""

import json
from pathlib import Path

import pytest

from app.core import storage


def _job(carpeta: Path, *hijos: str) -> Path:
    """Una carpeta de job con `metadata.json` (y las subcarpetas que se digan)."""
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "metadata.json").write_text(json.dumps({"job_id": carpeta.name}), encoding="utf-8")
    for h in hijos:
        (carpeta / h).mkdir(parents=True, exist_ok=True)
    return carpeta


def _raiz(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    raiz = tmp_path / "mapas-t2-files"
    raiz.mkdir()
    monkeypatch.setattr(storage, "MAPAS_T2_DIR", str(raiz))
    return raiz


def test_layout_jerarquico_y_no_entra_en_las_carpetas_de_imagenes(monkeypatch, tmp_path):
    raiz = _raiz(monkeypatch, tmp_path)
    recon = raiz / "2026-05-18" / "120000_Paciente-555"
    seg = _job(recon / "seg_20260518_120000_aabbcc", "png")
    t2 = _job(recon / "t2_20260518_120100_aabbcd", "png", "cs")
    wf = _job(recon / "wf_20260518_120200_aabbce", "collage")

    # Dentro de un job hay carpetas con nombres que no son de job, y hasta una
    # subcarpeta con nombre de job: ninguna es un job.
    (seg / "png" / "metadata.json").write_text("{}", encoding="utf-8")
    (t2 / "cs" / "numpy").mkdir()
    (wf / "collage" / "seg_20260518_120000_aabbcc").mkdir()
    (wf / "collage" / "seg_20260518_120000_aabbcc" / "metadata.json").write_text("{}", encoding="utf-8")
    (recon / "exportaciones").mkdir()
    (recon / "exportaciones" / "metadata.json").write_text("{}", encoding="utf-8")

    hallados = sorted(j for j, _ in storage.iter_job_dirs())
    assert hallados == sorted([seg.name, t2.name, wf.name])
    rutas = {j: d for j, d in storage.iter_job_dirs()}
    assert rutas[t2.name] == t2
    assert rutas[t2.name] != t2 / "cs"


def test_layout_plano(monkeypatch, tmp_path):
    raiz = _raiz(monkeypatch, tmp_path)
    plano = _job(raiz / "t2w_20260518_120300_aabbda")
    _job(raiz / "2026-05-18" / "f" / "t2f_20260518_120300_aabbdb")

    hallados = sorted(j for j, _ in storage.iter_job_dirs())
    assert hallados == sorted([plano.name, "t2f_20260518_120300_aabbdb"])


def test_lo_que_no_es_job_no_cuenta(monkeypatch, tmp_path):
    raiz = _raiz(monkeypatch, tmp_path)
    bueno = _job(raiz / "2026-05-18" / "f" / "t2_20260518_120000_aabbcc")
    # Carpeta con nombre de job pero sin metadata.json.
    (raiz / "2026-05-18" / "f" / "t2_20260518_120001_aabbcd").mkdir(parents=True)
    # Carpeta con metadata.json pero sin nombre de job.
    (raiz / "2026-05-18" / "f" / "reportes").mkdir(parents=True)
    (raiz / "2026-05-18" / "f" / "reportes" / "metadata.json").write_text("{}", encoding="utf-8")
    # Un metadata.json suelto, sin carpeta de job.
    (raiz / "2026-05-18" / "metadata.json").write_text("{}", encoding="utf-8")

    assert [j for j, _ in storage.iter_job_dirs()] == [bueno.name]


def test_en_las_dos_disposiciones_se_lista_una_vez(monkeypatch, tmp_path):
    raiz = _raiz(monkeypatch, tmp_path)
    jid = "t2_20260518_120000_aabbcc"
    plano = _job(raiz / jid)
    _job(raiz / "2026-05-18" / "f" / jid)

    hallados = list(storage.iter_job_dirs())
    assert [j for j, _ in hallados] == [jid]
    assert hallados[0][1] == plano            # manda la plana, como `resolve_job_path`


def test_sin_la_raiz_no_hay_nada(monkeypatch, tmp_path):
    _raiz(monkeypatch, tmp_path)
    monkeypatch.setattr(storage, "MAPAS_T2_DIR", str(tmp_path / "no-existe"))
    assert list(storage.iter_job_dirs()) == []
