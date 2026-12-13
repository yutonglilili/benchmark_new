"""Bounded measured-residual seat closure for the Lift2 drawer-pull policy.

Every input here is a measured public observation or the frozen explicit-input
contract of trial_w04_p01.  The tool plans; this module decides whether that
plan may be executed, executes at most the one step the tool returned, and
reports what was measured afterwards.  An unmeasured quantity stays None and
travels as null; a null command is not a zero command, and a predicted
residual is never read as a seat, a contact or a grip.
"""

import math

import numpy as np

_CLEARANCE_KEYS = ("clearance_m", "signed_clearance_m", "surface_clearance_m",
                   "min_clearance_m", "clearance")


def closure_config(alias, rounds=2, close_gate_m=0.030,
                   caps=(0.25, 0.20, 0.35), **extra):
    """The consumer side of the frozen contract: caps, limits and own guards."""
    config = {
        "use": True, "reach": True, "alias": str(alias),
        "rounds": int(rounds), "step_cap": 3,
        "close_gate_m": float(close_gate_m),
        "close_tol_m": min(0.020, float(close_gate_m)),
        "reach_gate_m": 0.050, "cone_max_m": 0.050,
        "retract": True, "retract_tol_m": 0.035,
        "standoff_m": 0.05, "min_radius_m": 0.44, "min_forward_m": 0.22,
        "lift_cap_m": 0.06, "base_deadline_s": 140.0,
        "caps": {"forward_m": float(caps[0]), "lateral_m": float(caps[1]),
                 "delta_yaw_rad": float(caps[2])},
        "limits": {"position_m": 0.020, "seat_depth_m": 0.020,
                   "roll_rad": 0.34907, "pitch_rad": 0.55851,
                   "yaw_rad": 0.08727, "joint4_range_m": [0.0, 0.46]},
    }
    config.update(extra)
    return config


def _num(value):
    """A finite float, or None: booleans and non-numeric text never pass."""
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except Exception:
        return None
    if not math.isfinite(out):
        return None
    return out


def _seq(value, size=None):
    """A finite float list of exactly `size` entries, else None."""
    if value is None:
        return None
    try:
        raw = np.asarray(value, dtype=float).reshape(-1)
    except Exception:
        return None
    if raw.size == 0:
        return None
    out = [float(x) for x in raw]
    for item in out:
        if not math.isfinite(item):
            return None
    if size is not None and len(out) != size:
        return None
    return out


def _get(container, key, default=None):
    if container is None:
        return default
    if isinstance(container, dict):
        return container.get(key, default)
    return getattr(container, key, default)


def _body(value):
    """The decision mapping, unwrapped from a nested output/data envelope."""
    out = value
    for _ in range(2):
        if isinstance(out, dict):
            return out
        inner = getattr(out, "output", None)
        if isinstance(inner, dict):
            out = inner
            continue
        inner = getattr(out, "data", None)
        if isinstance(inner, dict):
            out = inner
            continue
        break
    return out


def clearance_of(mapping):
    """The measured signed clearance in a tool reply, or None when it is absent."""
    if mapping is None:
        return None
    for key in _CLEARANCE_KEYS:
        value = _num(_get(mapping, key))
        if value is not None:
            return value
    if isinstance(mapping, dict):
        for key, value in mapping.items():
            if "clear" in str(key).lower():
                got = _num(value)
                if got is not None:
                    return got
    return None


def measured_joint4(call, vector_fn, reader):
    """The shared lift position (joint4, metres) of the 20D state, or None."""
    out = call("closure-joint4", reader)
    joints = vector_fn(out)
    if joints is None or joints.size < 20:
        return None
    value = float(joints[3])
    return value if math.isfinite(value) else None


def lift_to(call, fn, log, target):
    """One absolute joint4 command; the lift is left measured when unavailable."""
    value = _num(target)
    if fn is None:
        log("closure-lift: move_lift is unavailable; the lift keeps its measured pose")
        return None
    if value is None:
        log("closure-lift: no finite joint4 target; the lift keeps its measured pose")
        return None
    out = call("closure-lift %.4f" % value, fn, float(value), 240)
    log("closure-lift %.4f: move_lift -> %r" % (value, out))
    return out


