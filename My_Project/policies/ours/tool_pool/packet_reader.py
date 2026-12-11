"""Batch reader over Host-published facts; no RPC, scoring or path discovery.

Inspect available_sections and role-specific native packet_read examples.
CLI: python inputs/packet_reader.py --sections objective
python inputs/packet_reader.py --tools alias_a alias_b
python inputs/packet_reader.py --source incumbent --functions Class.method helper
python inputs/packet_reader.py --cases case_01 case_02 --view summary
Large results use --offset with complete JSON-pointer records. --full exports
selected L2 only for records. Select --record-assets explicitly for L3; --view full
returns the selected asset as text or a verified file, without expanding other assets.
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
                            json_pointer="/fields" if scope=="sections" else "/"+scope, requested=requested, available=sorted(available)[:12], available_count=len(available),
                            available_complete=len(available)<=12, record=record)
        super().__init__(json.dumps(self.details, ensure_ascii=False))


def project_fields(value, fields, scope, record=None):
    if fields is None:
        return value
    if not isinstance(value, dict) or set(fields) - value.keys():
        raise ProjectionError(scope, fields, value.keys() if isinstance(value, dict) else (), record)
    return {key:value[key] for key in fields}


if __package__:
    from .record_content import readable as data_value, readable_codec, contains_binary, lossless_text, L3_TEXT_MAX_BYTES
else:
    from record_content import readable as data_value, readable_codec, contains_binary, lossless_text, L3_TEXT_MAX_BYTES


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
    def __init__(self, inputs_root, *, capability=None, cancel_event=None, export_cache=None):
        root=Path(inputs_root).absolute()
        if root.is_symlink():raise ValueError("indirect inputs root")
        self.inputs_root=root.resolve()
        self.capability=capability or {}
        self.native=capability is not None
        self.cancel_event=cancel_event
        self.export_cache=export_cache
        self._sources={}
        self._loaded_records={}
        self._issued=None

    def packet(self):
        if self._issued is None:
            self._issued=json.loads((self.inputs_root / "task_packet.json").read_text())
        return self._issued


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
        if role == "A2":
            issued = json.loads(self.authorized_path("problem.json").read_text())
            if problem_id not in (None, issued["id"]):
                raise ValueError("case does not belong to this issued problem")
            self.current_preparation()
            return load_prepared_case(issued["id"], case_id, critic_json, inputs_root=self.inputs_root,
                include_reference_diagnostics=include_reference_diagnostics, make_critic_api=not self.native)
        if role != "A3":
            raise ValueError("this role has no case access")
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
            if issued["role"]!="A2":raise ValueError("stage_status requires A2")
            if not self.native:raise ValueError("stage_status requires native Host receipt access")
            from .trusted_checks import stage_status
            status=stage_status(self.capability,problem_id)
            facts["stage_status"]=dict(value=status,source="Host current bindings",scope=issued["stage"],
                version=hashlib.sha256(dumps(status).encode()).hexdigest())
        if self.capability.get("role") in ("A1","A2") and "context_catalog" in names:
            index=self.context_index()
            facts["context_catalog"]=dict(value=index.catalog(entries=True),source="authorized public context index",version=index.digest)

        if "prepared" in names:
            if issued["role"] != "A2":
                raise ValueError("prepared section requires A2")
            problem_id = json.loads(self.authorized_path("problem.json").read_text())["id"]
            self.current_preparation()
            name = "prepared/" + problem_id + "/bundle.json"
            if not (self.inputs_root/name).exists():
                facts["prepared"]=dict(value=dict(status="not_prepared",problem_id=problem_id),source="Host preparation",version=None)
            else:
                value = json.loads(self.authorized_path(name).read_text())
                first = ("version", "summary", "preview", "preparation_contract", "target", "input_schemas")
                value = {k:value[k] for k in (*first, *value) if k in value}
                facts["prepared"] = dict(value=value, source="inputs/"+name, version=value["version"], scope=issued["stage"])
        available=set(facts)
        if issued["role"]=="A2" and any((self.inputs_root/"prepared"/p/"bundle.json").is_file() for p in ("p01","p02","p03")):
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
                content_type=row.get("content_type","application/json")
                if content_type=="text/markdown":
                    value=data.decode("utf-8")
                elif content_type=="application/json":
                    value=json.loads(data)
                else:
                    raise ValueError("unsupported registered section content_type: "+str(content_type))
                row=dict(row,value=value)
            if fields:
                value = row["value"]
                if not isinstance(value, dict) or set(fields) - value.keys():
                    raise ProjectionError("sections",fields,value.keys() if isinstance(value,dict) else (),name)
                row = dict(row, value={k:value[k] for k in fields})
            result[name] = row
        return result


    def record_manifest(self):
        binding = self.packet().get("record_binding")
        if not binding:
            raise ValueError("this stage has no execution record packet")
        manifest_bytes = self.authorized_path(binding["root"] + "manifest.json").read_bytes()
        if binding.get("manifest_sha256") and hashlib.sha256(manifest_bytes).hexdigest()!=binding["manifest_sha256"]:
            raise ValueError("record packet manifest changed")
        manifest = json.loads(manifest_bytes)
        if any(manifest[k] != binding[k] for k in ("packet_id", "snapshot_id", "scope", "records", "files")):
            raise ValueError("record packet does not match issued stage binding")
        prefix = "global:" if binding["scope"] == "global" else "direction:" + binding["scope"].split("/")[1] + ":"
        return binding,manifest,prefix

    def record_file(self, binding, file):
        if file not in self._loaded_records:
            path = self.authorized_path(binding["root"] + file)
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != binding["files"][file]:
                raise ValueError("record content changed")
            self._sources[str(path)] = binding["files"][file]
            self._loaded_records[file] = json.loads(raw)
        return self._loaded_records[file]

    def record_value(self, name, binding, manifest, prefix):
        if not name.startswith(prefix):
            raise ValueError("record ID belongs to another packet scope")
        local = name[len(prefix):]
        if local == "statistics":
            return self.record_file(binding,"statistics.json")
        if local.startswith("tool:"):
            version = local[len("tool:"):]
            refs = manifest.get("tools",{}).get(version,[])
            details = self.record_file(binding,"statistics.json")
            return dict(statistics=details["tool_statistics"].get(version),
                fragments=[dict(record_id=ref, **self.record_value(ref,binding,manifest,prefix)) for ref in refs],
                selection_matches=refs, coverage=dict(scope=manifest["scope"], matched_fragments=len(refs),
                    description="Frozen selected records only; zero matches does not establish absence from history."))
        parts = local.split(":")
        if len(parts) not in (1,2) or parts[0] not in binding["records"]:
            raise ValueError("record ID is not registered in this packet")
        short = parts[0]
        body = self.record_file(binding,binding["records"][short]["file"])
        if len(parts)==1:
            return body
        matches = [f for f in body["fragments"] if f["fragment_id"]==parts[1]]
        if len(matches)!=1:
            raise ValueError("fragment ID is not registered in this trace")
        return dict(execution=body["execution"], fragment=matches[0])

    def pointer(self, value, pointer, record):
        if pointer == "":
            return value
        if not pointer.startswith("/"):
            raise ValueError("record_fields requires exact JSON Pointers")
        node = value
        traversed=[]
        for raw in pointer[1:].split("/"):
            import re
            if re.search(r"~(?![01])",raw):
                raise ValueError("invalid JSON Pointer escape")
            key = raw.replace("~1","/").replace("~0","~")
            if isinstance(node,dict) and key in node:
                node = node[key]
            elif isinstance(node,list) and key.isdigit() and str(int(key))==key and int(key)<len(node):
                node = node[int(key)]
            else:
                available = list(node) if isinstance(node,dict) else [str(i) for i in range(len(node))] if isinstance(node,list) else []
                error=ProjectionError("record_fields",[pointer],available,record)
                parent="/"+"/".join(traversed) if traversed else ""
                error.details.update(parent_pointer=parent,parent_query=dict(records=[record],record_fields=[parent]))
                error.args=(json.dumps(error.details,ensure_ascii=False),)
                raise error
            traversed.append(raw)
        return node

    def read_records(self, names, fields=None):
        self._loaded_records = {}
        binding,manifest,prefix = self.record_manifest()
        result,occurrences = {},[]
        def escape(text):return text.replace("~","~0").replace("/","~1")
        def tokens(pointer):return [p.replace("~1","/").replace("~0","~") for p in pointer[1:].split("/")] if pointer else []
        for name in dict.fromkeys(names):
            value=self.record_value(name,binding,manifest,prefix)
            origins=[]
            if "fragment" in value:
                origins=[("/fragment",name)]
            elif name[len(prefix):].startswith("tool:"):
                origins=[(f"/fragments/{i}/fragment",item["record_id"]) for i,item in enumerate(value["fragments"])]
            elif "execution" in value and "fragments" in value:
                origins=[(f"/fragments/{i}",name+":"+f["fragment_id"]) for i,f in enumerate(value["fragments"])]
            projections=[(p,self.pointer(value,p,name),f"/fields/{i}/value") for i,p in enumerate(fields)] if fields else [("",value,"")]
            displayed=dict(fields=[dict(pointer=p,value=v) for p,v,_ in projections],
                           projection_complete=True,record_complete=fields==[""]) if fields else value
            result[name]=dict(packet_id=binding["packet_id"],snapshot_id=binding["snapshot_id"],root=binding["root"],value=displayed)
            for pointer,_,destination in projections:
                for origin,fragment_id in origins:
                    if pointer==origin or origin.startswith(pointer+"/") or pointer=="":
                        relative=destination+origin[len(pointer):]
                        fragment_field=""
                    elif pointer.startswith(origin+"/"):
                        relative=destination
                        fragment_field=pointer[len(origin):]
                    else:
                        continue
                    target="/execution_records/"+escape(name)+"/value"+relative
                    occurrences.append((fragment_field.count("/"),target,name,tokens(relative),fragment_id,fragment_field))
        def replace(value,path,replacement):
            if not path:
                return replacement
            key=path[0]
            if isinstance(value,list):
                copied=list(value);index=int(key);copied[index]=replace(value[index],path[1:],replacement)
            else:
                copied=dict(value);copied[key]=replace(value[key],path[1:],replacement)
            return copied
        # Parent subtrees are authoritative before their children, irrespective of
        # selector shape or request order. Only requested fragment data is merged.
        covered={}
        for _,target,name,path,fragment_id,field in sorted(occurrences):
            matches=[(parent,ref) for parent,ref in covered.get(fragment_id,[]) if field==parent or field.startswith(parent+"/") or parent==""]
            if matches:
                parent,ref=max(matches,key=lambda pair:len(pair[0]))
                result[name]["value"]=replace(result[name]["value"],path,dict(selection_ref=ref+field[len(parent):]))
            else:
                covered.setdefault(fragment_id,[]).append((field,target))
        return result

    def read_record_assets(self, names, full=False):
        binding,manifest,prefix = self.record_manifest()
        result = {}
        for name in dict.fromkeys(names):
            if not name.startswith(prefix) or name not in manifest.get("assets",{}):
                raise ValueError("asset ID is not registered in this packet scope")
            entry = manifest["assets"][name]
            description = dict(entry,asset_id=name,file=binding["root"]+entry["file"],
                full_query=dict(record_assets=[name],view="full"),value_inlined=False)
            if not full:
                result[name] = dict(description,delivery="description",original_displayed=False)
                continue
            path = self.authorized_path(binding["root"]+entry["file"])
            value = None
            text = entry["type"] not in ("bytes","image","pointcloud") and entry["encoding"] in ("public_codec_json","json","text") and entry["encoded_nbytes"]<=L3_TEXT_MAX_BYTES
            if text:
                raw = path.read_bytes()
                digest=hashlib.sha256(raw).hexdigest()
            else:
                with path.open("rb") as stream:
                    digest=hashlib.file_digest(stream,"sha256").hexdigest()
            if digest!=entry["sha256"]:
                raise ValueError("record asset content changed")
            self._sources[str(path)] = entry["sha256"]
            if text:
                original=json.loads(raw) if entry["encoding"]!="text" else raw.decode()
                text=not contains_binary(original) and lossless_text(original)
                if text:
                    value=readable_codec(original)
                    text=len(dumps(value).encode())<=L3_TEXT_MAX_BYTES
            result[name] = dict(description,delivery="text" if text else "file",original_complete=True,
                **(dict(value=value,value_inlined=True,text_value_complete=True) if text else dict(original_displayed=False,
                    delivery_note="Original verified file; text projection is unsupported or exceeds the text limit.")))
        return result


    def read_tools(self, aliases):
        registry = self.packet()["tool_definitions"]
        result = {}
        for alias in aliases:
            if alias not in registry:
                error = ProjectionError('tools', [alias], registry, 'exact catalog alias required; version hashes are not aliases')
                error.details['query_shape'] = dict(tools=[next(iter(registry))]) if registry else dict(sections=['tools'])
                raise error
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


    def immutable_query_key(self, query):
        if self.export_cache is None or not query or any(query.get(k) for k in ("sections","tools","source","cases","materials")):
            return None
        if not (query.get("records") or query.get("record_assets")):
            return None
        issued = self.packet()
        return hashlib.sha256(dumps(dict(source_version=issued["source_version"],binding=issued.get("record_binding"),
            query={k:v for k,v in query.items() if k not in ("offset","version")})).encode()).hexdigest()

    def cached_response(self, query):
        key = self.immutable_query_key(query)
        if not key or not query.get("offset") or key not in self.export_cache:
            return None
        entry = self.export_cache[key]
        if query.get("version") != entry["metadata"]["export_version"]:
            raise ValueError("requested page belongs to a different export version")
        self.record_manifest()
        for file,sha in entry["sources"].items():
            path=self.authorized_path(file)
            with path.open("rb") as stream:
                if hashlib.file_digest(stream,"sha256").hexdigest()!=sha:
                    raise ValueError("record source changed during pagination")
        for name in ("export","blocks"):
            path=self.inputs_root.parent/entry[name+"_file"]
            if path.is_symlink() or not path.resolve().is_relative_to(self.inputs_root.parent/"outputs/reads"):
                raise ValueError("indirect record export")
            with path.open("rb") as stream:
                if hashlib.file_digest(stream,"sha256").hexdigest()!=entry[name+"_sha256"]:
                    raise ValueError("export content identity changed")
        def block(i):
            offset,length=entry["positions"][i]
            with (self.inputs_root.parent/entry["blocks_file"]).open("rb") as stream:
                stream.seek(offset)
                return json.loads(stream.read(length))
        return self.response_page(entry["metadata"],block,len(entry["positions"]),query.get("offset",0),query)

    def response_page(self, metadata, block, total, offset, query):
        if type(offset) is not int or not 0<=offset<total:
            raise ValueError("page offset out of bounds")
        base=json.loads(dumps({k:v for k,v in (query or {}).items() if k not in ("offset","version")}))
        def page(selected,cursor):
            more=cursor<total
            result=dict(metadata,offset=offset,total_blocks=total,complete=not more,next_offset=cursor if more else None,
                returned_blocks=len(selected),remaining_blocks=total-cursor,records=selected,displayed_complete=not more)
            if query is not None:
                result["next_query"]=dict(base,offset=cursor,version=metadata["export_version"]) if more else None
            if "export_file" in metadata:
                result.update(remaining_records=[block(i)["pointer"] for i in range(cursor,min(total,cursor+12))],
                    remaining_records_complete=total-cursor<=12,
                    continuation="Use next_query unchanged; version identifies this export." if more else None)
            return result
        selected=[];cursor=offset
        while cursor<total:
            proposed=selected+[block(cursor)]
            if len(dumps(proposed))>=15000 or len(dumps(page(proposed,cursor+1)))>INLINE_CHARS:
                break
            selected=proposed;cursor+=1
        if not selected:
            raise ValueError("query metadata leaves no room for a result block; select a smaller explicit batch")
        return page(selected,cursor)

    def response(self, value, *, offset=0, expected_version=None, query=None):
        raw=dumps(value)
        selector={k:v for k,v in (query or {}).items() if k not in ("offset","version") and not (k=="view" and v=="summary" or k=="full" and v is False)}
        version=hashlib.sha256((dumps(selector)+"\n"+raw if query is not None else raw).encode()).hexdigest()
        if expected_version is not None and expected_version!=version:
            raise ValueError("requested page belongs to a different export version")
        guide_sections={k:v for k,v in value.get('sections',{}).items() if v.get('content_type')=='text/markdown' and isinstance(v.get('value'),str)}
        if guide_sections:
            other=dict(value,sections={k:v for k,v in value['sections'].items() if k not in guide_sections})
            blocks=list(fragments(other)) if any(other.values()) else []
            for name,row in guide_sections.items():
                pointer='/sections/'+name.replace('~','~0').replace('/','~1')
                block=dict(pointer=pointer,document=name,content_type='text/markdown',text=row['value'],document_complete=True)
                if len(dumps(block))<15000:blocks.append(block)
                else:
                    for fragment in fragments(row['value'],pointer+'/value'):
                        blocks.append(dict(fragment,document=name,content_type='text/markdown',document_complete=False))
        else:blocks=list(fragments(value))
        for row in blocks:
            parts=row["pointer"].split("/")
            if len(parts)>2 and parts[1] in ("execution_records","record_assets"):
                row["record_id"]=parts[2].replace("~1","/").replace("~0","~")
                row["source_version"]=self.packet()["source_version"]
        requested=dict(execution_records=list(value.get("execution_records",{})),record_assets=list(value.get("record_assets",{})),
            sections=list(value.get("sections",{})),tools=list(value.get("tools",{})),cases=[c["id"] for c in value.get("cases",[])])
        requested={k:n if len(n)<=12 else dict(count=len(n),names=n[:12],names_complete=False) for k,n in requested.items()}
        requested["source"]=value.get("source",{}).get("id")
        metadata=dict(source_version=self.packet()["source_version"],export_version=version,requested=requested)
        key=self.immutable_query_key(query)
        if len(raw)>15000 or key:
            if __package__:
                from .storage import publish_bytes
            else:
                from ours_storage import publish_bytes
            directory=self.inputs_root.parent/"outputs/reads"
            if directory.resolve()!=directory:
                raise ValueError("indirect export directory")
            directory.mkdir(parents=True,exist_ok=True)
            destination=directory/("packet_"+version+".json")
            export=json.dumps(value,ensure_ascii=False,allow_nan=False,indent=2).encode()
            def publish_export(path,data):
                sha=hashlib.sha256(data).hexdigest()
                if path.is_symlink():
                    raise ValueError("export content identity changed")
                if path.exists():
                    with path.open("rb") as stream:
                        if hashlib.file_digest(stream,"sha256").hexdigest()!=sha:
                            raise ValueError("export content identity changed")
                else:
                    publish_bytes(path,data)
                return sha
            export_sha=publish_export(destination,export)
            metadata.update(export_file=str(destination.relative_to(self.inputs_root.parent)),exported_complete=True)
            if key:
                pieces=[dumps(b).encode()+b"\n" for b in blocks]
                positions=[];position=0
                for piece in pieces:
                    positions.append((position,len(piece)));position+=len(piece)
                block_bytes=b"".join(pieces)
                block_file=directory/("blocks_"+version+".jsonl")
                blocks_sha=publish_export(block_file,block_bytes)
                self.export_cache[key]=dict(metadata=metadata,positions=positions,
                    export_file=metadata["export_file"],export_sha256=export_sha,
                    blocks_file=str(block_file.relative_to(self.inputs_root.parent)),blocks_sha256=blocks_sha,
                    sources={"inputs/"+str(Path(p).relative_to(self.inputs_root)):sha for p,sha in self._sources.items()})
        return self.response_page(metadata,lambda i:blocks[i],len(blocks),offset,query)


    def source(self, source_id, functions=None):
        if functions:
            if source_id in self.packet().get("source_groups", {}):
                raise ValueError("function filters require an exact source-group file member")
            return dict(id=source_id,functions=self.read_functions(source_id,functions))
        issued=self.packet(); registry=issued["sources"]
        if source_id not in registry:raise ValueError("source ID not registered; registered="+",".join(sorted(registry)))
        selected=issued.get("source_groups",{}).get(source_id) or ((issued.get("program_source_ids") or [source_id]) if source_id=="incumbent" else [source_id])
        files={}
        for key in selected:
            entry=registry[key];data=self.authorized_path(entry["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest()!=entry["sha256"]:raise ValueError("registered source changed")
            files[key]=dict(entry,source=data.decode())
        return dict(id=source_id,kind="complete_registered_source",files=files)

    def current_preparation(self):
        if self.native:
            from .preparation import problem_capability, verify_prepared_request
            cfg = problem_capability(self.capability, self.inputs_root.parent)
            return verify_prepared_request(cfg, self.inputs_root.parent / "outputs/submission")[1]
        if self.packet()["role"] == "A2":
            if __package__:
                from .case_data import prepared_bundle
            else:
                from case_data import prepared_bundle
            return prepared_bundle(self.inputs_root)
        return None

    def context_index(self):
        if not self.native or self.capability.get("role") not in ("A1","A2"):raise ValueError("materials requires an issued public source capability")
        from .context_index import ContextIndex
        index=ContextIndex(self.capability["source_index"])
        if index.digest!=self.capability["source_identity"]:raise RuntimeError("issued source index changed")
        return index

    def materials(self, selection, full=False, fields=None, inventory=False):
        index=self.context_index();rows=index.select(selection);items=[];evidence_by_execution={}
        for row in rows:
            if self.cancel_event is not None and self.cancel_event.is_set():raise InterruptedError("packet_read cancelled")
            item=index.public_entry(row)
            from policies.ours.runtime import restore_public
            try:
                from policies.ours.tool_pool.ours_public_api import public_context
                context=public_context(restore_public(index.load(row,source=False)["context"]))
            except (ValueError, TypeError, KeyError, OSError) as exc:
                raise ValueError("public context decode failed for entry " + row["entry_id"]) from exc
            item["available_fields"] = sorted(context)
            context=project_fields(context, fields, "materials", row["entry_id"])
            item["context" if full else "structure_preview"]=compact(context,full=full)
            item["full_query"]=dict(materials=dict(entry_ids=[row["entry_id"]]),view="full")
            if fields is not None:item["full_query"]["material_fields"]=fields
            if inventory:
                from .facts import SealedEvidence, reference_inventory
                if row["execution_id"] not in evidence_by_execution:
                    evidence_by_execution[row["execution_id"]] = SealedEvidence(index.verify_execution(row["execution_id"]))
                item["reference_inventory"] = reference_inventory(evidence_by_execution[row["execution_id"]], row["capture_id"])
                item["full_query"]["reference_inventory"] = True
            items.append(item)
        return dict(source_identity=index.digest,matched_contexts=len(rows),selection=selection,entries=items,scope="complete selection within issued index; diagnostic only")

    def query(self, arguments):
        self._issued=None
        self._sources={}
        self._loaded_records={}
        if self.capability and self.capability.get("role") != self.packet()["role"]:
            raise ValueError("reader role differs from issued packet")
        allowed={"record_fields","record_assets","records","sections","fields","tools","source","functions","cases","case_fields","view","full","offset","version"}
        if self.capability.get("role") in ("A1","A2"):allowed|={"materials","material_fields"}
        if self.packet()["role"]=="A2":allowed|={"include_reference_diagnostics"}
        if self.capability.get("role")=="A2":allowed|={"reference_inventory"}
        if not isinstance(arguments,dict) or set(arguments)-allowed:raise ValueError("unsupported packet_read fields")
        if not any(arguments.get(k) for k in ("record_assets","records","sections","tools","source","cases","materials")):raise ValueError("packet_read needs an actual query")
        for k in ("record_assets","record_fields","records","sections","fields","tools","functions","cases","case_fields","material_fields"):
            if k in arguments and k in ("case_fields","material_fields") and (not isinstance(arguments[k],list) or not arguments[k] or any(not isinstance(v,str) or not v for v in arguments[k])):
                raise ProjectionError(k,arguments[k],(),"requires a nonempty string list")
            if k in arguments and (not isinstance(arguments[k],list) or not arguments[k] or any(not isinstance(v,str) or not v and k!="record_fields" for v in arguments[k])):raise ValueError(k+" must be a nonempty string list")
        for k in ("full","include_reference_diagnostics","reference_inventory"):
            if k in arguments and type(arguments[k]) is not bool:raise ValueError(k+" must be boolean")
        for k in ("source","version"):
            if k in arguments and not isinstance(arguments[k],str):raise ValueError(k+" must be a string")
        if arguments.get("view","summary") not in ("summary","full"):raise ValueError("unknown reader view")
        if arguments.get("functions") and not arguments.get("source"):raise ValueError("functions requires source")
        if arguments.get("fields") and not arguments.get("sections"):raise ProjectionError("fields", arguments["fields"], (), "requires sections; fields are first-level section keys, not JSON Pointers")
        for projection, selection in (("case_fields", "cases"), ("material_fields", "materials")):
            if projection in arguments and not arguments.get(selection):
                raise ProjectionError(projection, arguments[projection], (), "requires " + selection)
        if arguments.get("include_reference_diagnostics") and not arguments.get("cases"):raise ValueError("reference diagnostics requires cases")
        if "reference_inventory" in arguments and not arguments.get("materials"):raise ValueError("reference_inventory requires materials")
        if arguments.get("cases") and self.packet()["role"] not in ("A2","A3"):raise ValueError("case access is not authorized")
        if arguments.get("record_fields") and not arguments.get("records"):
            raise ProjectionError("record_fields", arguments["record_fields"], (), "requires registered records; pointers are relative to each record")
        resumed = self.cached_response(arguments)
        if resumed is not None:
            return resumed
        full=arguments.get("full",False) or arguments.get("view")=="full"
        result=dict(sections=self.read_sections(arguments.get("sections",[]),arguments.get("fields")),tools=self.read_tools(arguments.get("tools",[])),cases=[])
        if arguments.get("records"):result["execution_records"]=self.read_records(arguments["records"],arguments.get("record_fields"))
        if arguments.get("record_assets"):result["record_assets"]=self.read_record_assets(arguments["record_assets"],full)
        if arguments.get("source"):result["source"]=self.source(arguments["source"],arguments.get("functions"))
        if "materials" in arguments:result["materials"]=self.materials(arguments["materials"],full,arguments.get("material_fields"),arguments.get("reference_inventory",False))
        shared_metadata, shared_inputs, input_bindings = {}, {}, {}
        for name in arguments.get("cases",[]):
            loaded=self.read_case(name,include_reference_diagnostics=arguments.get("include_reference_diagnostics",False))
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
            for key in ("case_fields","include_reference_diagnostics"):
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
    parser.add_argument("--record-fields", nargs="+")
    parser.add_argument("--record-assets", nargs="+")
    parser.add_argument("--records", nargs="+", default=[])
    parser.add_argument("--sections", nargs="+", default=[])
    parser.add_argument("--fields", nargs="+")
    parser.add_argument("--tools", nargs="+", default=[])
    parser.add_argument("--source")
    parser.add_argument("--functions", nargs="+", default=[])
    parser.add_argument("--cases", nargs="+", default=[])
    parser.add_argument("--case-fields", nargs="+")
    parser.add_argument("--include-reference-diagnostics", action="store_true", default=None)
    parser.add_argument("--view", choices=["summary", "full"], default="summary")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--version")
    args = parser.parse_args()
    query={k:v for k,v in vars(args).items() if v is not None and v != []}
    print(dumps(Reader(INPUTS).query(query)))


if __name__ == "__main__":
    main()
