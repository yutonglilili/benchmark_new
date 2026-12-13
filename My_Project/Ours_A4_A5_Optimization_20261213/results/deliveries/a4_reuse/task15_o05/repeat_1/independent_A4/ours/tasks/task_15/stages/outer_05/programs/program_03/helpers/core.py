"""Shared consumer logic for the trial_w05_p01 pre-execution feasibility gate.

The gate never moves or measures the robot by itself: the hosting policy passes
its own module namespace as ``env`` and every callable (``call``, ``log``,
``joints_now``, ``tcp_now``, ``grasp_object``, ``_SharedScope``, ``TOOLS``,
``HALT``) is looked up lazily, i.e. after the public API has been bound.

Frames and units are the published ones: world metres, xyzw quaternions,
radians.  joint4 is prismatic travel inside [0.0, 0.46] m and is never a height
and never a TCP coordinate.  A missing component is None, never zero, and a
null query answer is not a pass.
"""

import math

ORIENTATION_TOLERANCE_RAD = 0.017453292519943295
TRANSVERSE_TOLERANCE_M = 0.001
JOINT4_MARGIN_TOLERANCE_M = 1e-6
GRASP_PLANE_SLAB_M = 0.010
POSTGRASP_LIFT_M = 0.10
JOINT4_BOUNDS_M = (0.0, 0.46)
JOINT4_INDEX = 3
MAX_CLOUD_POINTS = 2000

STATUSES = ("realizable", "unrealizable", "unknown")

# refuse: stop an unrealizable pair; refresh: re-ask once when the answer is
# unknown; registry: remember aims that must not be re-issued blindly; order:
# ask once for the whole shortlist and demote instead of dropping.
MODES = {
    "drop": {"refuse": True, "refresh": True, "registry": True, "order": False},
    "demote": {"refuse": False, "refresh": True, "registry": True, "order": True},
    "once": {"refuse": True, "refresh": False, "registry": False, "order": False},
}


