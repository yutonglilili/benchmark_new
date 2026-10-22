def combo28_receiving_reference(held,room,support):
    """Resolve visible receiving furniture before docking on its neighbour."""
    if not check_object_in_hand(arm=held['arm']):return None
    microwave=combo_query('microwave')
    if microwave is None:
        if not enter_room(room,observe=True):return None
        if not check_object_in_hand(arm=held['arm']):return None
        microwave=combo_query('microwave')
    if microwave is not None:
        # The same qualified public cabinet query still checks its complete
        # mask, counter overlap and 3D geometry. A neighbouring appliance is
        # visible in this view; it need not be visited as a contact target.
        reference=combo_query('open cabinet next to microwave')
        if not check_object_in_hand(arm=held['arm']):return None
        if reference is not None:
            save_current_observation('combo28_receiving_reference_before_appliance_dock')
            return reference
    # Preserve the established close-view fallback when the wider public
    # view cannot identify both objects. Never accept a cropped hint here.
    if not combo_dock('microwave',room,support,allow_current_view=True):return None
    if not check_object_in_hand(arm=held['arm']):return None
    if not navigate_relative(forward_m=-.30).get('success'):return None
    if not check_object_in_hand(arm=held['arm']):return None
    save_current_observation('combo_receiving_cabinet_wider_reference_view')
    return combo_receiving_cabinet_local_view(held)
