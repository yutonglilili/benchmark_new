def combo27_acquire_for_placement(source,arm):
    # A sampled side approach avoids driving an open tilted wrist onto the
    # rim of an upright can. Each helper obtains current public geometry.
    if source=='Red Bull can':
        return (_execute_grasp(source,arm,prefer_top_down=False)
                or _open_top_grasp(source,arm,fixed_object=True))
    return (_open_top_grasp(source,arm,fixed_object=True)
            or _execute_grasp(source,arm,prefer_top_down=True))
