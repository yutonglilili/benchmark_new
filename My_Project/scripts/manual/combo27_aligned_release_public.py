def guidance27_aligned_release(held,source,destination):
    """Keep a fitting stable wrist; otherwise level/align the observed shape."""
    cloud=np.asarray(source['points'],dtype=float)
    box=np.asarray(destination['points'],dtype=float)
    if any(p.ndim!=2 or p.shape[1]!=3 or len(p)<12 or not np.isfinite(p).all()for p in(cloud,box)):
        return None
    grasp,reference=held['grasp']
    local=Rotation.from_quat(to_xyzw(reference)).inv().apply(cloud-np.asarray(grasp))
    values,axes=np.linalg.eigh(np.cov(local.T))
    if values[-1]<4*max(values[0],1e-10):return None
    long=axes[:,-1];normal=axes[:,0]
    _,current_q=get_current_eef_pose(arm=held['arm'])
    current=Rotation.from_quat(current_q)
    center,floor=receiving_floor(destination,center_from_bounds=True)
    center=np.asarray(center,dtype=float)
    current_offsets=current.apply(local)
    stable_center=center.copy()
    stable_center[:2]+=np.median(current_offsets[:,:2],axis=0)-np.mean(np.percentile(current_offsets[:,:2],[2,98],axis=0),axis=0)
    stable_landing=stable_center[:2]-np.median(current_offsets[:,:2],axis=0)
    if (np.ptp(current_offsets[:,2])<=.08
            and combo27_release_shape_fits(box,local,to_wxyz(current_q),stable_landing)):
        # Preserve a working friction pinch when its observed envelope already
        # fits. Long-axis alignment is a means of fitting, not another goal.
        return to_wxyz(current_q),stable_center,floor
    if current.apply(normal)[2]<0:normal=-normal
    _,box_axes=np.linalg.eigh(np.cov(box[:,:2].T))
    target_long=np.r_[box_axes[:,-1],0.]
    if np.dot(target_long,current.apply(long))<0:target_long=-target_long
    up=np.array([0.,0.,1.])
    local_basis=np.column_stack([long,np.cross(normal,long),normal])
    world_basis=np.column_stack([target_long,np.cross(up,target_long),up])
    desired=Rotation.from_matrix(world_basis@local_basis.T)
    offsets=desired.apply(local)
    center=center.copy()
    # The placer centres the pixel median. Compensate in the NEW rotation,
    # keeping the actual original grasp frame for all local shape offsets.
    center[:2]+=np.median(offsets[:,:2],axis=0)-np.mean(np.percentile(offsets[:,:2],[2,98],axis=0),axis=0)
    return to_wxyz(desired.as_quat()),center,floor
