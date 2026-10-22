def combo26_point_prompt_handle():
    name='brown cabinet door handle'
    rgb,_=get_env_observation();located=point_prompt_molmo(rgb,name);point=located.get(name)
    if point is None or len(point)!=2 or point[0]is None or point[1]is None:return None
    x,y=int(point[0]),int(point[1])
    if not(0<=x<rgb.shape[1]and 0<=y<rgb.shape[0]):return None
    choices=[]
    for item in segment_sam3_point_prompt(rgb,(x,y)):
        mask=np.asarray(item['mask'],dtype=bool)
        if mask.shape!=rgb.shape[:2]or float(item.get('score',0.))<.1:continue
        yy,xx=np.nonzero(mask)
        if len(xx)<4:continue
        width,height=float(np.ptp(xx)+1),float(np.ptp(yy)+1)
        if height<3 or height<1.5*width:continue
        if min(xx)<1 or max(xx)>=rgb.shape[1]-1 or min(yy)<1 or max(yy)>=rgb.shape[0]-1:continue
        if not mask[max(0,y-2):min(mask.shape[0],y+3),max(0,x-2):min(mask.shape[1],x+3)].any():continue
        choices.append(item)
    if not choices:return None
    mask=np.asarray(max(choices,key=lambda item:float(item['score']))['mask'],dtype=bool)
    position,quaternion,extent,points,_=get_object_pose(name,return_bbox_extent=True,mask=mask)
    if position is None or points is None:return None
    points=np.asarray(points,dtype=float)
    if points.ndim!=2 or points.shape[1:]!=(3,)or len(points)<4 or not np.isfinite(points).all():return None
    return dict(name=name,position=np.asarray(position,dtype=float),
        quaternion_wxyz=np.asarray(quaternion,dtype=float),extent=np.asarray(extent,dtype=float),
        points=points,approximate=False)
