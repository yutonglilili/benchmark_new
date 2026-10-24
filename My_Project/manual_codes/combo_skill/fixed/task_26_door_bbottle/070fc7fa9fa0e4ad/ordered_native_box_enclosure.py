"""Cover native ordered box corners without PCA's square-axis ambiguity."""
import itertools
import numpy as np


def frame(points):
    """Use known native box edges when the first eight points verify them."""
    if len(points)>=8:
        box=points[:8];edges=box[[1,2,4]]-box[0]
        lengths=np.linalg.norm(edges,axis=1)
        if lengths.min()>1e-8:
            axes=edges/lengths[:,None]
            if np.max(abs(axes@axes.T-np.eye(3)))<.002:
                reconstructed=np.array([box[0]+np.asarray(bits)@edges for bits in itertools.product((0.,1.),repeat=3)])
                errors=np.linalg.norm(reconstructed[:,None]-box[None],axis=2)
                # This only chooses coordinates. Every supplied corner is
                # enclosed again below, so imperfect cached box edges do
                # not weaken coverage or the original clearance margin.
                if max(float(errors.min(0).max()),float(errors.min(1).max()))<=.001:
                    u,_,vt=np.linalg.svd(axes)
                    return u@vt
    # Non-box input still has an enclosing box; never assume an arbitrary
    # set is ordered. The bound is recomputed around every supplied point.
    return np.linalg.svd(points-points.mean(0),full_matrices=False)[2]


def balls(corners,maximum_cell_m=.015):
    points=np.asarray(corners,dtype=float)
    if points.ndim!=2 or points.shape[1]!=3 or len(points)<3 or not np.isfinite(points).all():
        raise ValueError('Finite3D enclosure points required')
    if maximum_cell_m<=0:raise ValueError('Positive cell size required')
    centre=points.mean(0);basis=frame(points)
    assert np.max(abs(basis@basis.T-np.eye(3)))<1e-10
    local=(points-centre)@basis.T;lo,hi=local.min(0),local.max(0)
    count=np.maximum(1,np.ceil((hi-lo)/maximum_cell_m).astype(int));cell=(hi-lo)/count
    axes=[lo[i]+(np.arange(count[i])+.5)*cell[i]for i in range(3)]
    grid=np.stack(np.meshgrid(*axes,indexing='ij'),axis=-1).reshape(-1,3)
    return grid@basis+centre,float(np.linalg.norm(cell*.5))
