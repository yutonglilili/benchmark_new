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
    (draft/'policy.py').write_text('def run_task(public,tools): pass\n')
    publish(draft/'tool_requirements.json',dict(aliases=[]))
    bundle=builder.build(draft,offered,{f'pool_tool_{i:02d}':v for i,v in enumerate(offered,1)})
    rows=[];tracked=[]
    version=next(iter(offered))
    for n in range(4):
        directory=root/f'trace{n}';directory.mkdir()
        contexts=[dict(capture_id=f'c{i}',operation='observe' if i<3 else 'irrelevant',args=[],kwargs={},observation={'value':i}) for i in range(9)]
        call=dict(invocation_id='call',version=version,status='returned',call_no=1,tool_call_no=1,call_site=version)
        monitor=directory/'monitor.json';publish(monitor,dict(calls=[],contexts=contexts))
        unused=directory/'unused.bin';unused.write_bytes(b'x'*attachment_bytes)
        trace=directory/'trace.json';publish(trace,dict(monitor_ref=str(monitor),files={str(unused):hashlib.sha256(unused.read_bytes()).hexdigest()}))
        row=trace_row(trace,monitor,execution=f'e{n}',seed=n%2+1,program=bundle['program_id'],outcome='failure' if n<2 else 'success')
        effects=[dict(goal_kind="output_quality",reason_code="criterion_observed",checkpoint_ref="fixture",effect_id=f'effect{n}_{q}',subjects=['call'],goal_id='g',checker_id='g',epoch_id='epoch',
                      contract_hash='contract',Q=q,status='unknown',reason='fixture',measurements={})
                 for q in ('perception','navigation','manipulation','motion','recovery')]
        row.update(task_id='fixture-task',progress=0.,calls=[call],effects=effects)
        rows.append(row);tracked.extend(map(str,(unused,trace,monitor)))
    publish(root/'fixture.json',dict(waves=[dict(rows=rows,fresh=rows)],offered=offered,bundle=bundle,tracked=tracked))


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
    packets=[];selections=[]
    for n in range(5):
        offered_calls.clear();describe_calls.clear();stats_calls.clear()
        started=time.perf_counter()
        packet,material=svc.analysis_packet(waves,data['bundle'])
        selected={'global':packet['history']}
        chosen=['manipulation','manipulation','navigation']
        requested=sorted(set(chosen)) if 'direction_overview' in packet else chosen
        for i,q in enumerate(requested):
            qp,qm=svc.packet(waves,q,'A3',data['bundle'])
            selected[q]=qp['history']
            material.update({f'post_analysis/{i}/'+name:value for name,value in qm.items()})
        elapsed=time.perf_counter()-started
        size=sum(len(v) if isinstance(v,bytes) else Path(v).stat().st_size for v in material.values())
        packets.append(dict(seconds=elapsed,files=len(material),logical_bytes=size,catalog_calls=len(offered_calls),
                            describe_calls=len(describe_calls),statistics_calls=len(stats_calls)))
        selections.append(selected)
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
    publish(output/'metrics.json',dict(context_indexes=indexes,packets=packets,selections=selections,preparations=preparations))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root',type=Path,required=True)
    parser.add_argument('--fixture',type=Path,required=True)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args();setup(args.source_root.resolve())
    if args.output:worker(args.fixture.resolve(),args.output.resolve())
    else:make_fixture(args.fixture.resolve())


if __name__=='__main__':main()
