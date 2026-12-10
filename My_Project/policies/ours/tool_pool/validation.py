"""Shared hard contracts and evaluation states. No task-specific quality rules.

output_schema.normal/rejection are JSON Schema 2020-12 schemas over canonical
public values. Arrays retain dtype/shape/items, tuples retain their identity.
The same normalization is used after transport in smoke and formal evaluation.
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
GATE_PROBES = ("satisfied", "boundary", "failed", "missing")
FIXTURE_ROLES = ("better", "worse", "boundary", "example")
MAX_FIXTURES = 64
ANSWER_SOURCES = ("analytic_literal", "trusted_operator", "independent_reference")
FIXTURE_EXPECTATIONS = {"output": ("ready", "score_min", "score_max", "measurements", "contract_error"),
                        "event": ("status", "measurements"), "classification": ("evaluation_status",)}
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
        hard_contract_pass_rate=sum(r.get("hard_contract_ok") is True for r in rows) / len(expected) if expected else None,
        evaluable_cases_ready=evaluable_ready, all_fixed_cases_verified=evaluable_ready and not counts["unscorable"],
        ready=evaluable_ready and not counts["unscorable"])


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
    """Small numeric gates, with literal thresholds. No expression language."""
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
    return metrics


def validate_metrics(result, metrics, *, scope="quality", output=None):
    """A reported READY/pass cannot contradict any applicable necessary gate."""
    metric_contract(metrics)
    measurements = result.get("measurements", {})
    accepted = result.get("ready") is True if scope == "quality" else result.get("status") == "pass"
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
            raise ValueError("READY/effect contradicts necessary gate: " + m["name"])
    return result


class FixtureError(ValueError):
    def __init__(self, message, fixture=None, *, pointer="", expected=None, actual=None):
        super().__init__(message)
        fixture = fixture or {}
        self.location = dict(fixture_id=fixture.get("id"), line=fixture.get("_line"),
                             json_pointer=pointer, expected=expected, actual=actual)


def fixture_expectation(f, kind, metrics=None):
    def fail(message, pointer, expected=None, actual=None):
        raise FixtureError(message, f, pointer=pointer, expected=expected, actual=actual)
    expected = f.get("expected")
    allowed = set(FIXTURE_EXPECTATIONS[kind])
    if not isinstance(expected, dict) or not expected or set(expected) - allowed:
        fail("fixture expectation invalid for " + kind, "/expected", sorted(allowed), expected)
    for k, v in expected.items():
        valid = (type(v) is bool if k in ("ready", "contract_error") else v in EFFECT_STATUSES if k == "status" else
                 v in CLASSIFICATIONS if k == "evaluation_status" else
                 isinstance(v, dict) if k == "measurements" else type(v) in (int,float) and math.isfinite(v) and v >= 0)
        if not valid:
            fail("fixture expectation type/enum invalid", "/expected/" + k, "boolean" if k == "ready" else "valid " + k, v)
    if expected.get("score_min", 0) > expected.get("score_max", float("inf")):
        fail("fixture score interval is reversed", "/expected/score_max")
    if type(f.get("atol", 1e-9)) not in (int,float) or not math.isfinite(f.get("atol", 1e-9)) or f.get("atol", 1e-9) < 0:
        fail("fixture tolerance must be finite nonnegative", "/atol")
    for name, value in expected.get("measurements", {}).items():
        if (metrics is not None and name not in metrics) or type(value) not in (int,float) or not math.isfinite(value):
            fail("independent measurement requires declared metric and finite answer", "/expected/measurements/"+name, sorted(metrics or {}), value)
    source = f.get("answer_source")
    if (not isinstance(source, dict) or source.get("kind") not in ANSWER_SOURCES
            or not isinstance(source.get("explanation"), str) or not source["explanation"].strip()):
        fail("record independent answer derivation; independent=true is not evidence", "/answer_source", "kind and explanation", source)
    return expected


class StaticValidationErrors(ValueError):
    def __init__(self, errors):
        self.errors=errors
        super().__init__(str(len(errors))+" independent static validation error(s)")


def critic_static_diagnostics(directory, profiles, direction, case_refs, *, fixtures_path=None, public_operations=None):
    """Preflight; all error.file values are relative to the problem directory."""
    import json
    import os
    from pathlib import Path
    if __package__:
        from .delivery import normalize_critic
        from .storage import load_json
    else:
        from ours_delivery import normalize_critic
        from ours_storage import load_json
    directory=Path(directory);parsed={};errors=[]
    def attempt(file, operation, pointer="", expected="valid syntax and declared format"):
        try:return operation()
        except (ValueError,TypeError,KeyError,SyntaxError,OSError) as exc:
            errors.append(dict(kind="static_preflight",file=file,error_type=type(exc).__name__,
                message=str(exc),json_pointer=getattr(exc,"location",{}).get("json_pointer",pointer),line=getattr(exc,"lineno",None),expected=expected,actual=str(exc),
                **{k:v for k,v in getattr(exc,"location",{}).items() if k not in ("line","json_pointer")}))
    for name in ("target.json","critic.json"):
        before=len(errors)
        value=attempt(name,lambda name=name:load_json(directory/name))
        if isinstance(value,dict):parsed[name]=value
        elif len(errors)==before:errors.append(dict(kind="static_preflight",file=name,json_pointer="",message="JSON file must contain an object",expected="object",actual=type(value).__name__))
    if "target.json" in parsed:
        target=parsed["target.json"]
        for field in TARGET_REQUIRED_FIELDS:
            if field not in target:
                errors.append(dict(kind="static_preflight",file="target.json",json_pointer="/"+field,message="missing required target field",expected="required field",actual="missing"))
        target_valid=all(field in target for field in IO_FIELDS) and attempt("target.json",lambda:io_contract(target)) is not None
        if "input_delivery" in target:
            errors.append(dict(kind="static_preflight",file="target.json",json_pointer="/input_delivery",message="input_delivery is Host-derived; do not declare it in target"))
        if "context_bindings" in target:
            attempt("target.json",lambda:context_binding_contract(target["context_bindings"],public_operations))
        if "objective" in target and (not isinstance(target["objective"],str) or not target["objective"].strip() or target.get("defer")):
            errors.append(dict(kind="static_preflight",file="target.json",json_pointer="/objective",message="A2 requires an evaluable objective"))
        if "context_operations" in target and (not isinstance(target["context_operations"],list) or not target["context_operations"] or any(not isinstance(op,str) or not op.strip() for op in target["context_operations"])):
            errors.append(dict(kind="static_preflight",file="target.json",json_pointer="/context_operations",message="requires nonempty recorded operation names"))
    config=None
    if "critic.json" in parsed:
        config=attempt("critic.json",lambda:normalize_critic(parsed["critic.json"],profiles,direction,public_operations=public_operations))
    for name, entries in (("prepare_inputs.py",["prepare_inputs"]),("critic.py",["classify_case","evaluate","check_effect"])):
        tree=attempt(name,lambda name=name:ast.parse((directory/name).read_text(),filename=name))
        if tree is None:continue
        functions={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
        for entry in entries:
            if entry not in functions:
                errors.append(dict(kind="static_preflight",file=name,json_pointer="/"+entry,message="missing synchronous entry: "+entry));continue
            fn=functions[entry];parameters=[];args=fn.args
            positional=[*args.posonlyargs,*args.args];first_default=len(positional)-len(args.defaults)
            for index,arg in enumerate(positional):
                parameters.append(inspect.Parameter(arg.arg,inspect.Parameter.POSITIONAL_ONLY if index<len(args.posonlyargs) else inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    default=None if index>=first_default else inspect.Parameter.empty))
            if args.vararg:parameters.append(inspect.Parameter(args.vararg.arg,inspect.Parameter.VAR_POSITIONAL))
            for arg,default in zip(args.kwonlyargs,args.kw_defaults):
                parameters.append(inspect.Parameter(arg.arg,inspect.Parameter.KEYWORD_ONLY,default=None if default is not None else inspect.Parameter.empty))
            if args.kwarg:parameters.append(inspect.Parameter(args.kwarg.arg,inspect.Parameter.VAR_KEYWORD))
            attempt(name,lambda:inspect.Signature(parameters).bind(*[None for _ in CRITIC_SIGNATURES[entry]]),"/"+entry,
                    expected=entry+"("+",".join(CRITIC_SIGNATURES[entry])+")")
    fixtures=[]
    selected = Path(fixtures_path) if fixtures_path is not None else directory/"critic_fixtures.jsonl"
    fixture_file = os.path.relpath(selected, directory)
    raw=attempt(fixture_file,lambda:selected.read_text())
    parse_errors=len(errors)
    if raw is not None:
        for line,text in enumerate(raw.splitlines(),1):
            if not text.strip():continue
            before=len(errors);value=attempt(fixture_file,lambda text=text:json.loads(text))
            if len(errors)>before:errors[-1]["line"]=line;continue
            if not isinstance(value,dict):
                errors.append(dict(kind="static_preflight",file=fixture_file,line=line,json_pointer="",message="fixture must be an object"));continue
            fixtures.append(dict(value,_line=line))
    if config is not None and "target.json" in parsed and target_valid and raw is not None:
        try:fixture_preflight(fixtures,parsed["target.json"],config,case_refs,collect_errors=True,_partial=len(errors)!=parse_errors)
        except StaticValidationErrors as exc:errors.extend(dict(e,file=fixture_file) for e in exc.errors)
        except (ValueError,KeyError,TypeError) as exc:
            errors.append(dict(kind="fixture_preflight",file=fixture_file,message=str(exc),error_type=type(exc).__name__,reason_code=getattr(exc,"reason_code","fixture_expectation_invalid"),error_domain=getattr(exc,"error_domain","critic"),**getattr(exc,"location",{})))
    return errors


def fixture_preflight(samples, target, config, case_refs, *, collect_errors=False, _partial=False):
    """All fixture structure is checked before the first isolated worker."""
    if (not samples and not _partial) or len(samples) > MAX_FIXTURES or any(not isinstance(f, dict) for f in samples):
        raise FixtureError("provide 1–"+str(MAX_FIXTURES)+" fixture objects")
    ids, pairs = set(), defaultdict(list)
    metrics = {m["name"]:m for m in metric_contract(config["metrics"])}
    checks = {c["checker_id"]:c for c in config["effect_checkers"]}
    def check_record(f):
        def fail(message, pointer, expected=None, actual=None):
            raise FixtureError(message, f, pointer=pointer, expected=expected, actual=actual)
        if not isinstance(f.get("id"), str) or not f["id"] or f["id"] in ids:
            fail("fixture id must be unique nonempty text", "/id", "unique text", f.get("id"))
        ids.add(f["id"])
        kind = "output" if "output" in f else "event" if "event" in f else "classification"
        if "calibration_roles" in f:
            roles = f["calibration_roles"]
            if (not isinstance(roles,list) or not roles or any(not isinstance(r,str) for r in roles)
                    or len(roles) != len(set(roles)) or set(roles) - {"current_method","functional_failure","functional_success"}
                    or {"functional_failure","functional_success"} <= set(roles)):
                fail("invalid unique functional calibration roles", "/calibration_roles")
            if kind != "output" or f.get("expected", {}).get("contract_error") is True:
                fail("calibration requires a normal legal output", "/calibration_roles")
            try:
                branch = validate_output(f["output"], target["output_schema"])
            except ValueError:
                fail("calibration cannot use rejection or illegal outputs", "/output")
            if branch != "normal":
                fail("calibration cannot use rejection or illegal outputs", "/output")
            for tag, ready in (("functional_failure",False),("functional_success",True)):
                if tag in roles and (type(f.get("expected",{}).get("ready")) is not bool or f["expected"]["ready"] is not ready):
                    fail("functional calibration requires the independent READY answer", "/expected/ready")
        if "prepare_from_context" in f:
            if kind != "classification" or type(f["prepare_from_context"]) is not bool:
                fail("prepare_from_context is a classification-only boolean", "/prepare_from_context")
        if "event" in f and "output" in f:
            fail("fixture selects one record type", "", "output or event", "both")
        expected = fixture_expectation(f, kind, metrics)
        if kind != "event":
            if ("case_ref" in f) == ("case" in f):
                fail("fixture requires exactly one case_ref or synthetic case", "/case_ref", "one case source", f.get("case_ref"))
            if "case_ref" in f and f["case_ref"] not in case_refs:
                fail("fixture case is not registered", "/case_ref", sorted(case_refs), f["case_ref"])
            if "case" in f:
                case = restore_public(f["case"])
                if not isinstance(case, dict) or set(case) != {"inputs", "context"}:
                    fail("synthetic case contains inputs/context", "/case", ["inputs", "context"], case)
                if f.get("prepare_from_context") and not isinstance(case["context"], dict):
                    fail("preparation fixture context must be an object", "/case/context")
                validate_input(case["inputs"], target["input_schema"])
        else:
            event = restore_public(f["event"])
            if not isinstance(event, dict) or not {"checker_id","goal_kind","public_context","subjects","checkpoint"} <= event.keys():
                fail("event requires checker_id, goal_kind, public_context, subjects, checkpoint", "/event")
            if event["checker_id"] not in checks:
                fail("event checker is not declared", "/event/checker_id", sorted(checks), event["checker_id"])
            checker = checks[event["checker_id"]]
            checkpoint = event["checkpoint"]
            if (event["goal_kind"] != checker["goal_kind"] or not isinstance(checkpoint,dict)
                    or type(checkpoint.get("reached")) is not bool or checkpoint.get("event") != checker["checkpoint"]
                    or not isinstance(event["public_context"],dict) or not isinstance(event["subjects"],list)
                    or any(not isinstance(s,dict) or not {"inputs","output","subject_role"}<=s.keys() for s in event["subjects"])):
                fail("event kind/checkpoint/subjects binding invalid", "/event")
            for name in ("ref", "operation_invocation_id"):
                item = checkpoint.get(name)
                if item is not None and (not isinstance(item,str) or not item.strip()):
                    fail("checkpoint identity must be null or nonempty text", "/event/checkpoint/"+name)
            seq = checkpoint.get("seq")
            if seq is not None and (type(seq) is not int or seq <= 0):
                fail("checkpoint seq must be null or positive integer", "/event/checkpoint/seq")
            operations = checkpoint.get("operations", [])
            if not isinstance(operations,list) or any(not isinstance(op,dict) for op in operations):
                fail("checkpoint operations must be dictionaries", "/event/checkpoint/operations")
            for index, op in enumerate(operations):
                if "started_seq" in op or "finished_seq" in op:
                    start, end = op.get("started_seq"), op.get("finished_seq")
                    if (type(start) is not int or type(end) is not int or not 0 < start < end
                            or seq is not None and end > seq):
                        fail("operation boundaries must be positive, ordered and no later than checkpoint seq",
                             "/event/checkpoint/operations/"+str(index))
            if "case_ref" in f and f["case_ref"] not in case_refs:
                fail("event case_ref is not registered", "/case_ref", sorted(case_refs), f["case_ref"])
            if expected.get("status") is None:
                fail("event requires independent status", "/expected/status", ["pass","fail","unknown"])
        if "case_ref" not in f:
            refs = restore_public(f.get("references", {}))
            required_refs = {r["id"]:r for r in config.get("references", [])}
            wanted = set(checks[event["checker_id"]]["reference_ids"]) if kind == "event" else set(required_refs)
            if not isinstance(refs,dict) or wanted - refs.keys() or refs.keys() - required_refs.keys():
                fail("fixture reference names differ from declared binding", "/references", sorted(wanted))
            for name, ref in refs.items():
                spec = required_refs[name]
                if (not isinstance(ref,dict) or type(ref.get("available")) is not bool
                        or any(ref.get(k) != spec[k] for k in ("semantic","frame","unit"))):
                    fail("fixture reference metadata invalid", "/references/" + name)
        probes = f.get("gate_cases", {})
        if not isinstance(probes,dict) or any(name not in metrics or metrics[name]["role"] != "gate" or value not in GATE_PROBES for name,value in probes.items()):
            fail("gate_cases must identify declared gates and probe categories", "/gate_cases")
        if kind == "output":
            if expected.get("contract_error") is True:
                if f.get("role") != "example" or set(expected) != {"contract_error"}:
                    fail("hard-negative fixture must be example with only contract_error:true", "/expected")
                try:
                    validate_output(f["output"], target["output_schema"])
                except ValueError:
                    pass
                else:
                    fail("expected hard-negative output actually satisfies contract", "/output")
            else:
                validate_output(f["output"], target["output_schema"])
            if f.get("role") not in FIXTURE_ROLES:
                fail("output fixture role invalid", "/role", ["better","worse","boundary","example"], f.get("role"))
            if f["role"] in ("better", "worse"):
                if not isinstance(f.get("pair_id"), str) or not f["pair_id"]:
                    fail("better/worse requires pair_id", "/pair_id", "nonempty text")
                pairs[f["pair_id"]].append(f)
            if f["role"] == "boundary" and "ready" not in expected:
                fail("boundary requires independent READY", "/expected/ready", "boolean")
    errors=[]
    for f in samples:
        try:
            check_record(f)
        except (ValueError,KeyError,TypeError) as exc:
            if not collect_errors:raise
            errors.append(dict(kind="fixture_preflight",error_type=type(exc).__name__,message=str(exc),
                reason_code=getattr(exc,"reason_code","fixture_expectation_invalid"), error_domain=getattr(exc,"error_domain","critic"),
                **getattr(exc,"location",dict(fixture_id=f.get("id"),line=f.get("_line"),json_pointer=""))))
    if errors:raise StaticValidationErrors(errors)
    if _partial:return pairs  # A malformed line prevents complete-set coverage checks only.
    preparation = {f["expected"].get("evaluation_status") for f in samples
                   if f.get("prepare_from_context") is True and "case" in f
                   and "output" not in f and "event" not in f}
    required = {"quality"}
    if target["output_schema"].get("rejection") is not None:
        required.add("expected_rejection")
    if not required <= preparation:
        raise FixtureError("independent synthetic prepare_from_context classification coverage missing: "
                           + ", ".join(sorted(required - preparation)), pointer="/prepare_from_context")
    if not pairs or not any(f.get("role") == "boundary" for f in samples):
        raise FixtureError("same-case better/worse pairs and boundary fixtures required")
    for name, rows in pairs.items():
        if {r["role"] for r in rows} != {"better", "worse"}:
            raise FixtureError("pair requires better and worse: " + name, rows[0], pointer="/pair_id")
        def binding(f):
            return canonical_value({k:f.get(k) for k in ("case_ref", "case", "references")})
        if any(binding(r) != binding(rows[0]) for r in rows) or len({repr(canonical_value(r["output"])) for r in rows}) != len(rows):
            raise FixtureError("paired outputs must differ on the SAME input/context/references/parameters", rows[0], pointer="/pair_id")
    if not any(any(r["role"] == "worse" and "functional_failure" in r.get("calibration_roles", []) for r in rows)
            and any(r["role"] == "better" and "functional_success" in r.get("calibration_roles", []) for r in rows)
            for rows in pairs.values()):
        error = FixtureError("functional_calibration_missing: provide a same-case normal functional failure/success pair", pointer="/calibration_roles")
        error.reason_code = "functional_calibration_missing"
        error.error_domain = "critic"
        raise error
    for name, m in metrics.items():
        if m["role"] == "gate":
            covered = {f.get("gate_cases", {}).get(name) for f in samples}
            if not set(GATE_PROBES) <= covered:
                raise FixtureError("gate requires satisfied/boundary/failed/missing independent fixtures: " + name)
    return pairs


def validate_gate_probes(fixture, result, metrics):
    """Verify actual boundary/negative coverage, not just self-reported labels."""
    for name, kind in fixture.get("gate_cases", {}).items():
        m = next(m for m in metrics if m["name"] == name)
        value = result.get("measurements", {}).get(name)
        def fail(message):
            raise FixtureError(message, fixture,
                pointer="/gate_cases/"+name.replace("~","~0").replace("/","~1"), expected=kind, actual=value)
        if fixture["expected"].get("contract_error") is True:
            # Static preflight already proved the missing/wrong output fails.
            if kind not in ("missing", "failed"):
                fail("hard-negative fixture cannot prove a passing boundary")
            continue
        if kind == "missing":
            if value is not None or result.get("ready") is True or result.get("status") == "pass":
                fail("missing gate probe must lack the metric and cannot accept: " + name)
        elif value is None:
            fail("gate probe lacks measured value: " + name)
        elif kind == "boundary" and value != m["threshold"]:
            fail("boundary probe is not on declared threshold: " + name)
        elif kind in ("satisfied", "failed"):
            passed = {"ge":value>=m["threshold"], "le":value<=m["threshold"], "eq":value==m["threshold"]}[m["operator"]]
            if passed != (kind == "satisfied"):
                fail("gate probe category contradicts measurement: " + name)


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
            reason = "; " + str(result["reason"]) if result.get("reason") else ""
            raise FixtureError(f"fixture {key} differs from independent answer: expected {expected[key]!r}, actual {result.get(key)!r}" + reason,
                fixture, pointer="/expected/" + key, expected=expected[key], actual=result.get(key))
    for key, op in (("score_min", lambda a,b:a >= b), ("score_max", lambda a,b:a <= b)):
        if key in expected and not op(result["score"], expected[key]):
            raise FixtureError("fixture " + key + " violated", fixture, pointer="/expected/"+key,
                               expected=expected[key], actual=result["score"])
    for key, answer in expected.get("measurements", {}).items():
        actual = result["measurements"][key]
        if type(actual) not in (int, float) or not math.isfinite(actual) or not math.isclose(actual, answer, rel_tol=0, abs_tol=fixture.get("atol", 1e-9)):
            raise FixtureError("fixture measurement differs: " + key, fixture,
                pointer="/expected/measurements/"+key.replace("~","~0").replace("/","~1"), expected=answer, actual=actual)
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
