"""Manifest-bound A1-A5 stage replays and production A2 -> A3 continuation.

No robot trials. Each arm executes this entry point with its own deployment Python
and import root. report only reads public actions and numeric usage receipts.
"""
from pathlib import Path
import argparse
from copy import deepcopy
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import traceback

PROJECT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT))


def read(path):
    return json.loads(Path(path).read_text())


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def program_replay_sources(source, sample):
    """Extra frozen state used by production A4 build/A5 transaction callbacks."""
    roles = set(sample['stages']) & {'A4', 'A5'}
    if not roles:
        return set()
    from policies.ours.tool_pool.builder import Builder
    task = source/'ours/tasks'/('task_'+str(sample['task']))
    outer = task/f"outer_{sample['outer']:02d}"
    paths = {outer/name for name in ('deployment_manifest.json','maintenance_receipt.json','C_t.json')}
    for folder in ('artifacts','epochs','evaluations','snapshots','statistics'):
        paths.update((source/'ours/library'/folder).glob('*.json'))
    for role in roles:
        stage = source/sample['stages'][role]
        packet = read(stage/'workspace/inputs/stage_context.json')
        bundle_file = task/'programs'/packet['current_program']['program_id']/'bundle.json'
        bundle = Builder.verify(read(bundle_file))
        paths.update({bundle_file,Path(bundle['code']),*(Path(p) for p in bundle['files'].values())})
    return paths


def source_inputs(m):
    """Hash the actual grant/source closure without decoding large attachments."""
    from policies.ours.tool_pool.context_index import ContextIndex, load_source
    source=Path(m['source_execution']['path']);paths={source/'resolved.json'};identities={}
    for sid,sample in m['samples'].items():
        paths.add(source/'ours/tasks'/('task_'+str(sample['task']))/'task_manifest.json')
        paths.update(program_replay_sources(source,sample))
        for role,relative in sample['stages'].items():
            stage=source/relative;paths.add(stage/'capability.json');cap=read(stage/'capability.json')
            paths.update(stage/'workspace'/name for name in cap['files'])
            if role in ('A1','A2'):
                index=ContextIndex(cap['host_tools']['source_index']);paths.add(index.path)
                identities[sid+':'+role]=index.digest
                for row in index:
                    paths.update((Path(row['data_file']),Path(row['trace_ref'])))
                for ref,sha in {(r['trace_ref'],r['trace_sha256']) for r in index}:
                    frozen=load_source(dict(file=ref,sha256=sha))
                    paths.update(Path(p) for p in frozen.get('files',{}))
    files={str(p):digest(p) for p in sorted(paths)}
    return dict(files_sha256=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
                file_count=len(files),source_identities=identities)


def check_binding(m, arm):
    """Exclude schedule and other arms, so append-only scheduling preserves runs."""
    from policies.ours.tool_pool.agent import stage_runtime_revision
    from policies.ours.tool_pool.storage import identity
    config=arm_config(m,arm)
    value=dict(arm=m['arms'][arm],source_execution=m['source_execution'],samples=m['samples'],
               source_inputs=m['source_inputs'],model=config['model'],deployment=config['deployment'],
               execution=m['execution'],runtime_revision=stage_runtime_revision(config['model']))
    if 'context_admission' in m:
        from scripts.ours.experiments.context_readiness import admission_policy
        value['context_admission'] = admission_policy(m['context_admission'])
        value['context_admission_implementation'] = {
            'stagewise_replay.py': digest(__file__),
            'context_readiness.py': digest(Path(__file__).with_name('context_readiness.py')),
        }
    return identity(value)


def write(path, value):
    from policies.ours.tool_pool.storage import publish_bytes
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    # Status/report files are mutable, unlike production scientific objects.
    import tempfile
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.'+path.name)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def absolute(value):
    path = Path(value)
    if not path.is_absolute(): raise ValueError('manifest paths must be absolute: '+str(path))
    return path.resolve()


