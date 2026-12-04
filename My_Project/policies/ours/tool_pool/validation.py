"""Shared hard contracts and evaluation states. No task-specific quality rules.

output_schema.normal/rejection are JSON Schema 2020-12 schemas over canonical
public values. Arrays retain dtype/shape/items, tuples retain their identity.
The same normalization is used after transport in smoke and formal evaluation.
"""
import ast
import inspect
import math
from collections import Counter, defaultdict

import numpy as np
from jsonschema import Draft202012Validator

try:
    from public_codec import encode, restore_public
except ImportError:
    from policies.ours.runtime import encode, restore_public


def canonical_value(value):
    value = restore_public(encode(restore_public(value)))
    def project(v):
        if isinstance(v, np.ndarray):
            return {"__ours_array__": True, "dtype": str(v.dtype),
                    "shape": list(v.shape),
                    "items": project(v.astype(str).tolist() if v.dtype.kind in "Mm" else v.tolist())}
        if isinstance(v, complex):
            return {"__ours_complex__": [project(v.real), project(v.imag)]}
        if isinstance(v, tuple):
            return {"__ours_tuple__": [project(x) for x in v]}
        if isinstance(v, bytes):
            return {"__ours_bytes__": list(v)}
        if isinstance(v, dict):
            return {k: project(x) for k, x in v.items()}
        if isinstance(v, list):
            return [project(x) for x in v]
        if isinstance(v, float) and not math.isfinite(v):
            raise ValueError("nonfinite public output")
        return v
    return project(value)


def output_contract(value):
    if not isinstance(value, dict) or set(value) != {"normal", "rejection"}:
        raise ValueError("output_schema requires normal and rejection (schema or null)")
    if not isinstance(value["normal"], dict) or value["rejection"] is not None and not isinstance(value["rejection"], dict):
        raise ValueError("output branches must be JSON Schema objects")
    def local_schema(schema):
        if isinstance(schema, dict):
            for key, item in schema.items():
                if key in ("$ref", "$dynamicRef") and (not isinstance(item, str) or not item.startswith("#")):
                    raise ValueError("output schema references must be local; no network/file reads")
                local_schema(item)
        elif isinstance(schema, list):
            for item in schema:
                local_schema(item)
    for schema in value.values():
        if schema is not None:
            local_schema(schema)
            Draft202012Validator.check_schema(schema)
    return value


def validate_output(value, contract):
    output_contract(contract)
    projected = canonical_value(value)
    matches, errors = [], []
    for branch, schema in contract.items():
        if schema is None:
            continue
        failure = next(Draft202012Validator(schema).iter_errors(projected), None)
        if failure is None:
            matches.append(branch)
        else:
            errors.append(branch + ": " + "/".join(map(str, failure.absolute_path)) + ": " + failure.message)
    if len(matches) != 1:
        raise ValueError("output must match exactly one hard branch; " + "; ".join(errors))
    return matches[0]


def callable_signature(function, names):
    if not callable(function):
        raise ValueError("entry point is not callable")
    sig = inspect.signature(function)
    try:
        sig.bind(*[object() for _ in names])
    except TypeError as exc:
        raise ValueError("entry requires (" + ", ".join(names) + "): " + str(exc)) from exc
    if inspect.iscoroutinefunction(function) or inspect.isgeneratorfunction(function):
        raise ValueError("entry must be a synchronous function")


def classification(value):
    if not isinstance(value, dict) or set(value) != {"evaluation_status", "reason"}:
        raise ValueError("classify_case must return evaluation_status and reason")
    if value["evaluation_status"] not in ("quality", "expected_rejection", "unscorable") or not isinstance(value["reason"], str):
        raise ValueError("invalid case classification")
    return value


def validate_plan(rows, references):
    required = [r["id"] for r in references if r["required"]]
    for row in rows:
        classification({k: row[k] for k in ("evaluation_status", "reason")})
        if row["evaluation_status"] == "quality" and any(not row["references"][k]["available"] for k in required):
            raise ValueError("quality case lacks required reference: " + row["case_id"])
        if row["evaluation_status"] != "quality" and not row["reason"].strip():
            raise ValueError("non-quality case requires a reason")
    if not any(r["evaluation_status"] == "quality" for r in rows):
        raise ValueError("insufficient_evaluation_evidence: zero quality cases")


def smoke_cases(cases, layouts):
    """Cover structure/operation/missing forms first, then unused seeds/stable ID."""
    remaining = sorted(cases, key=lambda c: c["case_id"])
    chosen, seen, seeds = [], set(), set()
    def features(c):
        return {(key, str(c.get(key))) for key in ("operation", "missing_form")} | {("layout", str(layouts[c["case_id"]]))}
    while remaining and len(chosen) < 5:
        row = min(remaining, key=lambda c: (-len(features(c) - seen), c["seed"] in seeds, c["case_id"]))
        remaining.remove(row)
        chosen.append(row["case_id"])
        seen.update(features(row)); seeds.add(row["seed"])
    return dict(smoke_case_ids=chosen, actual_count=len(chosen), insufficient_case_count=len(chosen) < 5)


