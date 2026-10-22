"""Deterministic fixtures only. Real jail and PolicyProcess are tested separately."""
import ast
import json
from pathlib import Path
from robolab.benchmark.aspire_execution import write_json, digest, summarize
from policies.ours.artifacts import read_json
from policies.ours.runtime import encode, decode
from policies.ours.offline import OfflineRunner


def package(source, count=3):
    source = Path(source); source.mkdir(parents=True, exist_ok=True)
    (source / 'tools').mkdir(exist_ok=True); (source / 'contracts').mkdir(exist_ok=True)
    registry = {'tools': {}}
    lines = ['from runtime import call_tool']
    for i in range(1, count + 1):
        tid = f't{i:03d}'
        registry['tools'][tid] = {'name': tid, 'origin': 'fixture:' + tid, 'call_sites': ['main']}
        write_json(source / f'contracts/{tid}.json', {'name': tid, 'purpose': 'public numerical fixture', 'replayable': True,
                                                   'output_schema': {'type': 'number', 'finite': True}})
        (source / f'tools/{tid}.py').write_text('OFFSET = 0\ndef run(inputs): return inputs["x"] + OFFSET\n')
        lines.append(f'call_tool("{tid}", {{"x": 1}}, call_site_id="main")')
    write_json(source / 'registry.json', registry)
    (source / 'policy.py').write_text('\n'.join(lines) + '\n')


def evaluator_spec(metrics=()):
    return {'purpose': 'Controlled numerical test fixture',
        'metrics': {n: {'meaning': 'Fixture diagnostic ' + n, 'direction': 'diagnostic',
                        'unit': 'dimensionless', 'reference_kind': 'hypothesis'} for n in metrics},
        'checks': [], 'probability_model': {'kind': 'fixture', 'features': []},
        'unknown_when': ['outside this controlled fixture']}


def discovery_plan(feedback, *, policy_issue=None):
    refs = [feedback['development']['executions'][0]['id']]
    catalogue = feedback.get('catalogue')
    if catalogue is None:
        catalogue = read_json(Path(feedback['_workspace']) / feedback['source_inventory'])
    tools = feedback['baseline']['registry']['tools']
    return {'policy_issue': policy_issue, 'tool_targets': [
        {'tool_id': t, 'failure_hypothesis': 'observed numerical deficit', 'evidence_refs': refs, 'depends_on': []} for t in tools],
        'tool_candidates': [{'candidate_id': str(i), 'source_ref': e['source_ref'],
            'optimization': {'input_names': ['x'], 'output_names': ['output'],
                'owned_decisions': ['fixture numerical result'], 'preserved_semantics': 'scalar fixture result',
                'evaluation_targets': ['fixture offset repair']},
            'disposition': 'select' if e.get('tool_id') in tools else 'not_relevant',
            'reason': 'controlled fixture evidence', 'failure_hypothesis': 'observed numerical deficit',
            'evidence_refs': refs} for i, e in enumerate(catalogue['entries'])]}


class FastRunner(OfflineRunner):
    """Run our own fixed test snippets without process startup; never used in production."""
    def call(self, source, request):
        try:
            ns = {}; exec(Path(source).read_text(), ns)
            if request['mode'] == 'probe': return {'status':'ok'}
            if request['mode'] == 'tool': return {'status':'ok', 'output':encode(ns['run'](decode(request['inputs'])))}
            if request['mode'] == 'critic': return {'status':'ok', 'assessment':ns['assess'](decode(request['inputs']), decode(request['output']), request['context'])}
            rows=request['assessments']
            probability=None if not rows or any(r.get('status')=='unknown' or r.get('probability_success') is None for r in rows) else (
                ns['aggregate'](rows, request['context']) if 'aggregate' in ns else sum(r['probability_success'] for r in rows)/len(rows))
            return {'status':'ok','probability':probability}
        except Exception as exc:
            return {'status':'error','error':f'{type(exc).__name__}: {exc}'}


