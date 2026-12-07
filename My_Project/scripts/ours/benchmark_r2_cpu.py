"""Fixed CPU regression benchmark (historical R2 name), never a runtime entry.

Reproducible I/O and preparation comparison; never starts a model or GPU.

Run the same worker against two source roots and one immutable fixture. Outputs
must be on the experiment filesystem. Timings include real isolated CPU workers.
"""
import argparse
from contextlib import contextmanager
import hashlib
import io
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch


def setup(source):
    sys.path.insert(0, str(source))
    sys.path.insert(0, str(source / 'scripts/ours/tests'))


def make_fixture(root, attachment_bytes=8*1024*1024):
    from policies.ours.tool_pool.pool import Pool
    from policies.ours.tool_pool.builder import Builder
    from policies.ours.tool_pool.storage import publish, experiment_root
    root=experiment_root(root)
    from test_tool_pool import trace_row, tool_contract
    root.mkdir(parents=True)
    pool = Pool(root / 'library', [])
    offered = {}
    for n in range(10):
        impl = dict(code=f'def run(x): return {{"value":{n}}}\n'+'# numerical helper\n'*300,
                    prepare='def prepare_inputs(c): return c["observation"]\n',
                    public_dependencies=[], contract=tool_contract(dict(Q=['perception'],primary_goal_ids=[])))
        v = pool.store_tool(impl, dict(name=f'helper_{n}'))
        offered[v] = dict(version=v,locked=False,evaluation='ev',epoch_id='epoch',checkers=[],reference_profiles=[])
    builder = Builder(root,pool,dict(public_api=[],dependency_lock_hash='fixture'))
    draft=root/'draft';draft.mkdir()
    (draft/'policy.py').write_text('from helpers import auxiliary\nCONSTANT=7\ndef run_task(public,tools): return auxiliary.value()\n')
    (draft/'helpers').mkdir();(draft/'helpers/auxiliary.py').write_text('def value():return 17\n')
    publish(draft/'tool_requirements.json',dict(aliases=[]))
    bundle=builder.build(draft,offered,{f'pool_tool_{i:02d}':v for i,v in enumerate(offered,1)})
    rows=[];tracked=[]
    version=next(iter(offered))
    for n in range(4):
        directory=root/f'trace{n}';directory.mkdir()
        contexts=[dict(capture_id=f'c{i}',operation='observe' if i<3 else 'irrelevant',args=[],kwargs={},observation={'value':i}) for i in range(9)]
        call=dict(invocation_id='call',version=version,status='returned',call_no=1,tool_call_no=1,call_site=version,scope='1',context=dict(capture_id='c1'),consumers=[],inputs={},output=dict(value=n))
        public_calls=[dict(invocation_id='public_return',version='fixture.public.read',call_site='observe',status='returned',capture_id='c1',output=False),
                      dict(invocation_id='public_none',version='fixture.public.null',call_site='missing',status='returned',output=None),
                      dict(invocation_id='public_error',version='fixture.public.action',call_site='action',status='raised',error='recorded action error')]
        monitor=directory/'monitor.json';publish(monitor,dict(calls=[call,*public_calls],contexts=contexts))
        (directory/'agent_evidence').mkdir()
        unused=directory/'agent_evidence/raw.bin';unused.write_bytes(b'x'*attachment_bytes)
        trace=directory/'trace.json';publish(trace,dict(monitor_ref=str(monitor),files={str(unused):hashlib.sha256(unused.read_bytes()).hexdigest()}))
        row=trace_row(trace,monitor,execution=f'e{n}',seed=n%2+1,program=bundle['program_id'],outcome='failure' if n<2 else 'success')
        effects=[dict(goal_kind="output_quality",reason_code="criterion_observed",checkpoint_ref="fixture",effect_id=f'effect{n}_{q}',subjects=['call'],goal_id='g',checker_id='g',epoch_id='epoch',
                      contract_hash='contract',Q=q,status='unknown',reason='fixture',measurements={})
                 for q in ('perception','navigation','manipulation','motion','recovery')]
        row.update(task_id='fixture-task',progress=0.,calls=[call],effects=effects)
        rows.append(row);tracked.extend(map(str,(unused,trace,monitor)))
    w0=[dict(r,calls=[],effects=[],task_outcome='failure') for r in rows]
    publish(root/'fixture.json',dict(waves=[dict(wave_id="fixture-wave",interpretation_revision="fixture-interpretation",rows=rows,fresh=rows)],w0_waves=[dict(wave_id="fixture-w0",interpretation_revision="fixture-interpretation",rows=w0,fresh=w0)],offered=offered,bundle=bundle,tracked=tracked))