def measured_clearance(call, fn, points, log):
    """Signed chassis clearance to the segmented drawer front, or None."""
    if fn is None:
        return None
    if points is None:
        log("closure clearance: no segmented drawer front")
        return None
    try:
        pts = np.asarray(points, dtype=float).reshape(-1, 3)
    except Exception:
        return None
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 10:
        log("closure clearance: surface cloud too small (%d pts)" % len(pts))
        return None
    stride = int(math.ceil(len(pts) / 400.0))
    cloud = np.ascontiguousarray(pts[::stride][:400])
    out = call("closure-clearance", fn, cloud, "vertical_front")
    value = clearance_of(out)
    log("closure clearance: %s"
        % ("unavailable" if value is None else "%.4f m" % value))
    return value


def _caps(caps):
    out = {}
    for key in ("forward_m", "lateral_m", "delta_yaw_rad"):
        value = _num(_get(caps, key))
        if value is None or value <= 0.0:
            return None
        out[key] = value
    if (out["forward_m"] > 1.0 or out["lateral_m"] > 1.0
            or out["delta_yaw_rad"] > 0.7854):
        return None
    return out


def _limits(limits):
    out = {}
    for key in ("position_m", "seat_depth_m", "roll_rad", "pitch_rad",
                "yaw_rad"):
        value = _num(_get(limits, key))
        if value is None:
            return None
        out[key] = value
    span = _seq(_get(limits, "joint4_range_m"), 2)
    if span is None or span[0] > span[1]:
        return None
    out["joint4_range_m"] = span
    return out


def build_inputs(requested_pos, requested_quat_wxyz, arm,
                 measured_pos, measured_quat_xyzw,
                 base_pos, base_yaw, joint4_m, caps, limits,
                 clearance, standoff):
    """The complete explicit input of trial_w04_p01, or None when incomplete.

    The measured TCP quaternion arrives XYZW from get_current_eef_pose and is
    reordered to WXYZ exactly once.  base stays null when the base pose was not
    measured: a null base is not a zero pose.
    """
    pos = _seq(requested_pos, 3)
    quat = _seq(requested_quat_wxyz, 4)
    m_pos = _seq(measured_pos, 3)
    m_quat = _seq(measured_quat_xyzw, 4)
    if pos is None or quat is None or m_pos is None or m_quat is None:
        return None
    box = _caps(caps)
    lim = _limits(limits)
    if box is None or lim is None:
        return None
    base = None
    b_pos = _seq(base_pos)
    yaw = _num(base_yaw)
    if b_pos is not None and len(b_pos) >= 3 and yaw is not None:
        base = {"x_m": float(b_pos[0]), "y_m": float(b_pos[1]),
                "z_m": float(b_pos[2]), "yaw_rad": float(yaw)}
    return {
        "requested_seat_pose": {"position_m": pos,
                                "quaternion_wxyz": quat,
                                "arm": int(arm)},
        "measured_tcp_pose": {"position_m": m_pos,
                              "quaternion_wxyz": [float(m_quat[3]),
                                                  float(m_quat[0]),
                                                  float(m_quat[1]),
                                                  float(m_quat[2])],
                              "arm": int(arm)},
        "base": base,
        "joint4_m": _num(joint4_m),
        "limits": lim,
        "caps": box,
        "surface_clearance_m": _num(clearance),
        "min_standoff_m": _num(standoff),
    }