def _num(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except Exception:
        return None
    return out if math.isfinite(out) else None


def _vec(value, n):
    """Exactly n finite floats, else None (a missing component is not zero)."""
    if value is None:
        return None
    try:
        flat = [float(v) for v in list(value)]
    except Exception:
        return None
    if len(flat) < int(n):
        return None
    out = flat[:int(n)]
    for v in out:
        if not math.isfinite(v):
            return None
    return out


def _cloud(points):
    """The visible partial cloud as (N, 3) number lists, else None."""
    if points is None:
        return None
    try:
        rows = list(points)
    except Exception:
        return None
    out = []
    for row in rows:
        xyz = _vec(row, 3)
        if xyz is not None:
            out.append(xyz)
    if not out:
        return None
    if len(out) > MAX_CLOUD_POINTS:
        stride = int(math.ceil(float(len(out)) / float(MAX_CLOUD_POINTS)))
        out = out[::max(1, stride)]
    return out


def _entry(cand, index):
    pre = cand.get("pregrasp")
    pre_pos = None
    pre_quat = None
    if isinstance(pre, (tuple, list)) and len(pre) >= 2:
        pre_pos = _vec(pre[0], 3)
        pre_quat = _vec(pre[1], 4)
    return {"candidate_index": int(index),
            "pregrasp_position_m": pre_pos,
            "pregrasp_quaternion_xyzw": pre_quat,
            "grasp_position_m": _vec(cand.get("g_pos"), 3),
            "grasp_quaternion_xyzw": _vec(cand.get("g_q"), 4)}


def payload(cands, object_points, joints_20d, tcp_position,
            joint4_index=JOINT4_INDEX, joint4_bounds=JOINT4_BOUNDS_M,
            postgrasp_lift_m=POSTGRASP_LIFT_M, finger_span_max_m=None,
            step_budget_steps=None):
    """The frozen w05 input for one pair (dict) or an aligned shortlist, or None."""
    if isinstance(cands, dict):
        cands = [cands]
    if not isinstance(cands, (list, tuple)) or not cands:
        return None
    entries = []
    for i, cand in enumerate(cands):
        if not isinstance(cand, dict):
            return None
        entries.append(_entry(cand, i))
    try:
        lo = float(joint4_bounds[0])
        hi = float(joint4_bounds[1])
    except Exception:
        lo, hi = JOINT4_BOUNDS_M
    try:
        jindex = int(joint4_index)
    except Exception:
        jindex = JOINT4_INDEX
    if jindex < 0:
        jindex = JOINT4_INDEX
    span = None if finger_span_max_m is None else _num(finger_span_max_m)
    steps = None if step_budget_steps is None else int(step_budget_steps)
    return {"candidates": entries,
            "joints_20d": _vec(joints_20d, 20),
            "current_tcp_position_m": _vec(tcp_position, 3),
            "object_points": _cloud(object_points),
            "joint4_index": jindex,
            "joint4_bounds_m": [lo, hi],
            "postgrasp_lift_m": float(postgrasp_lift_m),
            "finger_span_max_m": span,
            "orientation_tolerance_rad": ORIENTATION_TOLERANCE_RAD,
            "transverse_tolerance_m": TRANSVERSE_TOLERANCE_M,
            "joint4_margin_tolerance_m": JOINT4_MARGIN_TOLERANCE_M,
            "grasp_plane_slab_m": GRASP_PLANE_SLAB_M,
            "step_budget_steps": steps}


def _describe(view):
    parts = ["status=%s" % (view.get("status"),),
             "binding=%s" % (view.get("binding"),)]
    for name, label in (("required_joint4_rise_m", "rise_m"),
                        ("joint4_travel_remaining_m", "travel_m"),
                        ("joint4_shortfall_m", "shortfall_m"),
                        ("closing_status", "closing"),
                        ("closing_width_m", "width_m"),
                        ("closing_span_shortfall_m", "span_shortfall_m"),
                        ("approach_transverse_m", "transverse_m")):
        value = view.get(name)
        if value is None:
            continue
        if isinstance(value, str):
            parts.append("%s=%s" % (label, value))
        else:
            parts.append("%s=%.4f" % (label, float(value)))
    reasons = view.get("reasons") or {}
    if reasons:
        parts.append("unavailable=%s" % (sorted(reasons),))
    return ", ".join(parts)


def read(raw, index=0):
    """One frozen w05 answer -> a normalised view; never raises on bad input."""
    view = {"usable": False, "status": None, "binding": None, "note": "",
            "joint4_position_m": None, "joint4_travel_remaining_m": None,
            "joint4_at_upper_bound": None, "required_joint4_rise_m": None,
            "joint4_shortfall_m": None, "approach_transverse_m": None,
            "closing_status": None, "closing_width_m": None,
            "closing_span_shortfall_m": None, "reasons": {}}
    if not isinstance(raw, dict):
        view["note"] = "no verdict object"
        return view
    reasons = {}
    top = raw.get("unavailable_reason")
    if isinstance(top, dict):
        for key, value in top.items():
            if isinstance(key, str) and value is not None:
                reasons[key] = value
    entry = None
    entries = raw.get("candidates")
    if isinstance(entries, list):
        for item in entries:
            if isinstance(item, dict) and item.get("candidate_index") == int(index):
                entry = item
                break
        if entry is None:
            for item in entries:
                if isinstance(item, dict):
                    entry = item
                    break
    if entry is None:
        view["reasons"] = reasons
        view["note"] = "no candidate entry in the verdict"
        return view
    status = entry.get("approach_status")
    if status not in STATUSES:
        view["reasons"] = reasons
        view["note"] = "approach_status %r is not the frozen enum" % (status,)
        return view
    view["status"] = status
    binding = entry.get("binding_limitation")
    view["binding"] = binding if isinstance(binding, str) else None
    view["joint4_position_m"] = _num(raw.get("joint4_position_m"))
    view["joint4_travel_remaining_m"] = _num(raw.get("joint4_travel_remaining_m"))
    upper = raw.get("joint4_at_upper_bound")
    view["joint4_at_upper_bound"] = upper if isinstance(upper, bool) else None
    for name in ("required_joint4_rise_m", "joint4_shortfall_m",
                 "approach_transverse_m", "closing_width_m",
                 "closing_span_shortfall_m"):
        view[name] = _num(entry.get(name))
    closing = entry.get("closing_status")
    view["closing_status"] = closing if isinstance(closing, str) else None
    own = entry.get("unavailable_reason")
    if isinstance(own, dict):
        for key, value in own.items():
            if isinstance(key, str) and value is not None:
                reasons[key] = value
    view["reasons"] = reasons
    view["usable"] = True
    view["note"] = _describe(view)
    return view


def read_many(raw, n):
    return [read(raw, i) for i in range(int(n))]


def decide(view, refuse=True, demote=False):
    """-> (action, why) with action in {allow, refresh, refuse, demote}."""
    if not isinstance(view, dict) or not view.get("usable"):
        return "allow", "no usable verdict: the inherited attempt is kept"
    status = view.get("status")
    if status == "realizable":
        return "allow", "realizable from the measured state"
    if status == "unknown":
        return "refresh", "unknown (%s)" % (view.get("note") or "no reason",)
    binding = view.get("binding")
    if demote:
        return "demote", "unrealizable/%s demoted, not dropped" % (binding,)
    if refuse:
        return "refuse", "unrealizable/%s" % (binding,)
    return "allow", "unrealizable/%s not acted on" % (binding,)


def aim_key(position, decimals=4):
    pos = _vec(position, 3)
    if pos is None:
        return None
    return tuple(round(v, int(decimals)) for v in pos)


def grasp_execute_failure(res):
    """Did the recorded attempt fail at the grasp execute segment?"""
    if not isinstance(res, dict):
        return False
    code = res.get("failure_code")
    code = "" if code is None else str(code).upper()
    if "GRASP_EXECUTION" in code:
        return True
    phase = res.get("failure_phase")
    phase = "" if phase is None else str(phase).lower()
    return phase in ("grasp", "grasp_execute", "grasp_approach", "grasp_close")


def _close(a, b, tol):
    if a is None or b is None or len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if abs(float(x) - float(y)) > float(tol):
            return False
    return True


class FeasibilityGate(object):
    """Ask trial_w05_p01 about one exact grasp pair and act on that verdict.

    ``attempt`` screens the pair a moment before the command, decides, and then
    issues grasp_object inside the same effect scope as that decision (or joins
    the caller's open scope), so the recorded effect covers the commanded pose.
    ``order`` is the batch form used by the demote strategy.  Nothing here ever
    overrides the post-attempt hold evidence, and no branch converts joint4
    travel into a height.
    """

    def __init__(self, env, alias="trial_w05_p01", mode="drop",
                 joint4_index=JOINT4_INDEX, joint4_bounds=JOINT4_BOUNDS_M,
                 postgrasp_lift_m=POSTGRASP_LIFT_M, finger_span_max_m=None,
                 step_budget_steps=None, arm_when_travel_below_m=None):
        self.env = env if isinstance(env, dict) else {}
        self.alias = str(alias)
        self.mode = mode if mode in MODES else "drop"
        policy = MODES[self.mode]
        self.refuse_mode = bool(policy["refuse"])
        self.refresh = bool(policy["refresh"])
        self.registry = bool(policy["registry"])
        self.order_mode = bool(policy["order"])
        try:
            self.joint4_index = max(0, int(joint4_index))
        except Exception:
            self.joint4_index = JOINT4_INDEX
        try:
            self.bounds = (float(joint4_bounds[0]), float(joint4_bounds[1]))
        except Exception:
            self.bounds = JOINT4_BOUNDS_M
        try:
            self.lift = float(postgrasp_lift_m)
        except Exception:
            self.lift = POSTGRASP_LIFT_M
        self.finger_span = finger_span_max_m
        self.step_budget = step_budget_steps
        self.arm_below = arm_when_travel_below_m
        self.queries = 0
        self.refused = []
        self.exhausted = []
        self.views = {}
        self.snapshots = {}

    # ---- environment lookups (the policy binds its API after import) ------
    def _log(self, message):
        fn = self.env.get("log")
        if not callable(fn):
            return
        try:
            fn(message)
        except Exception:
            pass

    def _call(self, label, fn, *args):
        wrap = self.env.get("call")
        if not callable(wrap) or not callable(fn):
            return None
        try:
            return wrap(label, fn, *args)
        except Exception:
            return None

    def _halted(self):
        try:
            return bool(self.env["HALT"][0])
        except Exception:
            return False

    def _tools(self):
        try:
            handles = self.env.get("TOOLS")
            return handles[0] if handles else None
        except Exception:
            return None

    def _scope_cm(self, tools, context):
        factory = self.env.get("_SharedScope")
        if not callable(factory):
            return None
        try:
            return factory(tools, context)
        except Exception:
            return None

    # ---- measurement -----------------------------------------------------
    def _measure(self):
        joints = None
        tcp = None
        fn = self.env.get("joints_now")
        if callable(fn):
            try:
                joints = fn()
            except Exception:
                joints = None
        fn = self.env.get("tcp_now")
        if callable(fn):
            try:
                pair = fn(0)
                if isinstance(pair, (tuple, list)) and len(pair) >= 1:
                    tcp = pair[0]
            except Exception:
                tcp = None
        return joints, tcp

    def _joint4_tcp(self):
        joints, tcp = self._measure()
        j4 = None
        if joints is not None:
            try:
                if len(joints) > self.joint4_index:
                    j4 = _num(list(joints)[self.joint4_index])
            except Exception:
                j4 = None
        tcp_out = None
        if tcp is not None:
            try:
                tcp_out = tuple(float(v) for v in list(tcp)[:3])
            except Exception:
                tcp_out = None
        return j4, tcp_out

    def _state(self, cands, cup_points):
        joints, tcp = self._measure()
        return payload(cands, cup_points, joints, tcp, self.joint4_index,
                       self.bounds, self.lift, self.finger_span,
                       self.step_budget)

    # ---- the command -----------------------------------------------------
    def _plain(self, cand, cup, tag, k):
        grasp = self.env.get("grasp_object")
        if grasp is None:
            self._log("%s: no grasp_object binding; no attempt driven" % tag)
            return None
        return self._call("%s:grasp%d" % (tag, k), grasp, cand.get("pregrasp"),
                          (cand.get("g_pos"), cand.get("g_q")),
                          cup.get("prompt"), 0)

    def _register(self, store, cand, note, tag):
        key = aim_key(cand.get("g_pos"))
        if key is None:
            return
        if key not in store:
            store.append(key)
        del store[:-24]
        self._log("%s: %s; the aim %s is not re-issued blindly"
                  % (tag, note, tuple(round(v, 3) for v in key)))

    def _other(self, window, slot):
        if not isinstance(window, (list, tuple)):
            return False
        for i, cand in enumerate(window):
            if i == int(slot) or not isinstance(cand, dict):
                continue
            key = aim_key(cand.get("g_pos"))
            if key is None or key in self.refused or key in self.exhausted:
                continue
            return True
        return False

    # ---- the decision ----------------------------------------------------
    def attempt(self, cand, cup, tag, k, window=None, slot=0):
        """Screen this exact pair, then command the grasp in the same scope."""
        out = {"refused": False, "res": None, "status": None,
               "why": "inherited", "view": None}
        if not isinstance(cand, dict) or not isinstance(cup, dict):
            return out
        key = aim_key(cand.get("g_pos"))
        if self.registry and key is not None and key in self.exhausted \
                and self._other(window, slot):
            out["refused"] = True
            out["why"] = ("aim already failed at grasp execute with a realizable "
                          "budget")
            self._log("%s: %s; another candidate is driven instead"
                      % (tag, out["why"]))
            return out
        tools = self._tools()
        if tools is None:
            out["why"] = "no tool handle"
            out["res"] = self._plain(cand, cup, tag, k)
            return out
        if self._halted():
            out["why"] = "episode already terminated"
            return out
        if self.arm_below is not None:
            j4, _tcp = self._joint4_tcp()
            if j4 is not None:
                travel = float(self.bounds[1]) - float(j4)
                if travel > float(self.arm_below):
                    out["why"] = ("joint4 travel remaining %.3f m is above the "
                                  "%.3f m arming threshold"
                                  % (travel, float(self.arm_below)))
                    self._log("%s: %s; the inherited attempt is driven unscreened"
                              % (tag, out["why"]))
                    out["res"] = self._plain(cand, cup, tag, k)
                    return out
        need_query = True
        cached = self.views.get(key) if key is not None else None
        if isinstance(cached, dict):
            snap = self.snapshots.get(key)
            j4, tcp = self._joint4_tcp()
            if snap is not None and j4 is not None and tcp is not None \
                    and abs(float(snap[0]) - float(j4)) <= 1e-9 \
                    and _close(snap[1], tcp, 1e-9):
                out["view"] = cached
                out["status"] = cached.get("status")
                out["why"] = "batch verdict reused at unchanged joint4/TCP"
                need_query = False
        payload_in = self._state(cand, cup.get("pts")) if need_query else None
        if need_query and payload_in is None:
            self._log("%s: the pair is unreadable; the inherited attempt is kept"
                      % tag)
            out["res"] = self._plain(cand, cup, tag, k)
            return out
        try:
            context = tools.latest_observation()
        except Exception as exc:
            self._log("%s: no public observation for the feasibility gate (%r); "
                      "the inherited attempt is kept" % (tag, exc))
            out["res"] = self._plain(cand, cup, tag, k)
            return out
        cm = self._scope_cm(tools, context)
        if cm is None:
            self._log("%s: no effect scope for the feasibility gate; the "
                      "inherited attempt is kept" % tag)
            out["res"] = self._plain(cand, cup, tag, k)
            return out
        issued = [False]
        try:
            with cm as scope:
                view = out["view"] if isinstance(out["view"], dict) else None
                if need_query:
                    raw = scope.call(self.alias, inputs=payload_in)
                    self.queries += 1
                    view = read(raw)
                    self._log("%s: feasibility %s"
                              % (tag, view.get("note") or "no verdict"))
                    action, why = decide(view, refuse=self.refuse_mode,
                                         demote=self.order_mode)
                    if action == "refresh":
                        if not self.refresh:
                            action = "allow"
                            why = "unknown is kept as the inherited attempt"
                        else:
                            fresh = self._state(cand, cup.get("pts"))
                            again = None
                            if fresh is not None:
                                raw2 = scope.call(self.alias, inputs=fresh)
                                self.queries += 1
                                again = read(raw2)
                            if isinstance(again, dict) and again.get("usable"):
                                view = again
                                self._log("%s: feasibility re-queried %s"
                                          % (tag, view.get("note") or "no verdict"))
                                action, why = decide(view,
                                                     refuse=self.refuse_mode,
                                                     demote=self.order_mode)
                                if action == "refresh":
                                    action = "allow"
                                    why = "still unknown after the re-query"
                            else:
                                action = "allow"
                                why = "the re-query is unusable"
                    if key is not None and isinstance(view, dict) \
                            and view.get("usable"):
                        self.views[key] = view
                        self.snapshots[key] = self._joint4_tcp()
                else:
                    action, why = decide(out["view"], refuse=self.refuse_mode,
                                         demote=self.order_mode)
                    if action == "refresh":
                        action = "allow"
                out["view"] = view
                out["status"] = view.get("status") if isinstance(view, dict) else None
                out["why"] = why
                if action in ("refuse", "demote"):
                    if self.refuse_mode:
                        out["refused"] = True
                        self._register(self.refused, cand,
                                       "pre-execution refusal (%s)" % (why,), tag)
                        self._log("%s: %s is not commanded (%s)"
                                  % (tag, out["status"], why))
                        return out
                    self._log("%s: %s (%s) is driven last by the feasibility "
                              "order, not dropped" % (tag, out["status"], why))
                issued[0] = True
                out["res"] = self._plain(cand, cup, tag, k)
        except Exception as exc:
            self._log("%s: the feasibility gate failed (%r); the inherited "
                      "attempt is kept" % (tag, exc))
        if out["res"] is None and not out["refused"] and not self._halted():
            if issued[0]:
                self._log("%s: the screened grasp returned no result" % tag)
            out["res"] = self._plain(cand, cup, tag, k)
        return out

    def order(self, window, cup, tag):
        """One batch query for the shortlist; realizable first, unrealizable last."""
        items = list(window) if isinstance(window, (list, tuple)) else []
        if not items or not self.order_mode:
            return items
        tools = self._tools()
        if tools is None or self._halted():
            return items
        cup_points = cup.get("pts") if isinstance(cup, dict) else None
        payload_in = self._state(items, cup_points)
        if payload_in is None:
            return items
        try:
            context = tools.latest_observation()
        except Exception as exc:
            self._log("%s: no public observation for the feasibility order (%r)"
                      % (tag, exc))
            return items
        cm = self._scope_cm(tools, context)
        if cm is None:
            return items
        views = None
        try:
            with cm as scope:
                raw = scope.call(self.alias, inputs=payload_in)
                self.queries += 1
                views = read_many(raw, len(items))
        except Exception as exc:
            self._log("%s: the feasibility order failed (%r); the sampled order is "
                      "kept" % (tag, exc))
            return items
        ranks = []
        for i, cand in enumerate(items):
            view = views[i] if i < len(views) else None
            key = aim_key(cand.get("g_pos")) if isinstance(cand, dict) else None
            if key is not None and isinstance(view, dict) and view.get("usable"):
                self.views[key] = view
                self.snapshots[key] = self._joint4_tcp()
            status = view.get("status") if isinstance(view, dict) else None
            if key is not None and key in self.exhausted:
                rank = 3
            elif status == "realizable":
                rank = 0
            elif status == "unrealizable":
                rank = 2
            else:
                rank = 1
            ranks.append((rank, i, status))
        ranks.sort()
        ordered = [items[i] for _rank, i, _status in ranks]
        self._log("%s: feasibility order %s with statuses %s"
                  % (tag, [c.get("idx") if isinstance(c, dict) else None
                           for c in ordered],
                     [status for _rank, _i, status in ranks]))
        return ordered

    def note_failure(self, cand, gate, res, tag):
        """Register an aim whose realizable pair still failed at grasp execute."""
        if not self.registry:
            return
        if not isinstance(gate, dict) or gate.get("refused"):
            return
        view = gate.get("view")
        status = view.get("status") if isinstance(view, dict) else None
        if status not in ("realizable", "unknown"):
            return
        if not grasp_execute_failure(res):
            return
        self._register(self.exhausted, cand,
                       "the budget held (%s) yet the attempt failed at grasp "
                       "execute" % (status,), tag)
