"""Exact point/surface distance capped at25cm, including zero-area faces."""
import numpy as np
import trimesh

def capped_closest_point(surface,points,cap=.25):
    points=np.asarray(points,dtype=float);triangles=surface.triangles;tree=surface.triangles_tree
    distances=[];witnesses=[];indices=[]
    for point in points:
        candidates=list(tree.intersection(np.r_[point-cap,point+cap]))
        best=cap;closest=point.copy();face=-1
        if candidates:
            tri=triangles[candidates];cross=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);regular=np.einsum('ij,ij->i',cross,cross)>1e-24
            values=np.full(len(tri),float('inf'));nearest=np.zeros((len(tri),3))
            if regular.any():
                nearest[regular]=trimesh.triangles.closest_point(tri[regular],np.broadcast_to(point,(int(regular.sum()),3)))
                values[regular]=np.linalg.norm(nearest[regular]-point,axis=1)
            # The distance to a degenerate triangle is the minimum distance
            # to its three segments. No original mesh face is discarded.
            if (~regular).any():
                deg=tri[~regular];minimum=np.full(len(deg),float('inf'));chosen=np.zeros((len(deg),3))
                for a,b in((0,1),(1,2),(2,0)):
                    direction=deg[:,b]-deg[:,a];squared=np.einsum('ij,ij->i',direction,direction)
                    fraction=np.divide(np.einsum('ij,ij->i',point-deg[:,a],direction),squared,out=np.zeros(len(deg)),where=squared>0.)
                    witness=deg[:,a]+np.clip(fraction,0.,1.)[:,None]*direction;distance=np.linalg.norm(witness-point,axis=1);better=distance<minimum
                    minimum[better]=distance[better];chosen[better]=witness[better]
                values[~regular]=minimum;nearest[~regular]=chosen
            index=int(values.argmin())
            if values[index]<best:best=float(values[index]);closest=nearest[index];face=candidates[index]
        distances.append(best);witnesses.append(closest);indices.append(face)
    return np.asarray(witnesses),np.asarray(distances),np.asarray(indices)