def validate_manifest(m):
    source=absolute(m['source_execution']['path']);output=absolute(m['output_root'])
    if not source.is_dir(): raise FileNotFoundError('missing exact source execution: '+str(source))
    if digest(source/'resolved.json') != m['source_execution']['resolved_sha256']:
        raise ValueError('source resolved configuration identity changed')
    if output==source or output.is_relative_to(source) or source.is_relative_to(output):
        raise ValueError('output and source must be disjoint')
    for archive in PROJECT.glob('Ours_*'):
        if archive.is_dir() and (output==archive or output.is_relative_to(archive)):
            raise ValueError('run output must not be inside a GitHub archive')
    for parent in output.parents:
        if (parent/'experiment_manifest.json').exists(): raise ValueError('output nested in another experiment')
    execution=m['execution']
    if execution['stage_seconds'] != 3000 or execution['inner_cap'] != 3:
        raise ValueError('retain the original 3000 second stage budget and maximum 3 inner rounds')
    if type(execution['concurrency']) is not int or execution['concurrency']<1: raise ValueError('invalid concurrency')
    for key,sample in m['samples'].items():
        if sample['problem_id'] not in ('p01','p02','p03'): raise ValueError('invalid problem ID')
        for role,relative in sample['stages'].items():
            stage=source/relative
            if not stage.resolve().is_relative_to(source): raise ValueError('source stage escapes execution')
            cap=read(stage/'capability.json')
            if cap['role']!=role: raise ValueError('source role mismatch')
            for name,size in cap['files'].items():
                p=stage/'workspace'/name
                if not p.is_file() or p.stat().st_size!=size: raise ValueError('source grant missing/changed: '+str(p))
    roots=[]
    for name,arm in m['arms'].items():
        if 'context_admission' in m:
            from scripts.ours.experiments.context_readiness import admission_policy
            admission_policy(m['context_admission'])
            overrides=arm['model_overrides']
            if any(type(overrides.get(key)) is not int for key in ('context_window','auto_compact_token_limit')):
                raise ValueError('context experiments require explicit capacity and compaction threshold')
        project=absolute(arm['project_root']);roots.append(project)
        actual=subprocess.check_output(['git','rev-parse','HEAD'],cwd=project,text=True).strip()
        if actual!=arm['commit']: raise ValueError('arm commit mismatch: '+name)
        dirty=subprocess.check_output(['git','diff','--name-only','HEAD'],cwd=project,text=True).strip()
        if dirty: raise ValueError('tracked arm code changed: '+name)
    for row in m['schedule']:
        if row['arm'] not in m['arms'] or row['sample'] not in m['samples'] or type(row['repeat']) is not int or row['repeat']<1:
            raise ValueError('invalid pre-registered schedule')
    if source_inputs(m)!=m.get('source_inputs'):
        raise ValueError('source content SHA/immutable identity changed; regenerate and review the manifest')
    return source,output


def arm_config(m, arm):
    from robolab.benchmark.model_runtime import resolve_model
    config=deepcopy(read(Path(m['source_execution']['path'])/'resolved.json'))
    config['model']=resolve_model(dict(config['model'],**m['arms'][arm]['model_overrides']))
    config['deployment']['python']=m['execution']['python']
    config['ours']['agent_stage_seconds']=m['execution']['stage_seconds']
    config['ours']['max_inner_rounds']=m['execution']['inner_cap']
    config['ours']['stage_workflow']=m['arms'][arm].get('stage_workflow', 'files')
    return config


def freeze_material(oldstage, shared):
    """Reuse original grants and immutable data; replace only production interfaces."""
    from policies.ours.tool_pool.agent import checker_runtime_files
    cap=read(oldstage/'capability.json');inputs=oldstage/'workspace/inputs'
    skip=set(checker_runtime_files())|{'stage_context.json','task_packet.json','brief.md','stage/system_prompt.md'}
    material={}
    for granted in cap['files']:
        if not granted.startswith('inputs/'):continue
        name=granted.removeprefix('inputs/')
        if name in skip or name.startswith(('stage/a2_guides/','prepared/','checks/')):continue
        data=(inputs/name).read_bytes();target=shared/'objects'/hashlib.sha256(data).hexdigest()
        target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():target.write_bytes(data);target.chmod(0o444)
        elif target.read_bytes()!=data:raise ValueError('material identity collision')
        material[name]=target
    packet=deepcopy(read(inputs/'stage_context.json'))
    for key in ('package_stage','stage_interface','smoke_case_ids','smoke_coverage','case_plan'):packet.pop(key,None)
    for key in ('formal_tools','execution_stats','target','contract','critic','reference_profiles','candidates','matrix','input_schemas'):
        field=key+'_file'
        if field in packet:
            name=packet.pop(field);packet[key]=read(inputs/name);material.pop(name,None)
    # Production stage_call may extend this mapping; it expects encoded JSON bytes.
    if 'details/dependency_graph.json' in material:
        material['details/dependency_graph.json']=material['details/dependency_graph.json'].read_bytes()
    return packet,material,cap