def candidate_summary(rows, case_plan):
    """A common quality denominator. Errors cannot become missing/zero scores."""
    try:
        from scoring_core import aggregate
    except ImportError:
        from .scoring_core import aggregate
    expected = {r["case_id"]: r["evaluation_status"] for r in case_plan}
    complete = len(rows) == len(expected) and {r["case_id"] for r in rows} == set(expected)
    counts = Counter(expected.values())
    quality = [r for r in rows if expected[r["case_id"]] == "quality"]
    rejection = [r for r in rows if expected[r["case_id"]] == "expected_rejection"]
    eligible = complete and bool(counts["quality"]) and all(not r.get("error_domain") for r in rows)
    eligible = eligible and all(r.get("evaluation_status") == "scored" for r in quality)
    eligible = eligible and all(r.get("rejection_ok") is True for r in rejection)
    evaluable_ready = bool(eligible and all(r["ready"] is True for r in quality))
    seeds = defaultdict(Counter)
    for r in case_plan:
        seeds[str(r["seed"])][r["evaluation_status"]] += 1
    return dict(eligible=eligible, score_q=aggregate(quality) if eligible else None,
        quality_count=counts["quality"], expected_rejection_count=counts["expected_rejection"],
        unscorable_count=counts["unscorable"], case_count=len(expected), seed_coverage=dict(seeds),
        rejection_correct_rate=sum(r.get("rejection_ok") is True for r in rejection) / len(rejection) if rejection else None,
        usable_output_rate=sum(r.get("hard_contract_ok") is True for r in rows) / len(expected) if expected else None,
        evaluable_cases_ready=evaluable_ready, all_fixed_cases_verified=evaluable_ready and not counts["unscorable"],
        ready=evaluable_ready and not counts["unscorable"])


def validate_program_submission(files, aliases, *, inherited=None):
    """Builder and self-test consume the same layout/signature/dependency contract."""
    try:
        from ours_delivery import tool_requirements
    except ImportError:
        from .delivery import tool_requirements
    import json
    inherited = inherited or {}
    if any(k in aliases and aliases[k] != v for k, v in inherited.items()):
        raise ValueError("cannot rebind an inherited frozen alias")
    aliases = dict(inherited) | aliases
    if not {"policy.py", "tool_requirements.json"} <= files.keys():
        raise ValueError("program requires policy.py and tool_requirements.json")
    for name, source in files.items():
        if name not in ("policy.py", "tool_requirements.json") and not (name.startswith("helpers/") and name.count("/") == 1 and name.endswith(".py")):
            raise ValueError("invalid program layout: " + name)
        if name.endswith(".py"):
            ast.parse(source, filename=name)
    tree = ast.parse(files["policy.py"])
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_task"), None)
    if fn is None:
        raise ValueError("policy.py needs run_task(public, tools)")
    # This checks only the declared call signature; imports are checked in jail.
    declaration = ast.FunctionDef(name=fn.name, args=fn.args, body=[ast.Pass()], decorator_list=[])
    declaration.returns = None
    for arg in [*declaration.args.posonlyargs, *declaration.args.args, *declaration.args.kwonlyargs,
                *([declaration.args.vararg] if declaration.args.vararg else []),
                *([declaration.args.kwarg] if declaration.args.kwarg else [])]:
        arg.annotation = None
    declaration.args.defaults = [ast.Constant(None) for _ in declaration.args.defaults]
    declaration.args.kw_defaults = [ast.Constant(None) if x is not None else None for x in declaration.args.kw_defaults]
    scope = {}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[declaration], type_ignores=[])), "signature", "exec"), scope)
    callable_signature(scope["run_task"], ("public", "tools"))
    return tool_requirements(json.loads(files["tool_requirements.json"]), aliases)


def check_fixture(fixture, result):
    """Independent literal answers and trusted numerical invariants, not estimates."""
    expected = fixture.get("expected")
    if not isinstance(expected, dict) or not expected:
        raise ValueError("fixture requires independent expected values")
    allowed = {"ready", "evaluation_status", "status", "score_min", "score_max", "measurements"}
    if set(expected) - allowed:
        raise ValueError("unknown independent fixture expectation")
    for key in ("score_min", "score_max"):
        if key in expected and (type(expected[key]) not in (int,float) or not math.isfinite(expected[key]) or expected[key] < 0):
            raise ValueError("fixture score answer must be finite and nonnegative")
    for key in ("ready", "evaluation_status", "status"):
        if key in expected and (type(result.get(key)) is not type(expected[key]) or result[key] != expected[key]):
            raise ValueError("fixture " + key + " differs from independent answer")
    for key, op in (("score_min", lambda a,b:a >= b), ("score_max", lambda a,b:a <= b)):
        if key in expected and not op(result["score"], expected[key]):
            raise ValueError("fixture " + key + " violated")
    for key, answer in expected.get("measurements", {}).items():
        actual = result["measurements"][key]
        if type(actual) not in (int, float) or not math.isfinite(actual) or not math.isclose(actual, answer, rel_tol=0, abs_tol=fixture.get("atol", 1e-9)):
            raise ValueError("fixture measurement differs: " + key)
    for invariant in fixture.get("invariants", []):
        try:
            import critic_math
        except ImportError:
            from . import critic_math
        functions = {"distance3": (critic_math.distance3, "m"), "direction_error": (critic_math.direction_error, "rad"),
                     "orientation_error_xyzw": (critic_math.orientation_error_xyzw, "rad"),
                     "boundary_distance": (critic_math.boundary_distance, "m")}
        function, unit = functions[invariant["function"]]
        if invariant["unit"] != unit:
            raise ValueError("fixture invariant unit mismatch")
        answer = function(*restore_public(invariant["operands"]))
        actual = result["measurements"][invariant["measurement"]]
        if type(actual) not in (int, float) or not math.isfinite(actual) or not math.isclose(actual, answer, rel_tol=0, abs_tol=fixture.get("atol", 1e-9)):
            raise ValueError("trusted numerical invariant violated")
