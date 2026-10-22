"""Compare the existing public green-door controller in a complete combo.

The original entry already supplies a 68-degree target. Keep that request,
the height alignment, and the current combo continuation/closing behavior.
Single-skill success is not evidence that this full composition succeeds.
"""

GUIDANCE33_COMPOSITION_SWING = _validated_green_swing_door


def _validated_green_swing_door(object_name, degrees, arm=0, segments=8,
                               direction=1.0, observed=None, **options):
    if object_name == 'green cabinet door' and direction > 0:
        return GUIDANCE_RAW_SWING_1(
            object_name, degrees, arm=arm, segments=segments,
            direction=direction, observed=observed, **options)
    return GUIDANCE33_COMPOSITION_SWING(
        object_name, degrees, arm=arm, segments=segments,
        direction=direction, observed=observed, **options)
