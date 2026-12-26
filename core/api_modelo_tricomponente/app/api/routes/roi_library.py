"""Persistent manual drawings. Automatic sectors never enter this table."""
import json
import sqlite3
import re
from typing import Literal
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import ANALYSIS_DIR
from app.schemas.roi import ROICircle, ROIPolygon

router = APIRouter(prefix="/roi-library")


Purpose = Literal["manual","ANILLO","BUSQUEDA","RECTANGULO","TRAMO","CRUZ"]


class Geometry(BaseModel):
    model_config = ConfigDict(extra="forbid",allow_inf_nan=False)
    tipo: Literal["geometria"]
    nombre: Purpose
    points: list[tuple[float,float]] = Field(min_length=1,max_length=10000)
    inner: list[tuple[float,float]] = Field(default_factory=list,max_length=10000)
    angle: float = 0.


class Space(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    date: str = Field(min_length=1,max_length=32)
    folder: str = Field(min_length=1,max_length=256)
    aligned: bool
    width: int = Field(gt=0,le=16384)
    height: int = Field(gt=0,le=16384)
    purpose: Purpose = "manual"
    tissue: Literal["cortical", "medula", "tejido", "grasa"] = "cortical"

    def key(self,algorithm=None):
        # Only an explicit subject ID or the identical TIBIA acquisition ID
        # can span reconstruction folders. Never link by clock time alone.
        if algorithm=="":
            match=re.fullmatch(r"\d{6}_(Paciente-\w+|TIBIA-\d{14})",self.folder)
            if match:
                key = [match[1], self.aligned, self.width, self.height]
                if self.purpose != "manual":
                    key.append(self.purpose)
                if self.tissue != "cortical":
                    key.append(self.tissue)
                return json.dumps(key)
        return self.model_dump_json(exclude_defaults=True)


class Drawing(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    space: Space
    algorithm: str = Field(default="",max_length=120)
    label: str = Field(min_length=1,max_length=80)
    site: str = Field(default="",max_length=120)
    roi: ROICircle | ROIPolygon | Geometry

    @model_validator(mode="after")
    def geometry(self):
        r=self.roi
        if isinstance(r,Geometry):
            if r.nombre=="manual" or r.nombre!=self.space.purpose:
                raise ValueError("Tipo de geometría incompatible")
            sizes={"CRUZ":1,"RECTANGULO":2,"TRAMO":2}
            if r.nombre in sizes and len(r.points)!=sizes[r.nombre]:
                raise ValueError("Número de puntos inválido")
            if r.nombre=="RECTANGULO":
                (x,y),(u,v)=r.points
                if x>=u or y>=v:
                    raise ValueError("Rectángulo sin área")
            if r.nombre=="TRAMO" and r.points[0]==r.points[1]:
                raise ValueError("Tramo sin longitud")
            if r.nombre!="ANILLO" and r.inner:
                raise ValueError("El contorno interno solo corresponde al anillo")
            if r.nombre in ("ANILLO","BUSQUEDA"):
                for poly in ([r.points,r.inner] if r.nombre=="ANILLO" else [r.points]):
                    if len(poly)<3 or not sum(x*v-y*u for (x,y),(u,v) in zip(poly,poly[1:]+poly[:1])):
                        raise ValueError("Contorno sin área")
            pts=r.points+r.inner
        elif self.space.purpose!="manual":
            raise ValueError("Tipo de dibujo incompatible")
        elif isinstance(r,ROICircle):
            if r.r<1:
                raise ValueError("Radio inválido")
            pts=[(r.cx-r.r,r.cy-r.r),(r.cx+r.r,r.cy+r.r)]
        else:
            pts=r.points
            if not 3<=len(pts)<=10000 or any(len(p)!=2 for p in pts):
                raise ValueError("Polígono inválido")
            if sum(x*v-y*u for (x,y),(u,v) in zip(pts,pts[1:]+pts[:1]))==0:
                raise ValueError("Polígono sin área")
        if any(not (0<=x<self.space.width and 0<=y<self.space.height) for x,y in pts):
            raise ValueError("ROI fuera de la imagen")
        return self


def connect():
    path=Path(ANALYSIS_DIR)/"roi-library.sqlite3"
    path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=10)
    db.execute("""CREATE TABLE IF NOT EXISTS drawings(
        id INTEGER PRIMARY KEY AUTOINCREMENT, space TEXT NOT NULL, algorithm TEXT NOT NULL,
        data TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, UNIQUE(space,algorithm,data))""")
    if "revision" not in {r[1] for r in db.execute("PRAGMA table_info(drawings)")}:
        db.execute("ALTER TABLE drawings ADD COLUMN revision INTEGER NOT NULL DEFAULT 1")
    return db


@router.post("/list")
def library(space:Space,algorithm:str):
    with closing(connect()) as db:
        return [dict(id=i,revision=rev,**json.loads(data)) for i,data,rev in db.execute(
            "SELECT id,data,revision FROM drawings WHERE (space=? AND algorithm=?) OR (space=? AND algorithm='') ORDER BY id",
            (space.key(),algorithm,space.key("")))]


@router.post("/save")
def save(items:list[Drawing]):
    if not 1<=len(items)<=64:
        raise HTTPException(422,"Guarda entre 1 y 64 ROI")
    ids=[]
    with closing(connect()) as db, db:
        for item in items:
            args=(item.space.key(item.algorithm),item.algorithm,item.model_dump_json(exclude={"space"}))
            db.execute("INSERT OR IGNORE INTO drawings(space,algorithm,data) VALUES(?,?,?)",args)
            ids.append(db.execute("SELECT id FROM drawings WHERE space=? AND algorithm=? AND data=?",args).fetchone()[0])
    return ids


@router.post("/{number}/update")
def update(number:int,revision:int,item:Drawing):
    with closing(connect()) as db,db:
        data=item.model_dump_json(exclude={"space"})
        try:
            changed=db.execute("""UPDATE drawings SET data=?,revision=revision+1
                WHERE id=? AND space=? AND algorithm=? AND revision=?
                AND json_extract(data,'$.roi.nombre')=?""",
                (data,number,item.space.key(item.algorithm),item.algorithm,revision,item.roi.nombre)).rowcount
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409,"Ya existe un dibujo con esos datos") from exc
        if not changed:
            raise HTTPException(409,"La ROI cambió. Recarga antes de actualizar")
    return [number]


@router.post("/{number}/delete")
def remove(number:int,space:Space,algorithm:str,revision:int|None=None):
    with closing(connect()) as db, db:
        if not db.execute("DELETE FROM drawings WHERE id=? AND space=? AND algorithm=? AND (? IS NULL OR revision=?)",
                          (number,space.key(algorithm),algorithm,revision,revision)).rowcount:
            raise HTTPException(404,"ROI manual no encontrada en este estudio")
    return {"deleted":number}