def parse_decision(value):
    """Read the frozen output by its schema fields; unknown stays unknown."""
    out = {"kind": "unavailable", "verdict": None, "actuator": None,
           "forward": None, "lateral": None, "yaw": None,
           "joint4_target": None, "joint4_delta": None,
           "predicted_norm": None, "predicted_inside": None,
           "measured_norm": None, "motion_commanded": None,
           "binding": None}
    body = _body(value)
    if body is None or isinstance(body, (str, bytes, int, float, list)):
        return out
    verdict = _get(body, "verdict")
    if verdict is None:
        return out
    out["verdict"] = str(verdict)
    out["actuator"] = _get(body, "actuator")
    step = _get(body, "base_step")
    if step is not None:
        out["forward"] = _num(_get(step, "forward_m"))
        out["lateral"] = _num(_get(step, "lateral_m"))
        out["yaw"] = _num(_get(step, "delta_yaw_rad"))
    out["joint4_target"] = _num(_get(body, "joint4_target_m"))
    out["joint4_delta"] = _num(_get(body, "joint4_delta_m"))
    out["predicted_norm"] = _num(_get(_get(body, "predicted_residual"),
                                      "position_norm_m"))
    out["measured_norm"] = _num(_get(_get(body, "measured_residual"),
                                     "position_norm_m"))
    inside = _get(body, "predicted_inside")
    out["predicted_inside"] = inside if isinstance(inside, bool) else None
    commanded = _get(body, "motion_commanded")
    out["motion_commanded"] = commanded if isinstance(commanded, bool) else None
    out["binding"] = _get(body, "binding_constraint")
    if out["verdict"] == "corrective_step":
        usable = (out["forward"] is not None and out["lateral"] is not None
                  and out["yaw"] is not None)
        out["kind"] = "step" if usable else "undetermined"
    elif out["verdict"] == "already_inside":
        out["kind"] = "inside"
    elif out["verdict"] == "infeasible":
        out["kind"] = "infeasible"
    elif out["verdict"] == "undetermined":
        out["kind"] = "undetermined"
    return out


def binding_text(binding):
    if binding is None:
        return "none"
    return "%s/%s required=%s allowed=%s unit=%s" % (
        _get(binding, "kind"), _get(binding, "axis"),
        _get(binding, "required"), _get(binding, "allowed"),
        _get(binding, "unit"))


def predicted_planar(base_pos, base_yaw, aim, forward, lateral, turn):
    """Geometry of the aim in the base frame AFTER the commanded step.

    This is the consumer's own standoff arithmetic, not a planner output: it
    turns (+forward is forward, +lateral is left, +delta_yaw turns left) into
    the post-step base frame using the measured base pose.
    """
    b = _seq(base_pos)
    a = _seq(aim, 3)
    yaw = _num(base_yaw)
    fwd = _num(forward)
    lat = _num(lateral)
    yw = _num(turn)
    if b is None or len(b) < 3 or a is None or yaw is None:
        return None
    if fwd is None or lat is None or yw is None:
        return None
    c, s = math.cos(yaw), math.sin(yaw)
    dx, dy = float(a[0]) - b[0], float(a[1]) - b[1]
    before_forward = dx * c + dy * s
    before_lateral = -dx * s + dy * c
    nx, ny = b[0] + fwd * c - lat * s, b[1] + fwd * s + lat * c
    new_yaw = yaw + yw
    c2, s2 = math.cos(new_yaw), math.sin(new_yaw)
    dx2, dy2 = float(a[0]) - nx, float(a[1]) - ny
    return {"forward": float(dx2 * c2 + dy2 * s2),
            "lateral": float(-dx2 * s2 + dy2 * c2),
            "radius": float(math.hypot(dx2, dy2)),
            "bearing": float(math.atan2(-dx2 * s2 + dy2 * c2,
                                        dx2 * c2 + dy2 * s2)),
            "before_forward": float(before_forward),
            "before_lateral": float(before_lateral)}


def seat_decision(env, plan, tag, seat_err, config):
    """Grip inside the published gate, else let the closure planner decide.

    Returns the grip dict from finish_grip, the string "fallback" (the older
    refinement path stays in charge) or the string "rejected" (this plan is not
    seated and no bounded step is left).
    """
    log = env["log"]
    err = _num(seat_err)
    gate = float(config.get("close_gate_m", 0.030))
    if err is not None and 0.0 <= err <= gate:
        log("%s: measured seat residual %.4f m is inside the %.3f m gate; closing"
            % (tag, err, gate))
        return env["finish_grip"](plan, tag, err, plan["target"])
    if not config.get("use", True):
        return "fallback"
    outcome = seat_closure(env, plan, tag, err, config)
    if isinstance(outcome, dict):
        return outcome
    if outcome == "infeasible":
        cone = float(config.get("cone_max_m", 0.050))
        if err is not None and err <= cone:
            return "fallback"
        return "rejected"
    return "fallback" if outcome == "fallback" else "rejected"