def run_root(m, arm, sample, repeat, role, mode):
    part='chain' if role=='A2' or mode=='chain-from-a2' else 'independent_'+role
    return Path(m['output_root'])/arm/sample/('repeat_'+str(repeat))/part


def build_service(m, arm, sample_id, repeat, role, mode):
    from policies.ours.tool_pool.agent import Stages
    from policies.ours.tool_pool.services import TaskServices
    from policies.ours.tool_pool.pool import Pool
    from policies.ours.tool_pool.sandbox import IsolatedCalls
    sample=m['samples'][sample_id];config=arm_config(m,arm)
    source=Path(m['source_execution']['path']);base=run_root(m,arm,sample_id,repeat,role,mode)
    root=base/'ours/tasks'/('task_'+str(sample['task']));shared=base/'ours/library'
    # Copy immutable library objects, never alias writable Pool/acceptance/budget state.
    for folder in ('artifacts','epochs','evaluations','snapshots','statistics'):
        for file in (source/'ours/library'/folder).glob('*.json'):
            target=shared/folder/file.name;target.parent.mkdir(parents=True,exist_ok=True)
            if not target.exists():target.write_bytes(file.read_bytes());target.chmod(0o444)
    manifest=read(source/'ours/tasks'/('task_'+str(sample['task']))/'task_manifest.json')
    svc=TaskServices.__new__(TaskServices)
    svc.root,svc.shared,svc.manifest,svc.config=root,shared,manifest,config
    svc.method=config['ours'];svc.seed=svc.method['sampling_seed'];svc.outer=sample['outer']
    cancelled=threading.Event()
    svc.calls=IsolatedCalls(root/'offline',python=config['deployment']['python'],execution_seconds=300,cancelled=cancelled)
    svc.pool=Pool(shared,manifest['public_api'])
    svc.stages=Stages(root,config['model'],svc.method['agent_stage_seconds'],cancelled,assets=(manifest['agent_assets'],config['deployment']['python']),workflow=svc.method.get('stage_workflow','files'))
    svc.prior_waves=[]
    oldstage=source/sample['stages']['A2' if mode=='chain-from-a2' else role]
    packet,materials,cap=freeze_material(oldstage,shared)
    svc.formal={'tools':packet['formal_tools']}
    from policies.ours.tool_pool.context_index import ContextIndex
    contexts=ContextIndex(cap['host_tools']['source_index']) if role in ('A1','A2') or mode=='chain-from-a2' else None
    return base,svc,packet,materials,contexts


