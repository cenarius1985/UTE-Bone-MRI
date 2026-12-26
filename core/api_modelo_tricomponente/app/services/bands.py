"""Disjoint strips, in original image coordinates. Integer points are pixel centres."""
import math
import cv2
import numpy as np
from pydantic import BaseModel, Field
from app.schemas.roi import ROICircle, ROIPolygon


def partition(mask, start, end, angle, count):
    theta = math.radians(angle)
    normal = np.array([math.cos(theta), math.sin(theta)])
    length = (np.asarray(end) - start) @ normal
    if abs(length) < 1e-8:
        raise ValueError("Los límites coinciden. Cambia la rotación o separa los extremos.")
    y, x = np.nonzero(mask)
    u = ((x-start[0])*normal[0] + (y-start[1])*normal[1]) / length
    # Include both exterior boundaries. A tie inside belongs to the next strip.
    q = np.round(u * count, 10)
    inside = (q >= 0) & (q <= count)
    ids = np.minimum(np.floor(q[inside]).astype(int), count-1)
    return np.column_stack((x[inside], y[inside])), ids


def components(points):
    lo = points.min(0)
    xy = points - lo
    tile = np.zeros(tuple(xy.max(0)[::-1]+1), np.uint8)
    tile[xy[:, 1], xy[:, 0]] = 1
    n, labels = cv2.connectedComponents(tile, connectivity=8)
    keys = labels[xy[:, 1], xy[:, 0]]
    for key in range(1, n):
        yield points[keys == key]


class BandRequest(BaseModel):
    width: int = Field(ge=1, le=4096)
    height: int = Field(ge=1, le=4096)
    start: tuple[int, int]
    end: tuple[int, int]
    angle: float = Field(ge=-90, le=90)
    count: int = Field(ge=1, le=200)
    rois: list[ROICircle | ROIPolygon] = Field(min_length=1, max_length=20)

    def preview(self):
        groups, warnings, seen = [], [], set()
        def valid(pt):
            return len(pt)==2 and 0<=pt[0]<self.width and 0<=pt[1]<self.height
        if not all(map(valid, (self.start, self.end))):
            raise ValueError("Extremos fuera de la imagen.")
        for i, roi in enumerate(self.rois):
            mask = np.zeros((self.height,self.width), np.uint8)
            if roi.nombre != "TEJIDO":
                raise ValueError("Selecciona solo ROI de tejido.")
            if isinstance(roi, ROICircle):
                if roi.r <= 0 or roi.r > max(mask.shape) or not valid((roi.cx,roi.cy)):
                    raise ValueError("Círculo inválido.")
                y,x = np.ogrid[:self.height,:self.width]
                mask = (x-roi.cx)**2 + (y-roi.cy)**2 <= roi.r**2
            else:
                if len(roi.points)<3 or not all(map(valid,roi.points)):
                    raise ValueError("Polígono inválido.")
                cv2.fillPoly(mask,[np.asarray(roi.points,np.int32)],1)
            points, ids = partition(mask, self.start, self.end, self.angle, self.count)
            expected = set(map(tuple, points))
            if expected & seen:
                raise ValueError(f"La ROI {i+1} se solapa con otra dentro del tramo. Separa las ROI para evitar duplicados.")
            if not expected:
                warnings.append(f"ROI {i+1} fuera del tramo.")
            seen.update(expected)
            for band in np.unique(ids):
                for component, part in enumerate(components(points[ids==band]),1):
                    groups.append(dict(roi=i, band=int(band)+1, component=component,
                                       pixels=part.tolist(), n_px=len(part)))
                    if len(groups)>400:
                        raise ValueError("Más de 400 grupos. Reduce las franjas o acorta el tramo.")
        flat = [tuple(pt) for g in groups for pt in g["pixels"]]
        if set(flat)!=seen or len(flat)!=len(seen):
            raise RuntimeError("Partición inconsistente.")
        if not flat:
            raise ValueError("El tramo no contiene píxeles de tejido.")
        small = sum(g["n_px"]<10 for g in groups)
        if small:
            warnings.append(f"{small} grupos con menos de 10 píxeles. Pueden producir ajustes inestables.")
        return dict(grupos=groups, total=len(flat), avisos=warnings)
