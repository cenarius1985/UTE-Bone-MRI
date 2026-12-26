"""hmrGC supplies the pyramid, signal model and VARPRO. Julia owns the graph."""
import numpy as np
from . import wf_separation_service as wf


def multiresolution(base, backend, regularization, trace):
    from hmrGC.constants import PPM2HZ
    from app.core.julia_worker import execute

    class GraphEcho(base):
        def set_fieldmap(self):
            nodes = self._get_nodes_arrays(self._get_minima_arrays())
            active = nodes["intra_column_mask"]
            n, k = active.shape
            count = active.sum(axis=1)
            if not np.array_equal(active, np.arange(k) < count[:, None]):
                raise wf.WFError("Non-contiguous minima")
            cost = nodes["intra_column_cost"]
            weights = nodes["voxel_weighting"]
            if self.options["noise_weighting_intra_edges"]:
                cost = cost * weights[:, None]
            mask = nodes["voxel_mask"]
            ids = np.zeros(mask.shape, dtype=np.int64)
            ids[mask] = np.arange(1, n+1)
            edges = []
            for dim, factor in enumerate(self.options["isotropic_weighting_factor"]):
                a = np.moveaxis(ids, dim, 0)
                x, y = a[:-1], a[1:]
                valid = (x > 0) & (y > 0)
                u, v = x[valid], y[valid]
                scale = np.full(len(u), 10.*factor)
                if self.options["noise_weighting_inter_edges"]:
                    scale *= np.minimum(weights[u-1], weights[v-1])
                edges.append(np.column_stack((u, v, scale)))
            edges = np.concatenate(edges)
            intra = 10. / (self.options["reg_param"] * regularization)
            field = nodes["inter_column_cost"]
            payload = np.r_[n, k, len(edges), intra, count, cost.ravel(), field.ravel(), edges.ravel()]
            result = execute("graph-"+backend, payload, n+1)
            self.maxflow = int(result[0])
            label = result[1:].astype(int)
            if np.any((label < 0) | (label >= count)):
                raise wf.WFError("Invalid field labels")
            hz = field * self.params["centerFreq_Hz"] * 1e-6 / PPM2HZ + self.range_fm[0]
            self._fieldmap_masked = hz[np.arange(n), label]
            self._fieldmap = np.zeros_like(self.mask, dtype=np.float32)
            self._fieldmap[self.mask] = self._fieldmap_masked
            trace.append(dict(nodes=int(count.sum()), voxels=n, flow=self.maxflow,
                              neighbors=len(edges), regularization=float(self.options["reg_param"])*regularization))
    return GraphEcho
