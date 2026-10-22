def combo26_dock_observed_opening(scene):
    """Reuse the verified precontact panel; require a fresh matching handle."""
    if scene is None:return None
    panel,previous_handle=scene
    if not _validated_brown_approach_observed_door_contact(scene):return None
    fresh=combo_geometry_with_handle('brown cabinet door handle')
    if fresh is None:return None
    before=np.asarray(previous_handle['points'],dtype=float)
    after=np.asarray(fresh['points'],dtype=float)
    if (before.ndim!=2 or after.ndim!=2 or before.shape[1:]!=(3,)
            or after.shape[1:]!=(3,)or len(before)<4 or len(after)<4
            or not np.isfinite(before).all()or not np.isfinite(after).all()):return None
    if np.linalg.norm(np.median(after,axis=0)-np.median(before,axis=0))>.03:return None
    distances,_=cKDTree(before).query(after)
    if float(np.mean(distances<=.03))<.5:return None
    if not _validated_brown_handle_fits_panel(panel,fresh):return None
    # Before any grasp, a retained matching handle anchors the same leaf.
    # The full panel was observed earlier in world coordinates. Cropping
    # after base-only docking does not require another whole-panel search.
    save_current_observation('combo26_observed_opening_handle_continuity')
    return panel,fresh
