"""Shared hard contracts and evaluation states. No task-specific quality rules.

output_schema.normal/rejection are JSON Schema 2020-12 schemas over canonical
public values. Arrays retain dtype/shape/items, tuples retain their identity.
The same normalization is used after transport in implementation checks and formal evaluation.
"""
import ast
import inspect
import math
import re
from collections import Counter, defaultdict
from fractions import Fraction

import numpy as np
from jsonschema import Draft202012Validator, SchemaError

CLASSIFICATIONS = ("quality", "expected_rejection", "unscorable")
EFFECT_STATUSES = ("pass", "fail", "unknown")
METRIC_ROLES = ("gate", "ranking", "diagnostic")
METRIC_SCOPES = ("quality", "output_quality", "execution_effect")
METRIC_MISSING = ("error", "unknown")
GATE_OPERATORS = ("ge", "le", "eq")
METRIC_TEXT_FIELDS = ("name", "semantic", "unit", "reference", "applicability")
METRIC_REQUIRED_FIELDS = (*METRIC_TEXT_FIELDS, "role", "missing", "scopes")
MAX_SELF_TEST_CASES = 5
CRITIC_SIGNATURES = {"prepare_inputs": ("context",), "classify_case": ("case", "api"),
                  "evaluate": ("output", "case", "api"), "check_effect": ("event", "api")}
IO_FIELDS = ("input_schema", "output_schema", "input_description", "output_description", "output_handling")
TARGET_REQUIRED_FIELDS = ("objective", "context_operations", *IO_FIELDS)
CONTEXT_BINDING_FIELDS = ("operation", "target_entity", "required", "max_public_calls", "invalidated_by")
CONTEXT_BINDING_STATUSES = ("available", "missing", "too_old", "invalidated", "order_unavailable")


