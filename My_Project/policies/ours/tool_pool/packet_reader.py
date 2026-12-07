"""Batch reader over Host-published facts; no RPC, scoring or path discovery.

Inspect available_sections and role-specific native packet_read examples.
CLI: python inputs/packet_reader.py --sections objective
python inputs/packet_reader.py --tools alias_a alias_b
python inputs/packet_reader.py --source incumbent --functions Class.method helper
python inputs/packet_reader.py --cases case_01 case_02 --view summary
Large results use --offset with complete JSON-pointer records. --full exports
original values; exported_complete and complete distinguish export from display.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path

INPUTS = Path(__file__).resolve().parent
INLINE_CHARS = 20000


class ProjectionError(ValueError):
    def __init__(self, scope, requested, available, record=None):
        self.details = dict(code="invalid_field_projection", scope=scope,
                            requested=requested, available=sorted(available), record=record)
        super().__init__(json.dumps(self.details, ensure_ascii=False))


def project_fields(value, fields, scope, record=None):
    if fields is None:
        return value
    if not isinstance(value, dict) or set(fields) - value.keys():
        raise ProjectionError(scope, fields, value.keys() if isinstance(value, dict) else (), record)
    return {key:value[key] for key in fields}


def data_value(value):
    """Readable original data; unlike hard contracts, observations may contain NaN."""
    import numpy as np
    if __package__:
        from ..runtime import encode
    else:
        from public_codec import encode
    if isinstance(value, np.ndarray):
        items = value.astype(str).tolist() if value.dtype.kind in "Mm" else value.tolist()
        return dict(__ours_array__=True, dtype=str(value.dtype), shape=list(value.shape), items=data_value(items))
    if isinstance(value, complex):
        return {"__ours_complex__":[data_value(value.real),data_value(value.imag)]}
    if isinstance(value, dict):
        return {k:data_value(v) for k,v in value.items()}
    if isinstance(value, tuple):
        return {"__ours_tuple__":[data_value(v) for v in value]}
    if isinstance(value, list):
        return [data_value(v) for v in value]
    return encode(value)


def compact(value, *, full=False):
    """Only data previews, never schema/contract descriptions."""
    if full:
        return data_value(value)
    import numpy as np
    if isinstance(value, np.ndarray):
        result = dict(type="ndarray", dtype=str(value.dtype), shape=list(value.shape),
                      sample=data_value(value.flat[:6])["items"])
        if value.dtype.kind in "biufc":
            finite = value[np.isfinite(value)]
            result["finite_count"] = int(finite.size)
            if value.dtype.kind == "f":
                result.update(nan_count=int(np.isnan(value).sum()),
                              positive_infinity_count=int(np.isposinf(value).sum()),
                              negative_infinity_count=int(np.isneginf(value).sum()))
            if value.dtype.kind == "c":
                result.update(magnitude_minimum=float(np.abs(finite).min()) if finite.size else None,
                              magnitude_maximum=float(np.abs(finite).max()) if finite.size else None)
            else:
                result.update(minimum=finite.min().item() if finite.size else None,
                              maximum=finite.max().item() if finite.size else None)
        return result
    if isinstance(value, dict):
        return {k:compact(v) for k,v in value.items()}
    if isinstance(value, tuple) and len(value) <= 8:
        return {"__ours_tuple__": [compact(v) for v in value]}
    if isinstance(value, (tuple, list)):
        if len(value) <= 8:
            return [compact(v) for v in value]
        return dict(type=type(value).__name__, length=len(value), sample=[compact(v) for v in value[:4]], preview=True)
    return data_value(value)


def dumps(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def fragments(value, pointer=""):
    """Lossless structural blocks; schema lists/enums retain every element."""
    record = dict(pointer=pointer, value=value)
    if len(dumps(record)) <= 12000:
        yield record
    elif isinstance(value, dict):
        yield dict(pointer=pointer, container="object", length=len(value))
        for key, child in value.items():
            escaped = str(key).replace("~", "~0").replace("/", "~1")
            yield from fragments(child, pointer + "/" + escaped)
    elif isinstance(value, list):
        yield dict(pointer=pointer, container="array", length=len(value))
        batch, start, size = [], 0, 0
        for index, child in enumerate(value):
            length = len(dumps(child)) + 1
            if batch and size + length > 8000:
                yield dict(pointer=pointer, array_offset=start, items=batch)
                batch, size = [], 0
            if length > 8000:
                yield from fragments(child, pointer + "/" + str(index))
            else:
                if not batch:
                    start = index
                batch.append(child);size += length
        if batch:
            yield dict(pointer=pointer, array_offset=start, items=batch)
    elif isinstance(value, str):
        # A single huge string (e.g. encoded array) has explicit offsets; each
        # part is valid JSON and cannot be mistaken for an entire field.
        for offset in range(0, len(value), 2000):
            yield dict(pointer=pointer, string_offset=offset, string_length=len(value), value_part=value[offset:offset+2000])
    else:
        raise ValueError("single unsupported oversized record")


class Reader:
    def __init__(self, inputs_root, *, capability=None, cancel_event=None):
        root=Path(inputs_root).absolute()
        if root.is_symlink():raise ValueError("indirect inputs root")
        self.inputs_root=root.resolve()
        self.capability=capability or {}
        self.native=capability is not None
        self.cancel_event=cancel_event

    def packet(self):
        return json.loads((self.inputs_root / "task_packet.json").read_text())


    def authorized_path(self, name):
        relative = Path(name)
        if relative.parts[:1] == ("inputs",):
            relative = Path(*relative.parts[1:])
        result = self.inputs_root / relative
        if relative.is_absolute() or ".." in relative.parts or any(p.is_symlink() for p in (result,*result.parents) if p.is_relative_to(self.inputs_root)) or not result.resolve().is_relative_to(self.inputs_root.resolve()):
            raise ValueError("unregistered workspace input path")
        return result


    def read_case(self, case_id, *, problem_id=None, critic_json=None, include_reference_diagnostics=False):
        if __package__:
            from .case_data import load_case, load_prepared_case
        else:
            from case_data import load_case, load_prepared_case
        role = self.packet()["role"]
        if problem_id is not None:
            if role != "A12":
                raise ValueError("only A12 can select a prepared problem")
            return load_prepared_case(problem_id, case_id, critic_json, inputs_root=self.inputs_root,
                include_reference_diagnostics=include_reference_diagnostics or not self.native, make_critic_api=not self.native)
        if role != "A3":
            raise ValueError("only A3 has a frozen case index; A12 needs problem_id")
        rows = json.loads(self.authorized_path("stage_context.json").read_text()).get("cases", [])
        entries = [r for r in rows if case_id in (r["case_id"], r["case_ref"])]
        if len(entries) != 1:
            raise ValueError("case ID is not registered in this stage")
        return load_case(entries[0]["file"],inputs_root=self.inputs_root)


    def display_diagnostics(self, value):
        result = dict(value)
        if "assets" in result:
            result["assets"] = {name:str(Path(path).resolve().relative_to(self.inputs_root.parent.resolve()))
                                for name,path in result["assets"].items()}
        return result


    def read_sections(self, names, fields=None, problem_id=None):
        issued = self.packet()
        facts = dict(issued["facts"])
        if "stage_status" in names:
            if issued["role"]!="A12":raise ValueError("stage_status requires A12")
            if not self.native:raise ValueError("stage_status requires native Host receipt access")
            from .trusted_checks import stage_status
            status=stage_status(self.capability,problem_id)
            facts["stage_status"]=dict(value=status,source="Host current bindings",scope=issued["stage"],
                version=hashlib.sha256(dumps(status).encode()).hexdigest())
        if self.capability.get("role")=="A12" and "context_catalog" in names:
            index=self.context_index()
            facts["context_catalog"]=dict(value=index.catalog(entries=True),source="authorized public context index",version=index.digest)

        if "prepared" in names:
            if issued["role"] != "A12" or problem_id not in ("p01", "p02", "p03"):
                raise ValueError("prepared section requires A12 and a declared problem_id")
            name = "prepared/" + problem_id + "/bundle.json"
            if not (self.inputs_root/name).exists():
                facts["prepared"]=dict(value=dict(status="not_prepared",problem_id=problem_id),source="Host preparation",version=None)
            else:
                value = json.loads(self.authorized_path(name).read_text())
                first = ("version", "preview", "preparation_contract", "target", "summary", "input_schemas")
                value = {k:value[k] for k in (*first, *value) if k in value}
                facts["prepared"] = dict(value=value, source="inputs/"+name, version=value["version"], scope=issued["stage"])
        available=set(facts)
        if issued["role"]=="A12" and any((self.inputs_root/"prepared"/p/"bundle.json").is_file() for p in ("p01","p02","p03")):
            available.add("prepared")
        result = {}
        for name in names:
            if name not in facts:
                raise ValueError("unregistered section: " + name + "; available_sections=" + ",".join(sorted(available)))
            row = facts[name]
            if "file_ref" in row:
                ref=row["file_ref"]
                data=self.authorized_path(ref["file"]).read_bytes()
                if hashlib.sha256(data).hexdigest()!=ref["sha256"]:
                    raise ValueError("registered section changed: "+name)
                row=dict(row,value=json.loads(data))
            if fields:
                value = row["value"]
                if not isinstance(value, dict) or set(fields) - value.keys():
                    raise ProjectionError("sections",fields,value.keys() if isinstance(value,dict) else (),name)
                row = dict(row, value={k:value[k] for k in fields})
            result[name] = row
        return result


    def read_records(self, names):
        binding = self.packet().get("record_binding")
        if not binding:
            raise ValueError("this stage has no execution record packet")
        manifest = json.loads(self.authorized_path(binding["root"] + "manifest.json").read_text())
        if any(manifest[k] != binding[k] for k in ("packet_id", "snapshot_id", "scope", "records", "files")):
            raise ValueError("record packet does not match issued stage binding")
        prefix = "global:" if binding["scope"] == "global" else "direction:" + binding["scope"].split("/")[1] + ":"
        result = {}
        loaded = {}
        for name in names:
            if not name.startswith(prefix):
                raise ValueError("record ID belongs to another packet scope")
            parts = name[len(prefix):].split(":")
            if len(parts) not in (1, 2) or parts[0] not in binding["records"]:
                raise ValueError("record ID is not registered in this packet")
            short = parts[0]
            entry = binding["records"][short]
            if short not in loaded:
                raw = self.authorized_path(binding["root"] + entry["file"]).read_bytes()
                if hashlib.sha256(raw).hexdigest() != binding["files"][entry["file"]]:
                    raise ValueError("record content changed")
                loaded[short] = json.loads(raw)
            body = loaded[short]
            if len(parts) == 2:
                matches = [f for f in body["fragments"] if f["fragment_id"] == parts[1]]
                if len(matches) != 1:
                    raise ValueError("fragment ID is not registered in this trace")
                value = dict(execution=body["execution"], fragment=matches[0])
            else:
                value = body
            result[name] = dict(packet_id=binding["packet_id"], snapshot_id=binding["snapshot_id"],
                                root=binding["root"], value=value)
        return result


    def read_tools(self, aliases):
        registry = self.packet()["tool_definitions"]
        result = {}
        for alias in aliases:
            if alias not in registry:
                raise ValueError("tool alias not registered: " + alias + "; registered=" + ",".join(sorted(registry)))
            result[alias] = registry[alias]
        return result


    def read_functions(self, source_id, functions):
        sources = self.packet()["sources"]
        if source_id not in sources:
            raise ValueError("source ID not registered; registered=" + ",".join(sorted(sources)))
        entry = sources[source_id]
        path = self.authorized_path(entry["file"])
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError("registered source changed")
        source = data.decode();lines = source.splitlines(keepends=True)
        symbols = {}
        def visit(nodes, prefix=""):
            for node in nodes:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    name = prefix + node.name
                    symbols.setdefault(name, []).append(node)
                    visit(node.body, name + ".")
        visit(ast.parse(source).body)
        result = {}
        for name in functions:
            if len(symbols.get(name, [])) != 1:
                raise ValueError("qualified symbol must identify one definition: " + name)
            node = symbols[name][0]
            first = min([node.lineno, *[n.lineno for n in node.decorator_list]])
            result[name] = dict(file="inputs/" + str(path.relative_to(self.inputs_root)), first_line=first,
                last_line=node.end_lineno, source="".join(lines[first-1:node.end_lineno]), sha256=entry["sha256"])
        return result


    def response(self, value, *, offset=0, expected_version=None, query=None):
        raw = dumps(value)
        version = hashlib.sha256(raw.encode()).hexdigest()
        if expected_version is not None and expected_version != version:
            raise ValueError("requested page belongs to a different export version")
        blocks = list(fragments(value))
        if type(offset) is not int or offset < 0 or offset >= len(blocks):
            raise ValueError("page offset out of bounds")
        result = dict(source_version=self.packet()["source_version"], export_version=version,
                      offset=offset, total_blocks=len(blocks))
        if len(raw) > 15000:
            directory = self.inputs_root.parent / "outputs/reads"
            if directory.resolve()!=directory:raise ValueError("indirect export directory")
            directory.mkdir(parents=True, exist_ok=True)
            destination = directory / ("packet_" + version + ".json")
            if destination.is_symlink() or (destination.exists() and json.loads(destination.read_text()) != value):
                raise ValueError("export content identity changed")
            if not destination.exists():
                if __package__:
                    from .storage import publish_bytes
                else:
                    from ours_storage import publish_bytes
                publish_bytes(destination, json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2).encode())
            result.update(export_file=str(destination.relative_to(self.inputs_root.parent)), exported_complete=True)
        requested = dict(execution_records=list(value.get("execution_records", {})), sections=list(value.get("sections", {})), tools=list(value.get("tools", {})),
            cases=[c["id"] for c in value.get("cases", [])])
        result["requested"] = {k:names if len(names)<=12 else dict(count=len(names), names=names[:12], names_complete=False) for k,names in requested.items()}
        result["requested"]["source"] = value.get("source", {}).get("id")
        # Keep every selector/projection. source_version identifies the issued
        # packet; only export_version identifies this particular displayed value.
        base_query = json.loads(dumps({k:v for k,v in query.items() if k not in ("offset", "version")})) if query is not None else None

        def page(selected, cursor):
            more = cursor < len(blocks)
            current = dict(result, complete=not more, next_offset=cursor if more else None,
                           returned_blocks=len(selected), remaining_blocks=len(blocks)-cursor, records=selected)
            if base_query is not None:
                current["next_query"] = dict(base_query, offset=cursor, version=version) if more else None
            if "export_file" in result:
                current.update(displayed_complete=not more,
                    remaining_records=[b["pointer"] for b in blocks[cursor:cursor+12]],
                    remaining_records_complete=len(blocks)-cursor<=12,
                    continuation="Use next_query unchanged; its version is export_version, not source_version." if more else None)
            return current

        selected = [];cursor = offset
        while cursor < len(blocks):
            proposed = selected + [blocks[cursor]]
            if len(dumps(proposed)) >= 15000 or len(dumps(page(proposed, cursor+1))) > INLINE_CHARS:
                break
            selected = proposed;cursor += 1
        if not selected:
            raise ValueError("query metadata leaves no room for a result block; select a smaller explicit batch")
        return page(selected, cursor)


    def source(self, source_id, functions=None):
        if functions:
            return dict(id=source_id,functions=self.read_functions(source_id,functions))
        issued=self.packet(); registry=issued["sources"]
        if source_id not in registry:raise ValueError("source ID not registered; registered="+",".join(sorted(registry)))
        selected=(issued.get("program_source_ids") or [source_id]) if source_id=="incumbent" else [source_id]
        files={}
        for key in selected:
            entry=registry[key];data=self.authorized_path(entry["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest()!=entry["sha256"]:raise ValueError("registered source changed")
            files[key]=dict(entry,source=data.decode())
        return dict(id=source_id,kind="complete_registered_source",files=files)

    def context_index(self):
        if not self.native or self.capability.get("role")!="A12":raise ValueError("materials requires A12 source capability")
        from .context_index import ContextIndex
        index=ContextIndex(self.capability["source_index"])
        if index.digest!=self.capability["source_identity"]:raise RuntimeError("issued source index changed")
        return index

    def materials(self, selection, full=False, fields=None):
        index=self.context_index();rows=index.select(selection);items=[]
        for row in rows:
            if self.cancel_event is not None and self.cancel_event.is_set():raise InterruptedError("packet_read cancelled")
            item=index.public_entry(row)
            from policies.ours.runtime import restore_public
            try:
                context=restore_public(index.load(row,source=False)["context"])
            except (ValueError, TypeError, KeyError, OSError) as exc:
                raise ValueError("public context decode failed for entry " + row["entry_id"]) from exc
            item["available_fields"] = sorted(context)
            context=project_fields(context, fields, "materials", row["entry_id"])
            item["context" if full else "structure_preview"]=compact(context,full=full)
            item["full_query"]=dict(materials=dict(entry_ids=[row["entry_id"]]),view="full")
            if fields is not None:item["full_query"]["material_fields"]=fields
            items.append(item)
        return dict(source_identity=index.digest,matched_contexts=len(rows),selection=selection,entries=items,scope="complete selection within issued index; diagnostic only")

    def query(self, arguments):
        allowed={"records","sections","fields","tools","source","functions","cases","case_fields","problem_id","view","full","offset","version"}
        if self.capability.get("role")=="A12":allowed|={"materials","material_fields","include_reference_diagnostics"}
        if not isinstance(arguments,dict) or set(arguments)-allowed:raise ValueError("unsupported packet_read fields")
        if not any(arguments.get(k) for k in ("records","sections","tools","source","cases","materials")):raise ValueError("packet_read needs an actual query")
        for k in ("records","sections","fields","tools","functions","cases","case_fields","material_fields"):
            if k in arguments and k in ("case_fields","material_fields") and (not isinstance(arguments[k],list) or not arguments[k] or any(not isinstance(v,str) or not v for v in arguments[k])):
                raise ProjectionError(k,arguments[k],(),"requires a nonempty string list")
            if k in arguments and (not isinstance(arguments[k],list) or not arguments[k] or any(not isinstance(v,str) or not v for v in arguments[k])):raise ValueError(k+" must be a nonempty string list")
        for k in ("full","include_reference_diagnostics"):
            if k in arguments and type(arguments[k]) is not bool:raise ValueError(k+" must be boolean")
        for k in ("source","problem_id","version"):
            if k in arguments and not isinstance(arguments[k],str):raise ValueError(k+" must be a string")
        if arguments.get("view","summary") not in ("summary","full"):raise ValueError("unknown reader view")
        if arguments.get("functions") and not arguments.get("source"):raise ValueError("functions requires source")
        if arguments.get("fields") and not arguments.get("sections"):raise ValueError("fields filters sections only")
        for projection, selection in (("case_fields", "cases"), ("material_fields", "materials")):
            if projection in arguments and not arguments.get(selection):
                raise ProjectionError(projection, arguments[projection], (), "requires " + selection)
        if arguments.get("include_reference_diagnostics") and not (arguments.get("cases") and arguments.get("problem_id")):raise ValueError("reference diagnostics requires cases and problem_id")
        full=arguments.get("full",False) or arguments.get("view")=="full"
        result=dict(sections=self.read_sections(arguments.get("sections",[]),arguments.get("fields"),arguments.get("problem_id")),tools=self.read_tools(arguments.get("tools",[])),cases=[])
        if arguments.get("records"):result["execution_records"]=self.read_records(arguments["records"])
        if arguments.get("source"):result["source"]=self.source(arguments["source"],arguments.get("functions"))
        if "materials" in arguments:result["materials"]=self.materials(arguments["materials"],full,arguments.get("material_fields"))
        shared_metadata, shared_inputs, input_bindings = {}, {}, {}
        for name in arguments.get("cases",[]):
            loaded=self.read_case(name,problem_id=arguments.get("problem_id"),include_reference_diagnostics=arguments.get("include_reference_diagnostics",False))
            case=project_fields(vars(loaded.case),arguments.get("case_fields"),"cases",name)
            diagnostics=self.display_diagnostics(loaded.diagnostics)
            if len(arguments["cases"])>1:
                common={k:diagnostics[k] for k in ("preparation_version","preparation_contract") if k in diagnostics}
                if common:
                    key=hashlib.sha256(dumps(data_value(common)).encode()).hexdigest()
                    shared_metadata[key]=data_value(common)
                    diagnostics={k:v for k,v in diagnostics.items() if k not in common}
                    diagnostics["shared_metadata_ref"]=key
                if "inputs" in case:
                    # Identity is computed from complete public data, never a preview.
                    if __package__:
                        from ..runtime import encode
                    else:
                        from public_codec import encode
                    raw=json.dumps(encode(case["inputs"]),sort_keys=True,allow_nan=False,separators=(",",":"))
                    key=hashlib.sha256(raw.encode()).hexdigest()
                    input_bindings.setdefault(key,[]).append((len(result["cases"]),case["inputs"]))
            full_query=dict(cases=[name],view="full")
            for key in ("problem_id","case_fields","include_reference_diagnostics"):
                if key in arguments:full_query[key]=arguments[key]
            result["cases"].append(dict(id=name,case=compact(case,full=full),diagnostics=compact(diagnostics,full=full),full_query=full_query))
        for key, entries in input_bindings.items():
            if len(entries)<2:continue
            shared_inputs[key]=compact(entries[0][1],full=full)
            for index,_ in entries:
                result["cases"][index]["case"]["inputs"]=dict(display_ref=key)
        if shared_metadata:result["shared_case_metadata"]=shared_metadata
        if shared_inputs:result["shared_inputs"]=shared_inputs
        return self.response(result,offset=arguments.get("offset",0),expected_version=arguments.get("version"),query=arguments)



def display_diagnostics(value):return Reader(INPUTS).display_diagnostics(value)
def packet():return Reader(INPUTS).packet()
def authorized_path(name):return Reader(INPUTS).authorized_path(name)
def read_case(case_id, *, problem_id=None, critic_json=None):return Reader(INPUTS).read_case(case_id,problem_id=problem_id,critic_json=critic_json)
def read_sections(names, fields=None, problem_id=None):return Reader(INPUTS).read_sections(names,fields,problem_id)
def read_tools(aliases):return Reader(INPUTS).read_tools(aliases)
def read_functions(source_id, functions):return Reader(INPUTS).read_functions(source_id,functions)
def response(value, *, offset=0, expected_version=None):return Reader(INPUTS).response(value,offset=offset,expected_version=expected_version)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", nargs="+", default=[])
    parser.add_argument("--sections", nargs="+", default=[])
    parser.add_argument("--fields", nargs="+")
    parser.add_argument("--tools", nargs="+", default=[])
    parser.add_argument("--source")
    parser.add_argument("--functions", nargs="+", default=[])
    parser.add_argument("--cases", nargs="+", default=[])
    parser.add_argument("--case-fields", nargs="+")
    parser.add_argument("--view", choices=["summary", "full"], default="summary")
    parser.add_argument("--problem-id", choices=["p01", "p02", "p03"])
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--version")
    args = parser.parse_args()
    query={k:v for k,v in vars(args).items() if v is not None and v != []}
    print(dumps(Reader(INPUTS).query(query)))


if __name__ == "__main__":
    main()