class FixtureAgent:
    calls = []
    def __init__(self, config, root, workspace, role, **kwargs):
        self.workspace, self.role = workspace, role
    def run(self, stage, template, facts):
        if facts.get('mode') in {'inner_batch', 'inner_selection', 'outer_batch', 'outer_selection'}:
            from tests.ours.batch_helpers import BatchAgent
            return BatchAgent.run(self, stage, template, facts)
        self.calls.append((self.role, stage))
        output = self.workspace / facts['output']; output.mkdir(parents=True, exist_ok=True)
        if self.role == 'critic':
            data = read_json(self.workspace / facts['training_archive'])
            assert all(e['seed'] in (1,3) for e in data['executions'])
            (output/'critic.py').write_text('def assess(inputs, output, context):\n    return {"status":"pass","probability_success":None,"metrics":{"reference":None}}\n')
            write_json(output/'evaluation_spec.json', evaluator_spec(['reference']))
        elif template == 'initial.md':
            package(output)
        elif template == 'outer.md':
            feedback=read_json(self.workspace / facts['feedback'])
            feedback['_workspace'] = str(self.workspace)
            plan = discovery_plan(feedback)
            if facts.get('routing_repair_only'):
                ready = set(feedback['ready_tool_ids'])
                plan['tool_targets'] = [t for t in plan['tool_targets'] if t['tool_id'] in ready]
                for candidate in plan['tool_candidates']:
                    if candidate['source_ref'].startswith('tool:') and candidate['source_ref'][5:] not in ready:
                        candidate['disposition'] = 'not_relevant'
            write_json(output/'plan.json', plan)
        elif facts['mode']=='outer_integration':
            feedback = read_json(self.workspace / facts['feedback'])
            write_json(output / 'integration.json', {
                'summary': 'Keep the delivered numerical package in this controlled fixture.',
                'runtime_and_stopping': 'Fixture uses the controller allowance.',
                'observations_and_state': 'Fixture has explicit scalar observations.',
                'control_flow_and_recovery': 'Fixture caller is already complete.',
                'tool_wiring': 'Use the delivered registered tool outputs.',
                'tool_changes': {}, 'addressed_issue_ids': [],
                'unresolved_issue_ids': [issue['issue_id'] for issue in feedback['issues']]})
        elif facts['mode']=='policy_prepare':
            feedback=read_json(self.workspace / facts['feedback'])
            write_json(output/'plan.json', feedback['plan'] if facts.get('outer_flow') == 'coordinated'
                       else discovery_plan(feedback | {'catalogue': feedback['source_inventory']}))
        elif facts['mode']=='inner_tool':
            tid=facts['tool_id']; code=output/f'tools/{tid}.py'
            offset=int(code.read_text().splitlines()[0].split('=')[1])
            code.write_text(f'OFFSET = {offset+1}\ndef run(inputs): return inputs["x"] + OFFSET\n')
            feedback=read_json(self.workspace/facts['feedback'])
            write_json(output/'proposal.json', {'hypothesis':'repair known numerical offset','evidence_refs':[feedback['cases']['cases'][0]['id']]})
        return {'result':'submitted'}


class FixtureExecutor:
    calls=[]
    def __init__(self, config, task, slots, *, task_tmp, workspace):
        self.config,self.task_tmp,self.workspace=config,task_tmp,workspace
    def close(self): pass
    def evaluate(self, codes, seeds, output, phase, *, media=False):
        path=output/'iter_summary.json'
        if path.exists(): return read_json(path)
        self.calls.append((phase,output.name,list(codes)))
        rows=[]
        for name,code in codes.items():
            trials=[]
            for seed in seeds:
                attempt=output/name/f'seed_{seed:02d}'/'attempts/001'
                record={'instance_id':seed,'status':'complete','execution_success':True,
                        'artifact_dir':str(attempt),'execution_wall_seconds':0.}
                reward=0.; calls=[]; stats={}
                if name!='scene':
                    bundle=read_json(code.parent/'bundle.json')
                    directory_name=f'fixture-{output.name}-{name}-{seed}'
                    target=self.task_tmp/directory_name/'outputs/ours_trace'
                    for j,tid in enumerate(bundle['registry']['tools'],1):
                        source=Path(bundle['files'][f'tools/{tid}.py']).read_text()
                        positional = any(isinstance(node, ast.Subscript) and
                            isinstance(node.value, ast.Name) and node.value.id == 'inputs' and
                            isinstance(node.slice, ast.Constant) and node.slice.value == 'args'
                            for node in ast.walk(ast.parse(source)))
                        observed={'args':(seed,), 'kwargs':{}} if positional else {'x':seed}
                        value=FastRunner(self.config['ours']).tool(bundle['files'][f'tools/{tid}.py'],{'inputs':encode(observed)})
                        assert value['status']=='ok',value
                        reward += float(decode(value['output']))
                        site=bundle['registry']['tools'][tid]['call_sites'][0]
                        call={'inputs':encode(observed),'output':value['output'],'input_replayable':True,'output_replayable':True,
                              'tool_id':tid,'call_site_id':'main','call_id':f'fixture/{j}','call':j}
                        call['call_site_id']=site
                        write_json(target/f'calls/{tid}/{j:08d}.json',call)
                        stats[tid]={'total':1,'captured':1,'sites':{site:1}};calls.append(call)
                    write_json(target/'summary.json',{'complete':True,'total_calls':len(calls),'tools':stats,'recording_errors':[]})
                    record['program_workspace']='/tmp/'+directory_name
                record.update(task_completed=seed==1,reward=reward)
                write_json(attempt/'execution-result.json',record); trials.append(record)
            rows.append(summarize(trials,seeds)|{'candidate':name,'code_path':str(code),'code_sha256':digest(code)})
        result={'candidates':rows,'candidate_count':len(rows)}; write_json(path,result); return result
