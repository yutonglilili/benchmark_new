"""Save pending recorder output immediately before normal backend shutdown.

Only output is finalized. No simulation steps, resets, predicates, success
assignments, body properties, poses, velocities, or control targets change.
"""


def buffered_actions(manager):
    episodes = getattr(manager, '_episodes', {})
    result = {}
    for env_id, episode in episodes.items():
        actions = getattr(episode, 'data', {}).get('actions')
        result[str(env_id)] = len(actions) if actions is not None else 0
    return result


def install(backend, record):
    if getattr(backend, '_manual_hdf5_tail_finalizer_installed', False):
        return
    original_close = backend.close
    backend._manual_hdf5_tail_finalizer_installed = True

    def close(*args, **kwargs):
        evidence = {'physics_steps_added': 0, 'phase': 'before_original_backend_close'}
        try:
            manager = getattr(backend.env, 'recorder_manager', None)
            evidence['buffered_actions_before'] = buffered_actions(manager)
            if manager is not None:
                # A short unsuccessful run may have neither an episode index
                # nor a streaming session yet; export_episodes filters it out.
                # Flush first to open/append its pending output normally.
                flush = getattr(manager, 'flush_buffer', None)
                if flush is not None:
                    flush(verbose=False)
                    evidence['flush_buffer_called'] = True
                # Already exported environments are filtered by the existing
                # recorder manager. Success metadata is never assigned here.
                manager.export_episodes()
            evidence['buffered_actions_after'] = buffered_actions(manager)
            evidence['export_returned_normally'] = True
            evidence['pending_actions_drained'] = all(
                value == 0 for value in evidence['buffered_actions_after'].values())
        except Exception as error:
            evidence.update(export_returned_normally=False, error=repr(error))
        try:
            record('manual_hdf5_tail_finalization', evidence)
        except Exception:
            # An output diagnostic must not prevent normal resource cleanup.
            pass
        return original_close(*args, **kwargs)

    backend.close = close