@contextmanager
def reads(paths):
    """Count actual bytes returned to this process by fixture file reads."""
    import builtins
    metrics=dict(opens=0,bytes=0,files={})
    tracked=set(paths)
    original_io,original_builtin=io.open,builtins.open
    class Reader:
        def __init__(self,stream,name):self.stream,self.name=stream,name
        def read(self,*args):
            data=self.stream.read(*args);metrics['bytes']+=len(data);return data
        def readinto(self,*args):
            n=self.stream.readinto(*args);metrics['bytes']+=n or 0;return n
        def __getattr__(self,name):return getattr(self.stream,name)
        def __enter__(self):return self
        def __exit__(self,*args):return self.stream.__exit__(*args)
    def wrap(opener):
        def opened(file,*args,**kwargs):
            stream=opener(file,*args,**kwargs)
            name=str(file)
            if name in tracked and 'r' in kwargs.get('mode',args[0] if args else 'r'):
                metrics['opens']+=1;metrics['files'][name]=metrics['files'].get(name,0)+1
                return Reader(stream,name)
            return stream
        return opened
    with patch('io.open',new=wrap(original_io)),patch('builtins.open',new=wrap(original_builtin)):
        yield metrics


def worker(fixture,output):
    from test_tool_pool import tool_contract
    from policies.ours.tool_pool.storage import read_json, publish, encode
    from policies.ours.tool_pool.context_index import merge_contexts
    from policies.ours.tool_pool.services import TaskServices
    from policies.ours.tool_pool.pool import Pool
    from policies.ours.tool_pool.preparation import prepare
    from policies.ours.tool_pool.sandbox import IsolatedCalls
    from policies.ours.tool_pool.records import aggregate
    data=read_json(fixture/'fixture.json');waves=data['waves']
    from policies.ours.tool_pool.storage import experiment_root
    output=experiment_root(output)
    output.mkdir(parents=True)
    indexes=[]
    for n in range(5):
        started=time.perf_counter()
        with reads(data['tracked']) as measured:
            index=merge_contexts(waves,output/f'index{n}')
        indexes.append(dict(seconds=time.perf_counter()-started,**measured))
    svc=TaskServices.__new__(TaskServices)
    svc.root,svc.shared,svc.pool=fixture,fixture/'library',Pool(fixture/'library',[])
    svc.seed,svc.outer,svc.task,svc.manifest=0,1,dict(task_id='fixture-task'),dict(public_api=[],task_instruction='fixture task')
    svc.formal=dict(tools=data['offered']);svc.prior_waves=[]
    offered_calls=[];describe_calls=[];stats_calls=[]
    svc.offered_tools=lambda:(offered_calls.append(1) or data['offered'])
    describe=svc.describe;stats=svc.stats
    svc.describe=lambda *args,**kwargs:(describe_calls.append(1) or describe(*args,**kwargs))
    svc.stats=lambda *args,**kwargs:(stats_calls.append(1) or stats(*args,**kwargs))
    def selection_ids(packet):
        if "record_binding" in packet:
            result=dict(traces=[r['execution_id'] for r in packet['record_binding']['records'].values()])
            if 'historical_evaluations' in packet:
                result['results']=[r['result_id'] for r in packet['historical_evaluations']]
            return result
        return packet['history']  # Historical source roots use their original schema.
    packets=[];selections=[]
    for n in range(5):
        offered_calls.clear();describe_calls.clear();stats_calls.clear()
        started=time.perf_counter()
        packet,material=svc.analysis_packet(waves,data['bundle'])
        selected={'global':selection_ids(packet)}
        chosen=['manipulation','manipulation','navigation']
        requested=sorted(set(chosen)) if 'direction_overview' in packet else chosen
        for i,q in enumerate(requested):
            qp,qm=svc.packet(waves,q,'A3',data['bundle'])
            selected[q]=selection_ids(qp)
            material.update({f'post_analysis/{i}/'+name:value for name,value in qm.items()})
        elapsed=time.perf_counter()-started
        size=sum(len(v) if isinstance(v,bytes) else Path(v).stat().st_size for v in material.values())
        packets.append(dict(seconds=elapsed,files=len(material),logical_bytes=size,catalog_calls=len(offered_calls),
                            describe_calls=len(describe_calls),statistics_calls=len(stats_calls)))
        selections.append(selected)
    # One driver, immutable fixture, independent source roots; no emulated new
    # API on the old version. Its existing public context loader is measured.
    from policies.ours.tool_pool.views import task_packet, render_brief, bootstrap_summary
    from policies.ours.tool_pool.context_index import ContextIndex
    import policies.ours.tool_pool.packet_reader as reader_module
    native_supported=hasattr(reader_module,'Reader')
    flows=[]
    for n in range(5):
        context_reads=[];original_load=ContextIndex.load
        def loaded(self,row,**kwargs):
            context_reads.append(row['entry_id']);return original_load(self,row,**kwargs)
        started=time.perf_counter()
        with reads(data['tracked']) as measured,patch.object(ContextIndex,'load',new=loaded):
            if native_supported:light,materials=svc.analysis_packet(data['w0_waves'],data['bundle'],index)
            else:
                light,materials=svc.analysis_packet(data['w0_waves'],data['bundle'])
                baseline,examples=bootstrap_summary(data['w0_waves'][-1],index)
                light['execution_baseline_file']='bootstrap/execution_baseline.json'
                materials[light['execution_baseline_file']]=encode(baseline)
                materials.update({'bootstrap/observation_'+str(i)+'.json':v for i,v in enumerate(examples.values())})
            packet_seconds=time.perf_counter()-started
        documents={};stage_packet=dict(light)
        for key in ('formal_tools','execution_stats','matrix'):
            if key in stage_packet:
                documents[key]=stage_packet.pop(key);stage_packet[key+'_file']='details/'+key+'.json'
                materials[stage_packet[key+'_file']]=encode(documents[key])
        from policies.ours.tool_pool.agent import published_runtime_files
        runtime_material={name:path.read_bytes() for name,path in published_runtime_files('A12').items()}
        packet_material={**materials,**runtime_material}
        decision=task_packet('outer_01/analysis','A12',stage_packet,documents,packet_material)
        workspace=output/('reading_'+str(n));(workspace/'inputs').mkdir(parents=True)
        publish(workspace/'inputs/task_packet.json',decision)
        from policies.ours.tool_pool.storage import publish_bytes
        for name,raw in runtime_material.items():publish_bytes(workspace/'inputs'/name,raw)
        selection=dict(operations=['observe']);selected=[r for r in index if r['operation']=='observe']
        t=time.perf_counter();prepare_calls=[]
        with patch.object(IsolatedCalls,'execute',side_effect=lambda *args:prepare_calls.append(args)):
            if native_supported:
                cap=dict(role='A12',source_index=str(index.path),source_identity=index.digest)
                result=reader_module.Reader(workspace/'inputs',capability=cap).query(dict(materials=selection,view='summary'))
                returns=len(json.dumps(result).encode());query_count=1;entry_query=reader_module.Reader(workspace/'inputs',capability=cap).query(dict(materials={'entry_ids':[selected[0]['entry_id']]},view='full'))
                query_count+=1
            else:
                values=[index.load(r,source=False) for r in selected]
                returns=len(encode(values));query_count=1
                index.load(selected[0],source=False);query_count+=1
        read_seconds=time.perf_counter()-t
        if native_supported:pp,pm=svc.lightweight_packet(waves,data['bundle'],'A4')
        else:pp,pm=svc.packet(waves,None,'A4',data['bundle'])
        docs={'formal_tools':pp.pop('formal_tools')};pp['formal_tools_file']='details/formal_tools.json';pm[pp['formal_tools_file']]=encode(docs['formal_tools'])
        a4=task_packet('outer_01/programs','A4',pp,docs,pm)
        complete=a4['facts'].get('program_source',{}).get('value',{}).get('complete',False)
        flows.append(dict(sample=n,cache='OS cold state uncontrolled; first sample separate, repeated process-local samples warm',
            a12_seconds=packet_seconds,a12_bytes_read=measured['bytes'],a12_file_opens=measured['opens'],
            raw_context_reads_before_selection=len(context_reads),initial_input_files=len(materials),
            initial_input_bytes=sum(len(v) if isinstance(v,bytes) else Path(v).stat().st_size for v in materials.values()),
            brief_chars=len(render_brief(decision)),native_reader_supported=native_supported,
            read_seconds=read_seconds,read_return_bytes=returns,read_roundtrips=query_count,
            diagnostic_prepare_worker_calls=len(prepare_calls),matched_contexts=len(selected),
            complete_a4_business_source=complete,a4_brief_chars=len(render_brief(a4)),
            current_business_files=sorted(data['bundle']['files']),
            public_error_evidence=('recorded action error' in json.dumps(decision)),
            w0_direction_counts=light['direction_overview']))
    preparations=[]
    for count in (1,2,3):
        records=[];started=time.perf_counter()
        for n in range(1,count+1):
            workspace=output/f'prepare{count}_{n}'
            sub=workspace/'outputs/submission';sub.mkdir(parents=True)
            publish(sub/'target.json',tool_contract(dict(objective='value',context_operations=['observe'],output_schema={'normal':{},'rejection':None})))
            (sub/'prepare_inputs.py').write_text('from ours_public_api import InputUnavailable\ndef prepare_inputs(c):\n v=c["observation"]["value"]\n if v==0: raise InputUnavailable("zero")\n return {"value":v}\n')
            cfg=dict(root=str(workspace/'host'),direction_stage=f'outer_01/problems/p{n:02d}',q='perception',
                     source_index=str(index.path),source_identity=index.digest,python=sys.executable,execution_seconds=300,
                     sampling_seed=0,stage='outer_01/analysis',operation_aliases={},object_store=str(output/'objects'))
            t=time.perf_counter();summary=prepare(cfg,workspace,None);elapsed=time.perf_counter()-t
            frozen=read_json(Path(cfg['root'])/'prepared.json');cases=read_json(frozen['result'])['cases']
            scores=[];calls=IsolatedCalls(workspace/'score',python=sys.executable)
            for case in cases:
                result=calls.execute('critic','def evaluate(output,case,api): return {"score":float(output["value"]),"ready":True,"measurements":{}}\n',
                                     dict(inputs=dict(inputs=case['inputs'],context=case['context']),output=case['inputs'],references={},parameters={}))
                scores.append(result['assessment']['score'])
            timings=[read_json(p) for p in (workspace/'host/offline').glob('calls/*/parent_timing.json')]
            records.append(dict(seconds=elapsed,attempted=summary['attempted'],valid=summary['case_count'],exclusions=summary['exclusion_counts'],diagnostics=summary.get('diagnostics'),
                score_q=aggregate([dict(seed=c['seed'],score=score) for c,score in zip(cases,scores)]),
                cases=[dict(source=c['source_context_ref'],seed=c['seed'],inputs=c['inputs'],case_id=c['case_id']) for c in cases],scores=scores,
                parent_timings=timings))
        preparations.append(dict(problem_count=count,wall_including_critic_seconds=time.perf_counter()-started,problems=records))
    publish(output/'metrics.json',dict(context_indexes=indexes,packets=packets,selections=selections,preparations=preparations,lightweight_flows=flows))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--three-level',action='store_true')
    parser.add_argument('--source-root',type=Path,required=True)
    parser.add_argument('--fixture',type=Path)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args();setup(args.source_root.resolve())
    if args.three_level and args.output is None:parser.error('--three-level requires --output')
    if not args.three_level and args.fixture is None:parser.error('--fixture is required for the original CPU benchmark')
    if args.three_level:three_level_comparison(args.output.resolve())
    elif args.output:worker(args.fixture.resolve(),args.output.resolve())
    else:make_fixture(args.fixture.resolve())