def _ask(env, inputs, tag, config, act):
    """One trial_w04_p01 call with its consumption and actions in one effect."""
    log = env["log"]
    tools = env["tools"]
    alias = config["alias"]
    if tools is None:
        log("%s: no tool handle; the closure planner cannot be asked" % tag)
        return None
    holder = {"value": None}
    try:
        context = tools.latest_observation()
        with tools.effect(context) as scope:
            value = scope.call(alias, inputs=inputs)
            decision = parse_decision(value)
            env["result"].setdefault("w04_verdicts", []).append(
                decision["verdict"])
            log("%s: %s verdict %s (actuator %s); measured %s, predicted %s, "
                "inside %s, commanded %s, binding %s"
                % (tag, alias, decision["verdict"], decision["actuator"],
                   "unknown" if decision["measured_norm"] is None
                   else "%.4f m" % decision["measured_norm"],
                   "unknown" if decision["predicted_norm"] is None
                   else "%.4f m" % decision["predicted_norm"],
                   decision["predicted_inside"], decision["motion_commanded"],
                   binding_text(decision["binding"])))
            holder["value"] = act(decision)
    except Exception as exc:  # noqa: BLE001 - a tool error is evidence
        log("%s: %s call or consumption raised %r" % (tag, alias, exc))
        return None
    return holder["value"]


