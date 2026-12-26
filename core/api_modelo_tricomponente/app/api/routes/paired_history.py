"""Read-only paired complex fits, separate from the routine magnitude reports."""
import csv
import os
import io
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, Response, HTTPException
from app.core.config import ANALYSIS_DIR

router = APIRouter(prefix="/history/paired-m2")
STUDY = "paired_m2_v1"


def _read(subject=None,method=None,details=False):
    path = Path(ANALYSIS_DIR)/"paired_m2.sqlite3"
    if not path.is_file():
        return []
    column = "details" if details else "summary"
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=10)) as db:
        groups = [json.loads(r[0]) for r in db.execute(
            f"SELECT {column} FROM comparisons WHERE study=? AND (? IS NULL OR subject=?) "
            "AND (? IS NULL OR method=?) ORDER BY subject,method",
            (STUDY,subject,subject,method,method))]
        validation = {}
        if not details and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='complex_checks'").fetchone():
            validation = {(s,m,r,k,h):json.loads(payload) for s,m,r,k,h,payload in db.execute(
                "SELECT subject,method,roi,sector,roi_hash,payload FROM complex_checks "
                "WHERE study=? AND version='complex-v1' AND (? IS NULL OR subject=?) AND (? IS NULL OR method=?)",
                (STUDY,subject,subject,method,method))}
    if not details:
        for group in groups:
            for row in group:
                key=tuple(row.get(k) for k in ("subject","method","roi","sector","roi_hash"))
                if key in validation:
                    check=validation[key]
                    row.update(complex_reliable=check["reliable"],echo_ok=check["echo_ok"],
                               echo_limit_pct=check["limit_pct"],echo_max_pct=check["maximum_pct"],
                               worst_te_us=check["worst_te_us"],complex_version=check["version"],
                               complex_reasons=" | ".join(check["reasons"]),
                               changes_pct=check["changes_pct"])
                row["mixed_trajectory"] = row.get("mixed_trajectory", row.get("acquisition") in set(filter(None, os.getenv("MRI_MIXED_ACQUISITIONS", "").split(","))))
    return groups


@router.get("/fits")
def paired_fits(subject:str|None=None,method:Literal["CS","M2_ON","M2_OFF"]|None=None,
                algorithm:Literal["cs","m2"]|None=None,phase:Literal["NA","ON","OFF"]|None=None,
                roi:Literal["circle","full","clock"]|None=None,sector:str|None=None,
                complex_reliable:bool|None=None,echo_ok:bool|None=None,
                mixed_trajectory:bool|None=None,stable:bool|None=None,fiable:bool|None=None,format:Literal["json","csv"]="json"):
    filters=dict(complex_reliable=complex_reliable,echo_ok=echo_ok,mixed_trajectory=mixed_trajectory,algorithm=algorithm,phase=phase,roi=roi,sector=sector,stable=stable,fiable=fiable)
    rows=[row for group in _read(subject,method) for row in group
          if all(v is None or row.get(k)==v for k,v in filters.items())]
    if format=="csv":
        stream=io.StringIO()
        if rows:
            writer=csv.DictWriter(stream,fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
            writer.writeheader()
            for row in rows:
                if "changes_pct" in row:
                    row["changes_pct"]=json.dumps(row["changes_pct"])
                writer.writerow(row)
        return Response(content=stream.getvalue().encode("utf-8-sig"),media_type="text/csv",
                        headers={"Content-Disposition":"attachment; filename=historial-m2-cs.csv"})
    return dict(study=STUDY,total=len(rows),items=rows)


@router.get("/detail")
def paired_detail(subject:str,method:Literal["CS","M2_ON","M2_OFF"]):
    entries=_read(subject,method,True)
    if not entries:
        raise HTTPException(404,"No hay ajuste para esta combinación")
    return dict(**entries[0],summary=_read(subject,method)[0])
