def guidance29_opaque_window_frame(handle=None):
    """Project the opaque window border, excluding transparent interior depth."""
    rgb,_=get_env_observation();rgb=np.asarray(rgb)
    candidates=[]
    for item in segment_sam3_text_prompt(rgb,'microwave door window'):
        mask=np.asarray(item['mask'],dtype=bool)
        if mask.shape!=rgb.shape[:2]or float(item.get('score',0.))<.1:continue
        yy,xx=np.nonzero(mask)
        if len(xx)<12:continue
        width,height=float(np.ptp(xx)+1),float(np.ptp(yy)+1)
        if width<12 or height<6 or width<1.1*height:continue
        # The previous dilation retained ALL dark glass pixels. Intersect
        # with the dilated complement to keep only the inner/outer border.
        border=binary_dilation(mask,iterations=2)&binary_dilation(~mask,iterations=1)
        rim=border&(rgb.max(axis=2)<80)
        if int(rim.sum())>=12:candidates.append((float(item['score']),rim))
    for _,mask in sorted(candidates,key=lambda x:x[0],reverse=True)[:2]:
        position,q,extent,points,_=get_object_pose('microwave door',return_bbox_extent=True,mask=mask)
        if position is None or points is None:continue
        points=np.asarray(points,dtype=float)
        if (points.ndim!=2 or points.shape[1]!=3 or len(points)<12
                or not np.isfinite(points).all()):continue
        if np.ptp(points[:,2])<.08 or not .10<=max(np.ptp(points[:,:2],axis=0))<=.70:continue
        panel=dict(name='microwave door',position=np.asarray(position,dtype=float),
            quaternion_wxyz=np.asarray(q,dtype=float),extent=np.asarray(extent,dtype=float),
            points=points,approximate=False)
        current_handle=handle if handle is not None else observe_microwave_handle(panel)
        if current_handle is not None:
            panel=combo_vertical_door_front(panel,current_handle,get_robot_position()[0][:2])
        points=np.asarray(panel['points'],dtype=float)
        values,_=np.linalg.eigh(np.cov(points[:,:2].T))
        if (values[-1]<=1e-8 or math.sqrt(max(0.,float(values[0])))>.012
                or values[0]>.04*values[-1]):continue
        panel['guidance_opaque_frame']=True
        return panel
    return None


combo_microwave_window_frame=guidance29_opaque_window_frame
