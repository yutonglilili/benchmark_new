def guidance29_point_handle_mask(rgb):
    """Use the existing PUBLIC point-segmentation API for a merged text mask.

    A low SAM score is only a candidate: require a semantic point inside an
    unclipped narrow bar. The caller still checks its RGB-D principal axis,
    association with the observed door, and actual hand contact.
    """
    prompt='black vertical microwave door handle'
    globals()['GUIDANCE29_LAST_POINT']=None
    point=point_prompt_molmo(rgb,prompt).get(prompt)
    if point is None or len(point)!=2 or any(v is None for v in point):return None
    x,y=map(float,point)
    if not np.isfinite([x,y]).all()or not(0<=x<rgb.shape[1]and 0<=y<rgb.shape[0]):return None
    # A semantic point may guide another observation even when no mask is
    # qualified. It never authorizes contact or substitutes for RGB-D geometry.
    globals()['GUIDANCE29_LAST_POINT']=(x,y)
    candidates=[]
    for item in segment_sam3_point_prompt(rgb,(x,y)):
        mask=np.asarray(item['mask'],dtype=bool)
        if mask.shape!=rgb.shape[:2]or float(item.get('score',0.))<.02:continue
        yy,xx=np.nonzero(mask)
        if len(xx)<8:continue
        width=float(xx.max()-xx.min()+1);height=float(yy.max()-yy.min()+1)
        if (xx.min()<2 or xx.max()>mask.shape[1]-3
                or yy.min()<2 or yy.max()>mask.shape[0]-3
                or height<.12*mask.shape[0]or height<2.5*width):continue
        ix,iy=int(x),int(y)
        if not mask[max(0,iy-1):iy+2,max(0,ix-1):ix+2].any():continue
        candidates.append((float(item.get('score',0.)),mask))
    return max(candidates,key=lambda item:item[0])[1]if candidates else None