def _closure_act(env, plan, tag, base, decision, config, state):
    """Guarded execution of ONE returned step plus the measured re-seat."""
    log = env["log"]
    result = env["result"]
    kind = decision["kind"]
    if kind == "inside":
        if state.get("mode") == "reach":
            log("%s: the planner reports the measured pose already inside the "
                "gate; no base step is issued" % tag)
            return ("reach", 0.0)
        measured = decision["measured_norm"]
        if measured is None:
            measured = _num(state.get("entry_error"))
        if measured is None:
            log("%s: the planner reports already_inside but supplies no measured "
                "residual; the pads are not closed" % tag)
            return ("stop", "fallback")
        result["seat_status"] = "closure_already_inside"
        result.setdefault("notes", []).append("closure_already_inside")
        return ("grip", env["finish_grip"](plan, tag, measured, plan["target"]))
    if kind == "infeasible":
        log("%s: the closure planner found no admissible step (%s)"
            % (tag, binding_text(decision["binding"])))
        result["seat_status"] = "closure_infeasible"
        return ("stop", "rejected" if state["steps"] else "infeasible")
    if kind == "undetermined":
        log("%s: the closure planner could not decide; the measured pose is kept "
            "and no motion is issued" % tag)
        result["seat_status"] = "closure_undetermined"
        return ("stop", "rejected" if state["steps"] else "fallback")
    if kind != "step":
        log("%s: the closure planner returned no usable decision" % tag)
        return ("stop", "rejected" if state["steps"] else "fallback")
    forward = decision["forward"]
    lateral = decision["lateral"]
    turn = decision["yaw"]
    if env["halt"][0] or not env["motion_ok"]():
        log("%s: the episode is terminated; the returned step is not issued" % tag)
        return ("stop", "rejected")
    deadline = float(config.get("base_deadline_s", 140.0))
    if env["elapsed"]() > deadline:
        log("%s: past the %.0f s base deadline; the returned step is not issued"
            % (tag, deadline))
        result["seat_status"] = "closure_deadline"
        return ("stop", "rejected" if state["steps"] else "fallback")
    projected = predicted_planar(base["pos"], base["yaw"], plan["aim"],
                                 forward, lateral, turn)
    min_radius = float(config.get("min_radius_m", 0.44))
    min_forward = float(config.get("min_forward_m", 0.22))
    if projected is None:
        log("%s: the returned step could not be projected onto the measured base "
            "pose; it is not issued" % tag)
        return ("stop", "rejected" if state["steps"] else "fallback")
    if projected["radius"] < min_radius or projected["forward"] < min_forward:
        log("%s: step refused: the aim would sit %.3f m from the base (forward "
            "%.3f m) after it, inside the %.2f / %.2f m standoff floor"
            % (tag, projected["radius"], projected["forward"], min_radius,
               min_forward))
        result["seat_status"] = "closure_standoff_guard"
        return ("stop", "rejected" if state["steps"] else "fallback")
    if state["steps"] == 0 and config.get("retract", True):
        if abs(forward) + abs(lateral) >= 0.030:
            residual = env["go_to"](plan, plan["pregrasp"],
                                    tag + "-closure-retract",
                                    float(config.get("retract_tol_m", 0.035)))
            log("%s: retract before the base step: measured residual %s m"
                % (tag, "unknown" if residual is None else "%.4f" % residual))
    label = "%s-closure-base%d" % (tag, state["steps"] + 1)
    new_base, moved, turned, ok = env["nav_step"](
        base, {"forward": forward, "lateral": lateral, "yaw": turn}, label)
    state["steps"] = state["steps"] + 1
    result["w04_steps"] = int(result.get("w04_steps", 0)) + 1
    if not ok:
        log("%s: navigate_relative reported failure; the measured base pose stays "
            "in charge" % label)
        return ("stop", "fallback")
    if ((abs(forward) >= 0.020 or abs(lateral) >= 0.020)
            and moved < 0.010 and turned < 0.030):
        log("%s: the base advanced only %.4f m / %.3f rad against a %.3f m "
            "command; the closure cannot continue"
            % (label, moved, turned, abs(forward) + abs(lateral)))
        return ("stop", "rejected")
    target = decision["joint4_target"]
    delta = decision["joint4_delta"]
    if target is not None and delta is not None and abs(delta) > 1e-12:
        low, high = config["limits"]["joint4_range_m"]
        cap = float(config.get("lift_cap_m", 0.06))
        if low <= target <= high and abs(delta) <= cap:
            env["lift"](target)
        else:
            log("%s: joint4 target %.4f m not applied (range [%.3f, %.3f], "
                "|delta| %.4f m vs cap %.3f m)"
                % (label, target, low, high, abs(delta), cap))
    if state.get("mode") == "reach":
        residual = env["go_to"](plan, plan["pregrasp"],
                                tag + "-closure-pre",
                                float(config.get("retract_tol_m", 0.035)))
        log("%s: pregrasp after the closure base step: measured residual %s m"
            % (tag, "unknown" if residual is None else "%.4f" % residual))
        return ("reach", residual)
    tol = float(config.get("close_tol_m", 0.020))
    seat = env["go_to"](plan, plan["target"], tag + "-closure-seat", tol)
    log("%s: seat after the closure base step: measured residual %s m"
        % (tag, "unknown" if seat is None else "%.4f" % seat))
    if seat is not None and seat <= float(config.get("close_gate_m", 0.030)):
        result["seat_status"] = "closure_reseated"
        result.setdefault("notes", []).append("closure_reseated")
        return ("grip", env["finish_grip"](plan, tag, seat, plan["target"]))
    return ("step", None)