def context_binding_contract(declarations, public_operations=None):
    """Validate the optional target declaration against the complete public catalog.

    Without a catalog this checks format only. Formal preparation supplies the
    manifest catalog, independently of which operations occur in the source set.
    """
    def fail(pointer, message):
        error = ValueError(pointer + ": " + message)
        error.location = dict(json_pointer=pointer)
        raise error
    def operation(value, pointer, *, reset=False):
        if not isinstance(value, str) or not value.isidentifier() or not value.isascii():
            fail(pointer, "expected an exact public operation name")
        if public_operations is not None and value not in public_operations and not (reset and value=="initial_observation"):
            fail(pointer, "operation is not in the complete authorized public catalog")
    if not isinstance(declarations, dict) or not declarations:
        fail("/context_bindings", "expected a nonempty role object")
    for role, binding in declarations.items():
        if not isinstance(role, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", role):
            fail("/context_bindings", "roles must be plain identifiers of length 1-64")
        pointer = "/context_bindings/" + role
        if not isinstance(binding, dict):
            fail(pointer, "expected a binding object")
        for field in binding.keys() - set(CONTEXT_BINDING_FIELDS):
            fail(pointer + "/" + field, "unknown binding field")
        for field in set(CONTEXT_BINDING_FIELDS) - {"target_entity"} - binding.keys():
            fail(pointer + "/" + field, "required binding field")
        operation(binding["operation"], pointer + "/operation", reset=True)
        if "target_entity" in binding and (not isinstance(binding["target_entity"], str) or not binding["target_entity"]):
            fail(pointer + "/target_entity", "expected exact nonempty public metadata text")
        if type(binding["required"]) is not bool:
            fail(pointer + "/required", "expected bool")
        if type(binding["max_public_calls"]) is not int or binding["max_public_calls"] < 0:
            fail(pointer + "/max_public_calls", "expected a nonnegative integer, not bool")
        if not isinstance(binding["invalidated_by"], list):
            fail(pointer + "/invalidated_by", "expected an explicit list of public operation names")
        for index, name in enumerate(binding["invalidated_by"]):
            operation(name, pointer + "/invalidated_by/" + str(index))
    return declarations


def context_binding_reference():
    """Mechanical format and transport description shared with authoring."""
    return dict(fields=list(CONTEXT_BINDING_FIELDS), optional_fields=["target_entity"],
        role="ASCII identifier, 1-64 characters", operation="Exact complete authorized public catalog name or initial_observation",
        required="strict bool", max_public_calls="nonnegative integer, not bool; includes anchor public invocation",
        invalidated_by="explicit public operation list, checked against the complete authorized catalog",
        statuses=list(CONTEXT_BINDING_STATUSES),
        selection="Nearest strictly earlier returned public capture from the same execution; no fallback to older values. Unknown legacy order is unavailable.",
        public_bindings=dict(status="one declared status", context="decoded public context when available, otherwise null",
            public_call_gap="public calls after bound completion through anchor completion, or null when unknown",
            invalidating_operations="actual public invalidating operation names", order_kind="public_return/reset or null", order_seq="completion sequence/reset 0 or null"),
        input_delivery="Host derives explicit for bindings; target must not declare input_delivery. Online scope.call(alias, inputs=...) supplies real public fields; no automatic history collection.")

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


def schema_contract(schema):
    """Complete local JSON Schema, shared by inputs and output branches."""
    if not isinstance(schema, dict):
        raise ValueError("contract requires a JSON Schema object")
    def local(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ("$ref", "$dynamicRef") and (not isinstance(item, str) or not item.startswith("#")):
                    raise ValueError("schema references must be local; no network/file reads")
                local(item)
        elif isinstance(value, list):
            for item in value:
                local(item)
    local(schema)
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise ValueError("invalid JSON Schema: " + exc.message) from exc
    return schema


def validate_input(value, schema):
    schema_contract(schema)
    failure = next(Draft202012Validator(schema).iter_errors(canonical_value(value)), None)
    if failure is not None:
        raise ValueError("input_contract_error: /" + "/".join(map(str, failure.absolute_path)) + ": " + failure.message)


def io_contract(target):
    schema_contract(target.get("input_schema"))
    output_contract(target.get("output_schema"))
    for key in ("input_description", "output_description"):
        if not isinstance(target.get(key), str) or not target[key].strip():
            raise ValueError(key + " must explain fields, units/frame, missing/null/empty/negative semantics")
    handling = target.get("output_handling")
    if not isinstance(handling, dict) or set(handling) != {"normal", "rejection"}:
        raise ValueError("output_handling requires normal and rejection branch consumption rules")
    for branch, schema in target["output_schema"].items():
        if schema is None:
            if handling[branch] is not None:
                raise ValueError("undeclared output branch must have null handling: " + branch)
        elif not isinstance(handling[branch], str) or not handling[branch].strip():
            raise ValueError("declare how A4 consumes output branch: " + branch)
    result = {k: target[k] for k in IO_FIELDS}
    if "input_delivery" in target:
        if target["input_delivery"] not in ("explicit", "context_preparer"):
            raise ValueError("/input_delivery: expected explicit or context_preparer")
        result["input_delivery"] = target["input_delivery"]
    return result


def output_contract(value):
    if not isinstance(value, dict) or set(value) != {"normal", "rejection"}:
        raise ValueError("output_schema requires normal and rejection (schema or null)")
    if not isinstance(value["normal"], dict) or value["rejection"] is not None and not isinstance(value["rejection"], dict):
        raise ValueError("output branches must be JSON Schema objects")
    for schema in value.values():
        if schema is not None:
            schema_contract(schema)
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
    if value["evaluation_status"] not in CLASSIFICATIONS or not isinstance(value["reason"], str):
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


def candidate_summary(rows, case_plan, scoring):
    """A common quality denominator. Errors cannot become missing/zero scores."""
    try:
        from scoring_core import aggregate_exact, quantize, threshold_met
    except ImportError:
        from .scoring_core import aggregate_exact, quantize, threshold_met
    expected = {r["case_id"]: r["evaluation_status"] for r in case_plan}
    complete = len(expected) == len(case_plan) and len(rows) == len(expected) and {r["case_id"] for r in rows} == set(expected)
    counts = Counter(expected.values())
    quality = [r for r in rows if expected.get(r["case_id"]) == "quality"]
    rejection = [r for r in rows if expected.get(r["case_id"]) == "expected_rejection"]
    eligible = complete and bool(counts["quality"]) and all(
        not r.get("error_domain") and r.get("hard_contract_ok") is True for r in rows)
    eligible = eligible and all(r.get("evaluation_status") == "scored" for r in quality)
    eligible = eligible and all(r.get("rejection_ok") is True for r in rejection)
    exact = aggregate_exact(quality) if eligible else None
    met = threshold_met(exact, scoring["ready_threshold"]) if eligible else None
    from fractions import Fraction
    seeds = defaultdict(Counter)
    for r in case_plan:
        seeds[str(r["seed"])][r["evaluation_status"]] += 1
    return dict(eligible=eligible, score_exact=str(exact) if eligible else None,
        score_q=quantize(exact) if eligible else None, score_threshold_met=met,
        ready_threshold=scoring["ready_threshold"],
        score_gap_exact=str(exact - Fraction(str(scoring["ready_threshold"]))) if eligible else None,
        evidence_complete=not counts["unscorable"],
        quality_count=counts["quality"], expected_rejection_count=counts["expected_rejection"],
        unscorable_count=counts["unscorable"], case_count=len(expected), seed_coverage=dict(seeds),
        rejection_correct_rate=sum(r.get("rejection_ok") is True for r in rejection) / len(rejection) if rejection else None,
        hard_contract_pass_rate=sum(r.get("hard_contract_ok") is True for r in rows) / len(expected) if expected else None,
        ready=bool(eligible and not counts["unscorable"] and met))


def metric_statistics(rows, case_plan, metrics):
    quality = {c["case_id"] for c in case_plan if c["evaluation_status"] == "quality"}
    scored = [r for r in rows if r["case_id"] in quality and r.get("evaluation_status") == "scored"]
    result = {}
    for metric in metrics:
        if "quality" not in metric["scopes"]:
            continue
        name = metric["name"]
        values = [r["measurements"][name] for r in scored if r.get("measurements",{}).get(name) is not None]
        mean=float(sum(Fraction(str(v)) for v in values)/len(values)) if values else None
        if mean is not None and not math.isfinite(mean):
            raise ValueError("non-finite display metric mean: "+name)
        result[name] = dict(denominator=len(scored), present_n=len(values), missing_n=len(scored)-len(values),
            minimum=min(values) if values else None, maximum=max(values) if values else None,
            mean=mean, scope="complete formal scored-quality cases")
    return result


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


def metric_contract(metrics):
    """Numeric quality measurements and separate effect gates; no expression language."""
    if not isinstance(metrics, list):
        raise ValueError("critic.json requires an explicit metrics list")
    names = set()
    for m in metrics:
        if not isinstance(m, dict):
            raise ValueError("metric must be an object")
        for key in METRIC_TEXT_FIELDS:
            if not isinstance(m.get(key), str) or not m[key].strip():
                raise ValueError("metric requires " + key)
        if m["name"] in names:
            raise ValueError("duplicate metric name: " + m["name"])
        names.add(m["name"])
        if m.get("role") not in METRIC_ROLES or m.get("missing") not in METRIC_MISSING:
            raise ValueError("metric role or missing policy invalid")
        if not isinstance(m.get("scopes"), list) or not m["scopes"] or set(m["scopes"]) - set(METRIC_SCOPES):
            raise ValueError("metric scopes must explicitly select quality/output_quality/execution_effect")
        if "output_pointer" in m and (not isinstance(m["output_pointer"], str) or not m["output_pointer"].startswith("/")):
            raise ValueError("output_pointer must be a JSON pointer")
        if m["role"] == "gate":
            if m.get("operator") not in GATE_OPERATORS or type(m.get("threshold")) not in (int, float) or not math.isfinite(m["threshold"]):
                raise ValueError("gate requires ge/le/eq and a finite literal threshold")
        if m["role"] == "gate" and "quality" in m["scopes"]:
            raise ValueError("quality gates are unsupported; express functional quality in score")
    return metrics


def validate_metrics(result, metrics, *, scope="quality", output=None):
    """Validate quality measurements; online pass cannot contradict an effect gate."""
    metric_contract(metrics)
    measurements = result.get("measurements", {})
    accepted = scope != "quality" and result.get("status") == "pass"
    for m in metrics:
        if scope not in m["scopes"]:
            continue
        value = measurements.get(m["name"])
        missing = value is None
        if not missing and (type(value) not in (int, float) or not math.isfinite(value)):
            raise ValueError("metric must be finite numeric: " + m["name"])
        if "output_pointer" in m:
            current = canonical_value(output)
            try:
                for field in m["output_pointer"][1:].split("/"):
                    field = field.replace("~1", "/").replace("~0", "~")
                    current = current[int(field)] if isinstance(current, list) else current[field]
            except (KeyError, IndexError, TypeError, ValueError):
                missing = True
            else:
                if current != value:
                    raise ValueError("metric contradicts output field: " + m["name"])
        if missing:
            if m["missing"] == "error" or m["role"] == "gate" and accepted:
                raise ValueError("missing declared metric/output field: " + m["name"])
            continue
        passed = m["role"] != "gate" or {"ge":value >= m.get("threshold", 0), "le":value <= m.get("threshold", 0), "eq":value == m.get("threshold", 0)}[m["operator"]]
        if accepted and not passed:
            raise ValueError("effect pass contradicts necessary gate: " + m["name"])
    return result



class SelfTestError(ValueError):
    reason_code = "self_test_expectation_invalid"
    error_domain = "self_test"

    def __init__(self, message, *, pointer="", expected=None, actual=None):
        super().__init__(message)
        self.location = dict(json_pointer=pointer, expected=expected, actual=actual)


def effect_operation(value, *, pointer="", synthetic=False):
    """Validate business fields only; Host retains formal identity and time metadata."""
    required = ('name', 'inputs', 'output', 'status')
    if not isinstance(value, dict):
        raise SelfTestError('effect operation must be an object', pointer=pointer)
    if 'observation' in value:
        raise SelfTestError('operation returns use output, not public-context observation', pointer=pointer+'/observation')
    for key in required:
        if key not in value:
            raise SelfTestError('required operation field: '+key, pointer=pointer+'/'+key)
    if synthetic and set(value) - set(required):
        key = sorted(set(value) - set(required))[0]
        raise SelfTestError('synthetic operations contain business fields only; identity/order are Host-owned', pointer=pointer+'/'+key)
    if not isinstance(value['name'], str) or not value['name']:
        raise SelfTestError('operation name must be nonempty text', pointer=pointer+'/name')
    if not isinstance(value['inputs'], dict):
        raise SelfTestError('operation inputs must be an object', pointer=pointer+'/inputs')
    if value['status'] not in ('returned', 'raised', 'interrupted'):
        raise SelfTestError('operation status must be returned/raised/interrupted; business failure belongs in output', pointer=pointer+'/status')
    return value


def self_test_samples(value, case_refs, checker_ids):
    """The only current sample format: a JSON list of at most five examples."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_SELF_TEST_CASES:
        raise SelfTestError("self_test_cases.json requires 1–5 examples")
    for index, sample in enumerate(value):
        pointer = "/" + str(index)
        if not isinstance(sample, dict) or set(sample) - {"case_ref", "case", "output", "references", "expected", "effects", "atol", "rtol"}:
            raise SelfTestError("sample fields: case_ref OR case, output, optional references/expected/effects/atol/rtol", pointer=pointer)
        if ("case_ref" in sample) == ("case" in sample) or "output" not in sample:
            raise SelfTestError("provide output and exactly one case_ref or case", pointer=pointer)
        if "case_ref" in sample and sample["case_ref"] not in case_refs:
            raise SelfTestError("case_ref is not in the prepared preview", pointer=pointer+"/case_ref")
        if "case" in sample and (not isinstance(sample["case"], dict) or set(sample["case"]) != {"inputs", "context"}):
            raise SelfTestError("synthetic case contains inputs and context", pointer=pointer+"/case")
        if "case_ref" in sample and "references" in sample:
            raise SelfTestError("prepared references come from Host; use a synthetic case for independent references", pointer=pointer+"/references")
        for key in ("references", "expected", "effects"):
            if key in sample and not isinstance(sample[key], dict):
                raise SelfTestError(key+" must be an object", pointer=pointer+"/"+key)
        if set(sample.get("effects", {})) - set(checker_ids):
            raise SelfTestError("effects keys must be declared checker names", pointer=pointer+"/effects")
        for name, event in sample.get("effects", {}).items():
            if not isinstance(event, dict) or set(event) - {"reached", "operations", "references", "subjects", "expected"}:
                raise SelfTestError("effect example fields: reached, operations, references, subjects, expected", pointer=pointer+"/effects/"+name)
            if "reached" in event and type(event["reached"]) is not bool:
                raise SelfTestError("reached must be a boolean", pointer=pointer+"/effects/"+name+"/reached")
            event_pointer = pointer+'/effects/'+name.replace('~','~0').replace('/','~1')
            if 'operations' in event:
                if not isinstance(event['operations'], list):
                    raise SelfTestError('operations must be a list', pointer=event_pointer+'/operations')
                for operation_index, operation in enumerate(event['operations']):
                    effect_operation(operation, pointer=event_pointer+'/operations/'+str(operation_index), synthetic=True)
        if 'case' in sample:
            for field in ('inputs', 'context'):
                if not isinstance(sample['case'][field], dict):
                    raise SelfTestError('case.'+field+' must be an object', pointer=pointer+'/case/'+field)
        for key, default in (("atol", 1e-6), ("rtol", 1e-6)):
            tolerance = sample.get(key, default)
            if type(tolerance) not in (int, float) or not math.isfinite(tolerance) or tolerance < 0:
                raise SelfTestError(key+" must be finite and nonnegative", pointer=pointer+"/"+key)
    return value


def check_expectation(expected, result, *, atol=1e-6, rtol=1e-6):
    """Check only explicitly supplied independent expectations, with numeric tolerance."""
    if not isinstance(expected, dict) or set(expected) - {"evaluation_status", "status", "score_min", "score_max", "measurements"}:
        raise SelfTestError("expected fields: evaluation_status, status, score_min, score_max, measurements")
    for key in ("evaluation_status", "status"):
        if key in expected and expected[key] != result.get(key):
            raise SelfTestError(key+" differs from the independent expectation", pointer="/expected/"+key, expected=expected[key], actual=result.get(key))
    for key, passed in (("score_min", lambda a,b:a >= b), ("score_max", lambda a,b:a <= b)):
        if key not in expected:
            continue
        bound = expected[key]
        if type(bound) not in (int,float) or not math.isfinite(bound) or bound < 0:
            raise SelfTestError(key+" must be finite and nonnegative")
        actual = result.get("score")
        if actual is None or not passed(actual, bound) and not math.isclose(actual, bound, abs_tol=atol, rel_tol=rtol):
            raise SelfTestError(key+" violated", pointer="/expected/"+key, expected=bound, actual=actual)
    measures = expected.get("measurements", {})
    if not isinstance(measures, dict):
        raise SelfTestError("expected.measurements must be an object")
    for name, answer in measures.items():
        actual = result.get("measurements", {}).get(name)
        numeric = type(answer) in (int,float)
        matches = (type(actual) in (int,float) and math.isfinite(answer) and math.isfinite(actual)
                   and math.isclose(actual, answer, abs_tol=atol, rel_tol=rtol)) if numeric else type(actual) is type(answer) and actual == answer
        if not matches:
            raise SelfTestError("measurement differs: "+name, pointer="/expected/measurements/"+name, expected=answer, actual=actual)


def authoring_preflight(directory, names):
    """Collect independent syntax/entry errors; semantic parsers run only afterwards."""
    import json
    from pathlib import Path
    if __package__:
        from .delivery import python_entries
    else:
        from ours_delivery import python_entries
    entries={'prepare_inputs.py':('prepare_inputs',),'critic.py':('classify_case','evaluate','check_effect')}
    errors=[]
    for name in names:
        try:
            path=Path(directory)/name
            if path.is_symlink() or not path.is_file():raise ValueError('required regular file missing or indirect')
            text=path.read_text()
            if name.endswith('.json'):json.loads(text)
            elif name in entries:python_entries(text,entries[name])
        except (OSError,ValueError,SyntaxError) as exc:
            errors.append(dict(file=name,error_type=type(exc).__name__,message=str(exc),line=getattr(exc,'lineno',None),column=getattr(exc,'offset',None)))
    if errors:
        error=ValueError('Independent authoring checks failed: '+json.dumps(errors,ensure_ascii=False))
        error.details=dict(errors=errors,not_run=['dependent semantic validation','preparation/evaluation'])
        error.reason_code='authoring_static_invalid'
        error.error_domain='preparer' if any(e['file'] in ('target.json','prepare_inputs.py') for e in errors) else 'critic'
        raise error
