"""Read-only adapter for a matched Mapas T2 segmentation and aligned echoes."""
import json
import re
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from app.services.regional import RegionalRequest


MAPS = Path("/mapas_t2_analysis")
RESULTS = Path("/results")


def sources():
    for path in sorted(MAPS.glob("*/*/seg_*/mask_cortical.npy"), reverse=True):
        seg = path.parent
        if not (seg/"mask_marrow.npy").is_file() or not (seg/"metadata.json").is_file():
            continue
        try:
            info = json.loads((seg/"metadata.json").read_text(encoding="utf8"))["input"]
            algo = info["algoritmo"]
            if not re.fullmatch("[a-zA-Z0-9_-]+", algo):
                continue
        except (ValueError, KeyError, TypeError):
            continue
        folder = seg.parent
        if (info.get("folder"), info.get("date")) != (folder.name, folder.parent.name):
            continue
        directory = RESULTS/folder.parent.name/folder.name/algo/"numpy"/"complex_alineadas"
        if (directory.is_dir() or (directory.parent.parent/"png/magnitude").is_dir()) and directory.resolve().is_relative_to(RESULTS.resolve()):
            yield seg, directory, dict(id=seg.name, date=folder.parent.name,
                                       study=folder.name[:6], folder=folder.name, algorithm=algo)


def matched_field(seg, echoes, mask):
    directory = echoes[0][1].parent
    algorithm = directory.parent.parent.name
    for path in sorted(seg.parent.glob("wf_*/df_hz.npy"), reverse=True):
        try:
            meta = json.loads((path.parent/"metadata.json").read_text(encoding="utf8"))
            entry = meta["input"]
            source = entry["entrada_hmrgc"]
            if (meta["refs"]["segmentation_ref"] != seg.name
                    or not meta["params"]["include_marrow_in_mask"]
                    or (entry["date"], entry["folder"], entry["algoritmo"]) !=
                       (seg.parent.parent.name, seg.parent.name, algorithm)
                    or entry["te_us_list"] != [t for t, _ in echoes]
                    or source["carpeta"] != str(directory)
                    or source["archivos"] != [p.name for _, p in echoes]
                    or not source["fase_preservada"]):
                continue
            df = np.load(path, allow_pickle=False)
            if (df.shape == mask.shape and df.dtype.kind == "f"
                    and np.isfinite(df[mask]).all()):
                return path.parent.name, df
        except (ValueError, KeyError, TypeError, OSError, EOFError):
            continue
    raise ValueError("Falta un B₀ hmrGC compatible con segmentación, cortical, médula y ecos complejos")


from app.schemas.engine import Engine