def replay_program_stage(m, sample_id, role, svc, packet, materials):
    """Use real acceptance callbacks in an isolated branch; never execute a wave."""
    from policies.ours.tool_pool.agent import submission_json
    from policies.ours.tool_pool.builder import Builder
    from policies.ours.tool_pool.pool import pool_delta
    from policies.ours.tool_pool.storage import identity
    sample=m['samples'][sample_id]
    source=Path(m['source_execution']['path'])/'ours/tasks'/('task_'+str(sample['task']))
    outer=source/f"outer_{sample['outer']:02d}"
    deployment,maintenance=read(outer/'deployment_manifest.json'),read(outer/'maintenance_receipt.json')
    base=deployment['base_pool_ref']
    if maintenance['before'] != base:
        raise ValueError('A4/A5 predecessor pool identities differ')
    before=svc.pool.load(base)
    candidates=packet['candidates']
    original_candidates=read(outer/'C_t.json')
    if (set(candidates)!=set(original_candidates) or
            any(c['evaluation']!=original_candidates[v]['evaluation'] for v,c in candidates.items())):
        raise ValueError('stage candidate grants differ from frozen candidate set')
    stage=f"outer_{sample['outer']:02d}/"+('programs' if role=='A4' else 'maintenance')
    if role=='A4':
        incumbent=Builder.verify(read(source/'programs'/packet['current_program']['program_id']/'bundle.json'))
        svc.builder=Builder(svc.root,svc.pool,svc.manifest,python=svc.config['deployment']['python'])
        programs=svc.stages.run(stage,role,packet,materials,
            accept=lambda draft:svc.programs(draft,packet['formal_tools']|candidates,candidates,base,incumbent=incumbent),
            host_tools=svc.stage_capability(stage,role))
        for bundle in programs.values():Builder.verify(bundle)
        rejected=list((svc.root/f"outer_{sample['outer']:02d}/rejected_programs").glob('*.json'))
        return dict(program_ids=list(programs),accepted_program_count=len(programs),
                    rejected_program_count=len(rejected),robot_trials=0,
                    validation='production build/import/seal; robot behavior untested')
    if role!='A5':
        raise ValueError('program replay requires A4 or A5')
    stats_ref=maintenance['statistics']
    if identity(packet['execution_stats'])!=stats_ref:
        raise ValueError('maintenance statistics differ from frozen real execution evidence')
    choices={t['selection_name']:v for v,t in (packet['formal_tools']|candidates).items() if not t.get('locked')}
    updated=svc.stages.run(stage,role,packet,materials,
        accept=lambda draft:svc.pool.transaction(base,candidates,submission_json(draft,'pool_update.json'),
            maintenance['wave'],stats_ref,selections=choices),host_tools=svc.stage_capability(stage,role))
    after=svc.pool.load(updated)
    if any(after['tools'].get(v)!=t for v,t in before['tools'].items() if t.get('locked')):
        raise ValueError('maintenance changed the fixed public API')
    return dict(before=base,after=updated,delta=pool_delta(before,after),statistics=stats_ref,
                source_wave=maintenance['wave'],robot_trials=0,
                validation='production atomic transaction against frozen real execution evidence')


def context_report(m, arm, *, matrix=True):
    """Assemble real production inputs, stopping before any model job is submitted.

    This is a CPU-only preparation report. It is not an arm/runtime/source check
    receipt and never authorizes execution by itself.
    """
    import tempfile
    from policies.ours.tool_pool.agent import Stages, STAGE_WORKSPACE_INSTRUCTIONS, stage_runtime_revision
    from robolab.benchmark.stage_tools import StageTools
    from robolab.benchmark.storage import OUTPUT_ROOT
    from robolab.benchmark.workspace_tools import WORKSPACE_TOOLS
    from scripts.ours.experiments.context_readiness import CONTEXT_MATRIX, COMPARISONS, admission_policy, estimate_initial_context
    source = absolute(m['source_execution']['path'])
    if digest(source/'resolved.json') != m['source_execution']['resolved_sha256']:
        raise ValueError('source resolved configuration identity changed')
    config = arm_config(m, arm)
    policy = admission_policy(m.get('context_admission'))
    runtime_revision = stage_runtime_revision(config['model'])
    implementation = {p.name:digest(p) for p in (Path(__file__),Path(__file__).with_name('context_readiness.py'))}
    variants = CONTEXT_MATRIX if matrix else {arm: {key:config['model'][key] for key in ('context_window','auto_compact_token_limit')}}
    rows, fingerprints = [], {}

    class Assembled(BaseException):
        pass

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT_ROOT, prefix='context-assembly-') as temporary:
        for capacity in sorted({v['context_window'] for v in variants.values()}):
            model = dict(config['model'], context_window=capacity,
                         auto_compact_token_limit=next(v['auto_compact_token_limit'] for v in variants.values() if v['context_window']==capacity))
            for sample_id, sample in m['samples'].items():
                root = Path(temporary)/str(capacity)/sample_id/'ours/tasks'/('task_'+str(sample['task']))
                shared = root.parent.parent/'library'
                manifest = read(source/'ours/tasks'/('task_'+str(sample['task']))/'task_manifest.json')
                stages = Stages(root,model,m['execution']['stage_seconds'],threading.Event(),
                                assets=(manifest['agent_assets'],config['deployment']['python']),
                                workflow=config['ours'].get('stage_workflow','files'))
                captured = {}

                def stop_before_submission(*_args, **kwargs):
                    captured.update(kwargs)
                    raise Assembled()

                stages.backend.run = stop_before_submission
                for role, relative in sample['stages'].items():
                    captured.clear()
                    old = source/relative
                    if not old.resolve().is_relative_to(source):
                        raise ValueError('source stage escapes execution')
                    packet, material, cap = freeze_material(old, shared)
                    stage = cap['stage']
                    workspace = root/'stages'/stage/'workspace'
                    host = dict(cap['host_tools'], workspace=str(workspace))
                    try:
                        stages.run(stage,role,packet,material,accept=lambda _:None,host_tools=host)
                    except Assembled:
                        pass
                    else:
                        raise AssertionError('assembly did not reach the model boundary')
                    issued_host = captured.get('host_tools',host)
                    stage_tools = StageTools(workspace,issued_host)
                    schemas = [dict(name=t['name'],description=t['description'],inputSchema=t['parameters'])
                               for t in [*([] if stage_tools.scripted else WORKSPACE_TOOLS),*stage_tools.schemas]]
                    extra = ('Use stage_read for batches of missing facts and stage_deliver for business content. Host writes files and runs checks. After ready_for_acceptance return a short completion.'
                             if stage_tools.scripted else STAGE_WORKSPACE_INSTRUCTIONS)
                    system = captured['system_prompt']+'\n\n'+extra
                    for name, overrides in variants.items():
                        if overrides['context_window'] != capacity:
                            continue
                        result = estimate_initial_context(dict(config['model'],**overrides),system_prompt=system,
                            prompt=captured['prompt'],tool_schemas=schemas,policy=policy)
                        rows.append(dict(arm=name,sample=sample_id,role=role,**result))
                        fingerprints.setdefault((sample_id,role),set()).add(json.dumps(result['component_sha256'],sort_keys=True))
    fixed = all(len(values)==1 for values in fingerprints.values())
    if runtime_revision != stage_runtime_revision(config['model']) or implementation != {
            p.name:digest(p) for p in (Path(__file__),Path(__file__).with_name('context_readiness.py'))}:
        raise RuntimeError('source changed during offline context assembly; regenerate the report')
    return dict(model_calls=0,robot_trials=0,production_assembly=True,
                execution_authorized=False,source_execution=m['source_execution'],
                source_inventory_verified=False,
                implementation_project_root=str(PROJECT),runtime_revision=runtime_revision,
                assembly_implementation_sha256=implementation,
                selected_configuration_arm=arm,policy=policy,variants=variants,
                comparisons=COMPARISONS if matrix else [],material_fixed_across_capacities=fixed,
                native_value='unknown',rows=rows)


