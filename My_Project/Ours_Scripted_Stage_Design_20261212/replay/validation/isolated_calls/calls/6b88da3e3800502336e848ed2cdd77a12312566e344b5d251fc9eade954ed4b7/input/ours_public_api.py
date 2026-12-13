"""Public business contexts, independent of Host evidence collection."""


class InputUnavailable(ValueError):
    """Required data is missing/undecodable or outside the declared input domain.

    Legal sparse, occluded or insufficient evidence remains an input for the
    classifier, including its rejection branch. Implementation errors propagate.
    """


def public_context(context):
    """Project transport metadata out of a context without copying array leaves.

    Observation/argument values are actual public returns and stay untouched,
    including business fields with the same names as Host transport fields.
    """
    if context is None:
        return None
    result = {k: v for k, v in context.items()
              if k not in {"capture_stamp", "input_frame", "_reference_entity"}}
    if "public_bindings" in result:
        result["public_bindings"] = {
            role: dict(binding, context=public_context(binding["context"]))
            for role, binding in result["public_bindings"].items()
        }
    return result


FROZEN_READS = frozenset({
    "get_env_observation", "get_object_pose", "get_sam3_mask", "get_current_joint_positions",
    "get_current_eef_pose", "get_robot_relative_eef_pose", "get_robot_position",
    "get_room_context", "check_object_in_hand",
})
