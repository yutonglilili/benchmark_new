"""Cover the convex hull of native corners by oriented-box voxel balls."""
import numpy as np

def balls(corners,maximum_cell_m=.015):
    corners=np.asarray(corners,dtype=float);centre=corners.mean(0)
    if corners.ndim!=2 or corners.shape[1]!=3 or not np.isfinite(corners).all():raise ValueError('Finite native3Dcorners required')
    _,_,frame=np.linalg.svd(corners-centre,full_matrices=False)
    local=(corners-centre)@frame.T;lo,hi=local.min(0),local.max(0);count=np.maximum(1,np.ceil((hi-lo)/maximum_cell_m).astype(int));cell=(hi-lo)/count
    axes=[lo[i]+(np.arange(count[i])+.5)*cell[i]for i in range(3)];grid=np.stack(np.meshgrid(*axes,indexing='ij'),axis=-1).reshape(-1,3)
    return grid@frame+centre,float(np.linalg.norm(cell*.5))