def check_arm(m, arm):
    from dotenv import load_dotenv
    from robolab.benchmark.model_runtime import check_model_runtime
    from policies.ours.tool_pool.agent import stage_runtime_revision,published_runtime_files
    from policies.ours.tool_pool.views import task_packet,a2_guide_files,render_brief,A2_GUIDES
    from robolab.benchmark.stage_tools import StageTools
    from policies.ours.tool_pool.packet_reader import Reader
    load_dotenv(PROJECT/'.env',override=False)
    # Worktrees deliberately do not copy credentials. Use the explicit environment file locally.
    if m['execution'].get('environment_file'):load_dotenv(m['execution']['environment_file'],override=False)
    config=arm_config(m,arm);check_model_runtime(config['model'],os.environ)
    if Path(sys.executable).resolve()!=Path(config['deployment']['python']).resolve():raise ValueError('wrong deployment Python')
    gpu=m['execution']['offline_gpu']
    devices=subprocess.check_output(['nvidia-smi','--query-gpu=index','--format=csv,noheader'],text=True).split()
    if str(gpu) not in devices:raise ValueError('configured offline GPU unavailable')
    # Full frozen source closure and assets must exist before a single model call.
    from policies.ours.tool_pool.context_index import ContextIndex,load_source
    for sample in m['samples'].values():
        task_manifest=read(Path(m['source_execution']['path'])/'ours/tasks'/('task_'+str(sample['task']))/'task_manifest.json')
        assets=task_manifest['agent_assets']
        for asset,expected in assets['files'].items():
            file=PROJECT/'assets'/asset
            if not file.exists():raise FileNotFoundError('required deployment asset: '+str(file))
            if digest(file)!=expected:raise ValueError('deployment asset identity changed: '+asset)
        for role,relative in sample['stages'].items():
            old=Path(m['source_execution']['path'])/relative;cap=read(old/'capability.json')
            if role in ('A1','A2'):
                index=ContextIndex(cap['host_tools']['source_index'])
                for entry in index:
                    index.load(entry,source=False)
                for ref,sha in {(r['trace_ref'],r['trace_sha256']) for r in index}:
                    source=load_source(dict(file=ref,sha256=sha))
                    for file in source.get('files',{}):
                        if not Path(file).exists():raise FileNotFoundError('required source closure: '+file)
    # Assemble all roles from the exact snapshots and test their real schema/examples.
    import tempfile
    assembly=[]
    with tempfile.TemporaryDirectory() as temporary:
        root=Path(temporary)
        for sid,sample in m['samples'].items():
            for role,relative in sample['stages'].items():
                packet,material,cap=freeze_material(Path(m['source_execution']['path'])/relative,root/'library')
                material.update({k:v.read_bytes() for k,v in published_runtime_files(role).items()})
                if role=='A2':material.update(a2_guide_files())
                docs={k:packet[k] for k in ('formal_tools','candidates','target','contract','critic','reference_profiles','input_schemas') if k in packet}
                for key in docs:packet.setdefault(key+'_file',key+'.json')
                p=task_packet('check',role,packet,docs,material)
                workspace=root/sid/role;inputs=workspace/'inputs';inputs.mkdir(parents=True)
                for name,value in material.items():
                    target=inputs/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(value.read_bytes() if isinstance(value,Path) else value)
                write(inputs/'task_packet.json',p)
                tool_cap=dict(role=role,workspace=str(workspace.resolve()))
                if config['ours'].get('stage_workflow')=='scripted_v1' and role in ('A1','A2','A3','A4','A5'):
                    tool_cap['stage_workflow']='scripted_v1'
                tools=StageTools(workspace,tool_cap)
                for schema in tools.schemas:
                    from jsonschema import Draft202012Validator
                    Draft202012Validator.check_schema(schema['parameters'])
                reader=Reader(inputs,capability=dict(role=role))
                if p['tool_definitions']:reader.query(dict(tools=[next(iter(p['tool_definitions']))]))
                if role=='A2':reader.query(dict(sections=[next(iter(A2_GUIDES.values()))[0]]))
                brief=render_brief(p)
                if tools.scripted:
                    from policies.ours.tool_pool.scripted_workflow import initial_brief
                    brief=initial_brief(workspace,tool_cap)
                from robolab.benchmark import workspace_tools
                native=[] if tools.scripted else list(workspace_tools.WORKSPACE_TOOLS)
                if role=='A2' and hasattr(workspace_tools,'WRITE_FILES_TOOL'):native.append(workspace_tools.WRITE_FILES_TOOL)
                schemas=[*native,*tools.schemas]
                for schema in schemas:Draft202012Validator.check_schema(schema['parameters'])
                assembly.append(dict(sample=sid,role=role,brief_bytes=len(brief.encode()),brief_sha256=hashlib.sha256(brief.encode()).hexdigest(),packet_bytes=len(json.dumps(p).encode()),tool_schema_bytes=len(json.dumps(schemas).encode()),native_tools=[s['name'] for s in schemas]))
    result=dict(ok=True,arm=arm,binding=check_binding(m,arm),commit=m['arms'][arm]['commit'],model=config['model'],runtime_revision=stage_runtime_revision(config['model']),assembly=assembly,credential_available=True)
    if 'context_admission' in m:
        result['context_admission']=context_report(m,arm,matrix=False)
        if not all(row['status'] in ('fits_conservative_estimate','fits_tokenizer_estimate') for row in result['context_admission']['rows']):
            raise ValueError('initial-context admission is unconfirmed; inspect context-check before running')
    return result