def reach_step(env, plan, tag, residual, config):
    """ONE measured-residual base step aimed at making the seat reachable."""
    log = env["log"]
    result = env["result"]
    if not config.get("use", True) or not config.get("reach", True):
        return False
    if env["halt"][0] or not env["motion_ok"]() or not env["budget_ok"]():
        return False
    if env["tools"] is None:
        return False
    if int(result.get("w04_steps", 0)) >= int(config.get("step_cap", 3)):
        log("%s: the bounded closure budget is spent; no further base step" % tag)
        return False
    if env["elapsed"]() > float(config.get("base_deadline_s", 140.0)):
        log("%s: past the base deadline; no closure step" % tag)
        return False
    tcp = env["tcp_now"](plan["arm"])
    base = env["base_frame"]()
    if tcp is None or base is None:
        log("%s: no measured TCP/base pose; the reach step cannot be planned" % tag)
        return False
    inputs = build_inputs(plan["target"], plan["q_wxyz"], plan["arm"],
                          tcp["pos"], tcp["quat"], base["pos"], base["yaw"],
                          env["joint4"](), config["caps"], config["limits"],
                          env["clearance"](), config.get("standoff_m"))
    if inputs is None:
        log("%s: the measured poses could not be expressed as explicit inputs"
            % tag)
        return False
    log("%s: pregrasp missed by %s m; asking the closure planner for one bounded "
        "base step"
        % (tag, "an unknown distance" if residual is None else "%.4f" % residual))
    state = {"steps": 0, "mode": "reach", "entry_error": residual}
    token = _ask(env, inputs, tag, config,
                 lambda decision, b=base: _closure_act(env, plan, tag, b,
                                                       decision, config, state))
    if token is None:
        return False
    action, payload = token
    if action == "reach":
        gate = float(config.get("reach_gate_m", 0.050))
        return payload is not None and payload <= gate
    return False


def seat_closure(env, plan, tag, entry_err, config):
    """Bounded rounds of measure -> ask -> guard -> one step -> re-measure."""
    log = env["log"]
    state = {"steps": 0, "mode": "seat", "entry_error": entry_err}
    rounds = max(1, int(config.get("rounds", 2)))
    cap = int(config.get("step_cap", 3))
    for rnd in range(rounds):
        if env["halt"][0] or not env["motion_ok"]() or not env["budget_ok"]():
            log("%s: closure round %d skipped (halt, clock or budget)"
                % (tag, rnd + 1))
            return "fallback" if state["steps"] == 0 else "rejected"
        if int(env["result"].get("w04_steps", 0)) >= cap:
            log("%s: the bounded closure step budget is spent" % tag)
            return "rejected"
        tcp = env["tcp_now"](plan["arm"])
        base = env["base_frame"]()
        if tcp is None or base is None:
            log("%s: closure round %d has no measured TCP/base pose"
                % (tag, rnd + 1))
            return "fallback" if state["steps"] == 0 else "rejected"
        joint4 = env["joint4"]()
        clearance = env["clearance"]()
        inputs = build_inputs(plan["target"], plan["q_wxyz"], plan["arm"],
                              tcp["pos"], tcp["quat"], base["pos"],
                              base["yaw"], joint4, config["caps"],
                              config["limits"], clearance,
                              config.get("standoff_m"))
        if inputs is None:
            log("%s: closure round %d: the measured pose could not be expressed "
                "as explicit inputs" % (tag, rnd + 1))
            return "fallback" if state["steps"] == 0 else "rejected"
        try:
            measured = float(np.linalg.norm(
                np.asarray(tcp["pos"], dtype=float)
                - np.asarray(plan["target"], dtype=float)))
        except Exception:
            measured = None
        log("%s: closure round %d: measured seat residual %s, joint4 %s, chassis "
            "clearance %s"
            % (tag, rnd + 1,
               "unknown" if measured is None else "%.4f m" % measured,
               "unknown" if joint4 is None else "%.4f m" % joint4,
               "unknown" if clearance is None else "%.4f m" % clearance))
        token = _ask(env, inputs, tag, config,
                     lambda decision, b=base: _closure_act(env, plan, tag, b,
                                                           decision, config,
                                                           state))
        if token is None:
            return "fallback" if state["steps"] == 0 else "rejected"
        action, payload = token
        if action == "grip":
            return payload
        if action == "stop":
            return payload
        log("%s: closure round %d moved the base and re-measured; continuing"
            % (tag, rnd + 1))
    log("%s: %d closure round(s) did not seat the pads" % (tag, rounds))
    return "rejected" if state["steps"] else "fallback"