def three_level_comparison(output):
    """Compare both layouts on one frozen CPU record; never invoke model/physics."""
    import importlib.util
    import subprocess
    import tracemalloc
    from policies.ours.tool_pool.storage import publish
    from policies.ours.tool_pool import rebuffer
    from policies.ours.tool_pool.packet_reader import Reader
    from test_three_level_records import fixture, mount
    from policies.ours.runtime import encode as codec
    import numpy as np
    output.mkdir(parents=True)
    code_root=Path(__file__).resolve().parents[2]
    def baseline(name):
        source=subprocess.check_output(['git','show','HEAD:My_Project/policies/ours/tool_pool/'+name+'.py'],cwd=code_root,text=True)
        file=output/(name+'_baseline.py');file.write_text(source)
        spec=importlib.util.spec_from_file_location('policies.ours.tool_pool._baseline_'+name,file)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        return module
    old=baseline('rebuffer');old_reader=baseline('packet_reader').Reader
    wave,monitor=fixture(output/'fixture',dict(pose=codec(np.eye(4)),cloud=codec(np.zeros((10000,3))),
        fields={str(n):'x'*100 for n in range(300)}),error='recorded error '*500)
    import builtins
    def measure(call):
        counters=dict(file_opens=0,bytes_read=0,array_restores=0)
        original_io,original_open,original_load=io.open,builtins.open,np.load
        class Stream:
            def __init__(self,stream):self.stream=stream
            def __getattr__(self,name):return getattr(self.stream,name)
            def __enter__(self):return self
            def __exit__(self,*args):return self.stream.__exit__(*args)
            def read(self,*args):
                data=self.stream.read(*args);counters['bytes_read']+=len(data.encode() if isinstance(data,str) else data);return data
            def readinto(self,buffer):
                size=self.stream.readinto(buffer);counters['bytes_read']+=size or 0;return size
        def wrap(opener):
            def opened(file,*args,**kwargs):
                stream=opener(file,*args,**kwargs)
                mode=kwargs.get('mode',args[0] if args else 'r')
                if 'r' in mode and str(file).startswith(str(output)):
                    counters['file_opens']+=1;return Stream(stream)
                return stream
            return opened
        def load(*args,**kwargs):
            counters['array_restores']+=1;return original_load(*args,**kwargs)
        start=time.perf_counter();cpu=time.process_time();tracemalloc.start()
        with patch('io.open',wrap(original_io)),patch('builtins.open',wrap(original_open)),patch('numpy.load',load):
            result=call()
        _,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
        return result,dict(wall_seconds=time.perf_counter()-start,cpu_seconds=time.process_time()-cpu,
            peak_python_bytes=peak,**counters)
    results={};packets={}
    for label,module in [('baseline',old),('three_level',rebuffer)]:
        root=output/label;shared=root/'library'
        _,producer=measure(lambda:module.externalize(module.public_trace(monitor,{},'monitor'),{},shared/'objects','public_assets'))
        packet,first=measure(lambda:module.get_packet(root,shared,[wave],None,0,'task'))
        _,reuse=measure(lambda:module.get_packet(root,shared,[wave],None,0,'task'))
        packets[label]=packet
        manifest,summary,files=packet
        inputs=root/'workspace/inputs'
        for name,file in files.items():
            path=inputs/'rebuffer/global'/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(file.read_bytes())
        binding={k:manifest[k] for k in ('packet_id','snapshot_id','scope','records','files')}
        binding['root']='inputs/rebuffer/global/'
        publish(inputs/'task_packet.json',dict(role='A4',stage='comparison',source_version='comparison',facts={},
            record_binding=binding,tool_definitions={},available_sections=[]))
        reader=old_reader(inputs) if label=='baseline' else Reader(inputs,export_cache={})
        response,l2=measure(lambda:reader.query(dict(records=['global:T01:F01'])))
        l2['response_bytes']=len(json.dumps(response,ensure_ascii=False).encode())
        queries={}
        if label=='three_level':
            for name,args in [('tool',dict(records=['global:tool:v1'])),('field',dict(records=['global:T01:F01'],record_fields=['/fragment/calls/0/inputs']))]:
                answer,metric=measure(lambda args=args:reader.query(args));metric['response_bytes']=len(json.dumps(answer,ensure_ascii=False).encode());queries[name]=metric
            asset=next(a for a,e in manifest['assets'].items() if e.get('type')=='ndarray')
            for name,args in [('asset_description',dict(record_assets=[asset])),('asset_full',dict(record_assets=[asset],view='full'))]:
                answer,metric=measure(lambda args=args:reader.query(args));metric['response_bytes']=len(json.dumps(answer,ensure_ascii=False).encode());queries[name]=metric
            if response.get('next_query'):
                answer,metric=measure(lambda:reader.query(response['next_query']));metric['response_bytes']=len(json.dumps(answer,ensure_ascii=False).encode());queries['next_page']=metric
        results[label]=dict(producer=producer,first_packet=first,reused_mount=reuse,l2_fragment=l2,queries=queries,
            l1_chars=len(json.dumps(summary,ensure_ascii=False)),model_input_tokens=None,
            token_measurement='No real model call; actual model input tokens were not measured.')
    if packets['baseline'][0]['traces']!=packets['three_level'][0]['traces']:
        raise AssertionError('layout comparison changed the frozen selection')
    publish(output/'three_level_metrics.json',dict(selection=packets['three_level'][0]['traces'],sampling_version=rebuffer.SAMPLING,
        scope='same frozen CPU records; Python heap peak only; mount integrity I/O separate from Reader business loading',results=results))


if __name__=='__main__':main()