def worker_run(m,args):
    from dotenv import load_dotenv
    if m['execution'].get('environment_file'):load_dotenv(m['execution']['environment_file'],override=False)
    os.environ.update(CUDA_VISIBLE_DEVICES=str(m['execution']['offline_gpu']),OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',PYTHONDONTWRITEBYTECODE='1')
    from policies.ours.tool_pool.search import Analysis,ProblemSearch,accepted_submission
    from policies.ours.tool_pool.agent import stage_runtime_revision
    from policies.ours.tool_pool.storage import identity,locked
    check=read(Path(m['output_root'])/'checks'/(args.arm+'.json'))
    if not check.get('ok') or check.get('binding')!=check_binding(m,args.arm):
        raise ValueError('worker configuration/input/runtime differs from the checked arm')
    roles=['A2'] if args.mode=='chain-from-a2' else args.roles.split(',')
    if not roles or set(roles)-{'A1','A2','A3','A4','A5'}:raise ValueError('independent roles must be A1,A2,A3,A4,A5')
    results=[]
    for role in roles:
        base,svc,packet,materials,contexts=build_service(m,args.arm,args.sample,args.repeat,role,args.mode)
        base.mkdir(parents=True,exist_ok=True)
        config=arm_config(m,args.arm)
        signature=dict(arm=args.arm,sample=args.sample,repeat=args.repeat,check_binding=check_binding(m,args.arm),commit=m['arms'][args.arm]['commit'],model=config['model'],source=m['source_execution'],source_stages=m['samples'][args.sample]['stages'],runtime_revision=stage_runtime_revision(config['model']))
        with locked(base/'experiment.lock'):
            stamp=base/'identity.json'
            if stamp.exists() and read(stamp)!=signature:raise ValueError('existing run identity differs; never overwrite it')
            if not stamp.exists():write(stamp,signature)
            write(base/'resolved.json',config)
            result_file=base/('result_chain.json' if args.mode=='chain-from-a2' else 'result_'+role+'.json')
            if result_file.exists() and read(result_file)['status']=='complete':results.append(read(result_file));continue
            started=time.time();record=dict(arm=args.arm,sample=args.sample,repeat=args.repeat,role=role,mode=args.mode,started=started,status='running')
            write(result_file,record)
            try:
                sample=m['samples'][args.sample]
                if role=='A1':details=Analysis(svc,sample['outer'],packet,materials,contexts,packet['formal_tools']).run()
                elif role in ('A4','A5'):details=replay_program_stage(m,args.sample,role,svc,packet,materials)
                else:
                    search=ProblemSearch(svc,sample['outer'],packet['problem'],packet,materials,contexts,packet['formal_tools'])
                    if role=='A2':
                        if args.mode=='chain-from-a2':
                            from policies.ours.tool_pool.agent import a2_job_chain
                            issued=svc.root/'stages'/search.stage/'target_critic'
                            if not (issued/'budget.json').is_file() or not a2_job_chain(issued)['accepted']:
                                raise ValueError('chain requires this arm/repeat accepted A2; independent A2 must run first')
                        prepared=search.prepare_evaluation()
                        if args.mode=='chain-from-a2':
                            search.load_state(prepared['state']);handoff=search.run()
                            details=dict(handoff=handoff,a2_epoch=prepared['state']['epoch_id'],final_epoch=search.epoch,source_submission=prepared['state']['source_submission'])
                        else:details=dict(state_file=prepared['state_file'],epoch_id=prepared['state']['epoch_id'],source_submission=prepared['state']['source_submission'])
                    else:
                        # Frozen old contract comparison only; distinct from the new A2 chain.
                        if Path(sample['stages']['A3']).name!='inner_01':
                            raise ValueError('independent continuation requires full predecessor state; this sample is not replayable by the first-inner path')
                        from policies.ours.tool_pool.preparation import load_prepared
                        source=Path(m['source_execution']['path'])/'ours/tasks'/('task_'+str(sample['task']))
                        state=read(source/search.stage/'problem_state.json')
                        # Old preparation runtime is intentionally different: load sealed rows by identity.
                        frozen=read(Path(state['preparation_capability']['root'])/'versions'/state['preparation_version']/'prepared.json')
                        complete=read(frozen['result'])
                        if identity(complete)!=frozen['result_identity']:raise ValueError('old frozen cases changed')
                        from policies.ours.tool_pool.context_index import load_source
                        from policies.ours.tool_pool.reference_bindings import resolve
                        from policies.ours.tool_pool.facts import SealedEvidence
                        cases=[]
                        for row in complete['cases']:
                            c=dict(row,source=load_source(row['source_ref']));evidence=SealedEvidence(c['source'])
                            c['refs']={r['id']:resolve(r,c['context'],c['source'],c['capture_id'],'after',evidence=evidence,anchor_context=c['context']) for r in state['critic']['references']};cases.append(c)
                        search.target,search.contract=state['target'],state['facts']['final_contract']
                        search.prepare=(Path(state['source_submission'])/'prepare_inputs.py').read_text()
                        search.critic,search.critic_code,search.epoch=state['critic'],state['critic_code'],state['epoch_id']
                        search.case_plan,search.cases=state['case_plan'],cases
                        search.problem_state=state;search.preparation_version=state['preparation_version']
                        stage=search.stage+'/inner_01'
                        if (svc.root/'stages'/stage/'acceptance.json').is_file():search.propose(accepted_submission(svc.root,stage),1)
                        else:svc.stages.run(stage,'A3',packet,materials,accept=lambda root:search.propose(root,1),host_tools=search.stage_capability('A3','inner_01'))
                        search.score_all()
                        details=dict(versions=list(search.versions),feedback=search.feedback,source_contract_epoch=search.epoch)
                record.update(status='complete',details=details)
            except BaseException as exc:
                record.update(status='failed',error_type=type(exc).__name__,error=str(exc),traceback=traceback.format_exc())
            record.update(wall_seconds=time.time()-started,finished=time.time());write(result_file,record);results.append(record)
    return results


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['check','run','report','context-check'])
    parser.add_argument('--manifest',required=True);parser.add_argument('--arm');parser.add_argument('--sample')
    parser.add_argument('--mode',choices=['independent','chain-from-a2'],default='independent')
    parser.add_argument('--roles',default='A2');parser.add_argument('--repeat',type=int,default=1)
    parser.add_argument('--worker',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--output',help='CPU-only context-check report path; never an execution receipt')
    args=parser.parse_args();m=read(args.manifest)
    if args.command=='report':
        from scripts.ours.experiments.workload import report
        print(json.dumps(report(m),ensure_ascii=False));return
    if args.command=='context-check':
        if not args.arm or not args.output:parser.error('context-check requires --arm and --output')
        value=context_report(m,args.arm)
        write(args.output,value)
        print(json.dumps(dict(model_calls=0,robot_trials=0,report=str(Path(args.output).resolve()),
                             material_fixed_across_capacities=value['material_fixed_across_capacities']),ensure_ascii=False))
        return
    validate_manifest(m)
    if args.worker:
        if PROJECT!=Path(m['arms'][args.arm]['project_root']).resolve():raise ValueError('wrong arm import root')
        value=check_arm(m,args.arm) if args.command=='check' else worker_run(m,args)
        if args.command=='check':write(Path(m['output_root'])/'checks'/(args.arm+'.json'),value)
        print(json.dumps(value,ensure_ascii=False,default=str))
        if args.command=='run' and any(row['status']!='complete' for row in value):sys.exit(1)
        return
    arms=[args.arm] if args.arm else list(m['arms'])
    if args.command=='run':
        if not args.arm or not args.sample or args.repeat<1:parser.error('run requires arm, sample and positive repeat')
        if not any(r['arm']==args.arm and r['sample']==args.sample and r['repeat']==args.repeat for r in m['schedule']):raise ValueError('run must be pre-registered')
        check=read(Path(m['output_root'])/'checks'/(args.arm+'.json'))
        project=Path(m['arms'][args.arm]['project_root'])
        # Compute the binding in the arm process, not the coordinator's import tree.
        probe=subprocess.check_output([m['execution']['python'],'-c',
            'import sys;sys.path.insert(0,".");from scripts.ours.experiments.stagewise_replay import read,check_binding;print(check_binding(read(sys.argv[1]),sys.argv[2]))',
            str(Path(args.manifest).resolve()),args.arm],cwd=project,text=True).strip()
        if not check['ok'] or check.get('binding')!=probe:raise ValueError('check this frozen arm/configuration/input first')
    Path(m['output_root']).mkdir(parents=True,exist_ok=True)
    frozen=Path(m['output_root'])/'experiment_manifest.json'
    from policies.ours.tool_pool.storage import identity,publish
    publish(Path(m['output_root'])/'manifests'/(identity(m)+'.json'),m)
    if not frozen.exists():publish(frozen,m)
    for arm in arms:
        project=Path(m['arms'][arm]['project_root'])
        cmd=[m['execution']['python'],str(project/'scripts/ours/experiments/stagewise_replay.py'),args.command,'--manifest',str(Path(args.manifest).resolve()),'--arm',arm,'--worker']
        if args.command=='run':cmd+=['--sample',args.sample,'--repeat',str(args.repeat),'--mode',args.mode,'--roles',args.roles]
        subprocess.run(cmd,cwd=project,check=True)

if __name__=='__main__':main()