class MapRequest(BaseModel):
    selected: list[int] | None = Field(None,min_length=1,max_length=8)
    engine: Engine | None = None
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str
    hierarchical: bool = False
    use_fieldmap: bool = False
    use_phase: bool = False
    phase_sign: int = -1
    b0_sd_hz: float = Field(15., ge=0., le=500.)
    b0_span_hz: int = Field(120, ge=10, le=500)
    spatial_tau: float = Field(.25, ge=.01, le=3.)
    free: tuple[float, float] = (0., 200000.)
    hz: float = 82.

    def load(self):
        if self.engine:
            self.use_phase = True
            self.use_fieldmap = self.engine.use_fieldmap
        phase = self.use_phase or self.use_fieldmap
        matches = [(p, d) for p, d, info in sources() if info["id"] == self.id]
        if len(matches) != 1:
            raise ValueError("Segmentación inexistente o ambigua")
        seg, directory = matches[0]
        verify_series(directory)
        echoes = []
        for path in directory.glob("*.npy"):
            match = re.search(r"_TE(\d+)_kspace", path.name)
            if not match:
                raise ValueError("TE no reconocido en la serie alineada")
            echoes.append((int(match[1]), path))
        echoes.sort()
        if not 8 <= len(echoes) <= 128 or len(set(t for t, _ in echoes)) != len(echoes):
            raise ValueError("Se requieren al menos ocho ecos y TE únicos")
        if phase:
            echoes = [(t,directory.parent/"complex_fase_alineadas"/p.name) for t,p in echoes]
            if any(not p.is_file() for t,p in echoes):
                raise ValueError("Falta la serie con fase alineada. Se requiere realinear los complejos.")
        samples = [np.load(p, allow_pickle=False) for _, p in echoes]
        if phase and not all(np.iscomplexobj(x) and np.isfinite(x).all() for x in samples):
            raise ValueError("Todos los ecos deben contener señal compleja finita")
        raw = np.stack(samples)
        if phase:
            raw = raw.astype(np.complex128)
        data = np.abs(raw).astype(float)
        cort, med = [np.load(seg/f"mask_{k}.npy", allow_pickle=False).astype(bool)
                     for k in ("cortical","marrow")]
        if (data.ndim != 3 or data.shape[1:] != cort.shape or med.shape != cort.shape
                or not med.any() or not cort.any() or np.any(cort & med)):
            raise ValueError("Máscaras incompatibles con la serie")
        y,x = np.where(cort)
        my,mx = np.where(med)
        def components(mask):
            z=raw[:,mask].T
            return np.column_stack([z.real,z.imag]).tolist() if phase else None

        kwargs = {}
        if self.use_fieldmap:
            try:
                wf, df = matched_field(seg, echoes, cort | med)
            except ValueError:
                from app.services.series_field import field_for_analysis
                from app.services.unified import cached_field
                tesla=self.engine.tesla if self.engine else .55
                prepared=field_for_analysis(directory,echoes,tesla,raw,cort|med)
                wf,df=prepared or cached_field(echoes,tesla,raw,cort|med)
            kwargs = dict(pixel_b0_hz=df[cort].tolist(), marrow_b0_hz=df[med].tolist())
        req = RegionalRequest(**kwargs, selected=self.selected, engine=self.engine, use_fieldmap=self.use_fieldmap, use_phase=phase, phase_sign=self.phase_sign,
                               b0_span_hz=self.b0_span_hz, b0_sd_hz=self.b0_sd_hz, pixel_complex=components(cort),
                               marrow_complex=components(med), te=[t for t, _ in echoes], free=self.free, hz=self.hz,
                               hierarchical=self.hierarchical, spatial_tau=self.spatial_tau,
                               anterior_deg=180., lateral_clockwise=True,
                               pixels=np.column_stack([x,y,data[:,cort].T]).tolist(),
                               marrow_xy=np.column_stack([mx,my]).tolist(),
                               marrow=data[:,med].mean(1).tolist(),
                               sigma=float(data[:,:20,:20].mean()/np.sqrt(np.pi/2)))
        if self.use_fieldmap:
            req._field_source = wf
        return req


def preview(id):
    import base64
    import cv2
    from t2_julia import evaluate
    pairs=[(seg,d) for seg,d,info in sources() if info["id"]==id]
    if len(pairs)!=1:
        raise ValueError("Segmentación inexistente o ambigua")
    seg,directory=pairs[0]
    verify_series(directory)
    files=list(directory.glob("*.npy"))
    if not files:
        raise ValueError("Faltan ecos alineados")
    first=min(files,key=lambda p:int(re.search(r"_TE(\d+)_kspace",p.name)[1]))
    data=np.abs(np.load(first,allow_pickle=False)).astype(float)
    c,m=[np.load(seg/f"mask_{name}.npy",allow_pickle=False).astype(bool) for name in ("cortical","marrow")]
    if data.ndim!=2 or c.shape!=data.shape or m.shape!=data.shape or not c.any() or not m.any() or (c&m).any():
        raise ValueError("Máscaras incompatibles")
    xy=lambda mask: np.column_stack(np.where(mask)[::-1]).tolist()
    cort=xy(c)
    geo=evaluate("clock_geometry",cort=cort,med=xy(m))
    pixels=[[] for _ in range(8)]
    for pt,j in zip(cort,geo["ids"]):
        pixels[j].append(pt)
    image=np.clip(data*255/max(np.percentile(data,99.8),1e-30),0,255).astype(np.uint8)
    ok,png=cv2.imencode(".png",image)
    if not ok:
        raise ValueError("No se pudo generar la vista previa")
    return dict(image="data:image/png;base64,"+base64.b64encode(png).decode(),
                width=data.shape[1],height=data.shape[0],sectors=pixels,marrow=xy(m),warning=geo["warning"])


def verify_series(directory):
    from app.services.alignment_service import ensure_alignment, AlignError
    algorithm=directory.parent.parent
    if (algorithm/"png/magnitude").is_dir():
        try:
            ensure_alignment(algorithm.parent.parent.name,algorithm.parent.name,algorithm.name)
        except AlignError as exc:
            raise ValueError(str(exc)) from exc
