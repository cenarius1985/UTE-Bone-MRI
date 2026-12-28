"""Normalized cortical depth on the original isotropic pixel grid."""
import numpy as np
from scipy import ndimage as ndi


def layers(cortex, marrow, count):
    if (cortex.ndim != 2 or cortex.shape != marrow.shape or not 1 <= count <= 20
            or not np.isin(cortex, [0,1]).all() or not np.isin(marrow,[0,1]).all()):
        raise ValueError("Invalid layer count or masks")
    c, m = cortex.astype(bool), marrow.astype(bool)
    if (not c.any() or not m.any() or (c & m).any()
            or ndi.label(c, np.ones((3,3)))[1] != 1
            or not ndi.binary_fill_holes(c)[m].all()
            or c[[0,-1]].any() or c[:,[0,-1]].any()):
        raise ValueError("Expected one intact cortical ring enclosing the marrow")
    # Distances from centres to the two interfaces, approximated halfway
    # between adjacent samples. Internal holes are not periosteal surfaces.
    outer = ndi.distance_transform_edt(ndi.binary_fill_holes(c))[c] - .5
    inner = ndi.distance_transform_edt(~m)[c] - .5
    bins = np.minimum(np.floor(np.round(count * outer / (outer + inner), 10)).astype(int), count-1)
    xy = np.column_stack(np.nonzero(c)[::-1])
    return [xy[bins == i] for i in range(count)]

from pydantic import BaseModel, Field


class DepthSource(BaseModel):
    date: str
    folder: str
    algorithm: str
    id: str
    count: int = Field(ge=1, le=20, strict=True)

    def resolve(self, shape=None):
        from app.services.sector_maps import sources
        for seg, directory, info in sources():
            if any(info[k] != getattr(self,k) for k in ("date","folder","algorithm","id")):
                continue
            c, m = [np.load(seg/f"mask_{label}.npy", allow_pickle=False)
                    for label in ("cortical","marrow")]
            if shape and c.shape != shape:
                raise ValueError("Mask dimensions mismatch")
            return dict(width=c.shape[1], height=c.shape[0],
                        sectors=[g.tolist() for g in layers(c,m,self.count)])
        raise ValueError("Missing segmentation")


class DepthRequest(DepthSource):
    width: int = Field(gt=0)
    height: int = Field(gt=0)

    def preview(self):
        return self.resolve((self.height, self.width))


def validate_layers(request, groups):
    import json
    if not request.usar_alineadas:
        raise ValueError("Las capas requieren imágenes alineadas.")
    source = None
    for roi in groups:
        ref = json.loads(roi.tramo_ref or "{}")
        if not isinstance(ref,dict) or ref.get("method") != "edt_v1":
            raise ValueError("Invalid depth reference")
        count, layer = ref.get("count"), ref.get("layer")
        if type(count) is not int or type(layer) is not int or not 1 <= layer <= count <= 20:
            raise ValueError("Invalid cortical layer")
        if source is None:
            source = DepthSource(id=roi.mask_ref, date=request.date,
                folder=request.folder, algorithm=request.algorithms[0], count=count)
            expected = source.resolve()["sectors"]
        if source.id != roi.mask_ref or source.count != count or expected[layer-1] != roi.pixels:
            raise ValueError("La capa no coincide con la segmentación.")
