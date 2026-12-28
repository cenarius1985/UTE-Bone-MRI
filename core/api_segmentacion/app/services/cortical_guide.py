"""Read-only initialization from the confirmed mask, independent of saved ROIs."""
from pathlib import Path
import cv2
import numpy as np
from pydantic import BaseModel
from app.schemas.thickness import PerpendicularParams, Center, Roi
from app.services import perpendicular_service as ps


class GuideRequest(BaseModel):
    mask_id: str
    line: tuple[Center, Center] | None = None
    params: PerpendicularParams
    pixel_spacing_mm: tuple[float, float] | None = None


class Guide(BaseModel):
    roi: Roi
    seed: Center
    limit_a: int
    limit_b: int
    detail_index: int | None = None


def suggest(image, mask, params, spacing, line=None):
    """Rank continuous segments by support inside the cortex, never by thickness."""
    if mask.shape != image.shape or not np.any(mask):
        raise ps.PerpendicularGeometryError("La máscara no corresponde a la imagen o está vacía.")
    cortex = (mask > 0).astype(np.uint8)
    contours, _ = cv2.findContours(cortex, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours or max(map(cv2.contourArea, contours)) < 3:
        raise ps.PerpendicularGeometryError("No hay un contorno cortical suficiente.")
    border = max(contours, key=cv2.contourArea)
    x, y, w, h = cv2.boundingRect(border)
    height, width = image.shape
    roi = (max(0,x-6), max(0,y-6), min(width-1,x+w+5), min(height-1,y+h+5))
    # Only seed bright pixels adjacent to dark cortex along the outer contour.
    outer = cv2.drawContours(np.zeros_like(cortex), [border], -1, 1, -1)
    kernel = np.ones((5,5), np.uint8)
    near = cv2.dilate(outer,kernel) > cv2.erode(outer,kernel)
    dark = (image < params.thr) & (cv2.dilate(cortex,kernel)>0)
    cross = cv2.getStructuringElement(cv2.MORPH_CROSS,(3,3))
    candidates = np.argwhere(near & (image >= params.thr) & (cv2.dilate(dark.astype('uint8'),cross)>0))
    if line:
        start,end = line
        if any(not (0 <= p.x < width and 0 <= p.y < height) for p in line):
            raise ps.PerpendicularGeometryError("Trazo fuera de la imagen.")
        dx,dy = end.x-start.x,end.y-start.y
        steps = max(abs(dx),abs(dy))
        if steps < 3 or outer[start.y,start.x]:
            raise ps.PerpendicularGeometryError("Arrastra desde el exterior hacia la médula.")
        xs,ys = np.rint(np.linspace((start.x,start.y),(end.x,end.y),steps+1)).astype(int).T
        hits = np.flatnonzero(outer[ys,xs])
        if not len(hits):
            raise ps.PerpendicularGeometryError("El trazo debe cruzar el borde externo.")
        hit = hits[0]
        # A manual stroke selects a site even if no measurements pass QC.
        # Preserve the chosen sweep axis and never search for a better segment.
        rows = abs(dx) >= abs(dy)
        frame = ps.FRAME_ROWS if rows else ps.FRAME_COLS
        sign = 1 if (dx if rows else dy)>0 else -1
        center = int(ys[hit] if rows else xs[hit])
        axis = int(xs[hit] if rows else ys[hit])
        def pixel(j):
            return (j,center) if rows else (center,j)
        for offset in (0,-1,1,-2,2,-3,3):
            ex,ey = pixel(axis+sign*offset)
            bx,by = pixel(axis+sign*(offset-1))
            if not (0<=ex<width and 0<=ey<height and 0<=bx<width and 0<=by<height):
                continue
            if image[by,bx]>=params.thr>image[ey,ex]:
                break
        else:
            raise ps.PerpendicularGeometryError("Sin cruce de intensidad junto al borde. Revisa el umbral.")
        # Constrain the first sweep to the drawn direction even at staircase corners.
        orientation = ps.orient(image,(bx,by),roi,params.thr)
        if orientation["frame"]!=frame or orientation["sign"]!=sign:
            raise ps.PerpendicularGeometryError("Traza la perpendicular más cerca de la normal al borde.")
        trace = ps.trace_edge(image,frame,sign,roi,(bx,by),params.thr,int(params.salto_max))
        first = max(int(trace["i_lo"]),center-14)
        last = min(int(trace["i_hi"]),center+14)
        if last<=first:
            raise ps.PerpendicularGeometryError("El tramo no tiene suficientes puntos.")
        return Guide(roi=Roi(x0=roi[0],y0=roi[1],x1=roi[2],y1=roi[3]),
                     seed=Center(x=bx,y=by),limit_a=first,limit_b=last,detail_index=center-first)
    else:
        angles = np.arctan2(candidates[:,0]-y-h/2, candidates[:,1]-x-w/2)
        candidates = candidates[np.argsort(angles)]
        candidates = candidates[np.linspace(0,len(candidates)-1,min(32,len(candidates)),dtype=int)]
    best = None
    score = None
    for r,c in candidates:
        seed = (int(c),int(r))
        try:
            orient = ps.orient(image,seed,roi,params.thr)
            center = int(r if orient["frame"]=="rows" else c)
            a,b = max(0,center-14),center+14
            res = ps.measure_core(image,roi,seed,a,b,params,spacing)
        except ps.PerpendicularGeometryError:
            continue
        supported = []
        for p in res.profiles:
            if p.status != "valid" or not p.entry or not p.exit:
                continue
            points = np.rint(np.linspace(p.entry,p.exit,7)[1:-1]).astype(int)
            if cortex[points[:,1],points[:,0]].sum() >= 4:
                supported.append(p.index)
        # Avoid bridging gaps across different walls.
        for run in np.split(supported,np.flatnonzero(np.diff(supported)>1)+1):
            if len(run)<3:
                continue
            first,last = res.limit_a+int(run[0]),res.limit_a+int(run[-1])
            if score and len(run)<score[0]:
                continue
            # Refitting the normal on the proposed interval can shift the crossings.
            try:
                final = ps.measure_core(image,roi,seed,first,last,params,spacing)
            except ps.PerpendicularGeometryError:
                continue
            good = sum(p.status=="valid" for p in final.profiles)
            if good < 3:
                continue
            rank = (good,good/len(run),-abs((first+last)/2-center))
            if score is None or rank>score:
                score = rank
                best = Guide(roi=Roi(x0=roi[0],y0=roi[1],x1=roi[2],y1=roi[3]),
                             seed=Center(x=seed[0],y=seed[1]),limit_a=first,limit_b=last)
    if best is None:
        raise ps.PerpendicularGeometryError("Sin tramo compatible. Ajusta el umbral o selecciona el borde manualmente.")
    return best


def from_mask(req):
    image, meta = ps._load_image(req.mask_id)
    spacing, _ = ps._resolve_perp_spacing(req.pixel_spacing_mm,meta)
    if not all(np.isfinite(v) and v>0 for v in spacing):
        raise ps.PerpendicularGeometryError("Espaciado no válido.")
    folder = Path(ps.resolve_job_path(req.mask_id))
    mask = np.load(folder/"mask_final.npy",allow_pickle=False)
    return suggest(image,mask,req.params,spacing,req.line)
