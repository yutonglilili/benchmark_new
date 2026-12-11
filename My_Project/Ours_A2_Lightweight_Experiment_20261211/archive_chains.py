"""Archive formal chain evidence and resolve its public numeric/output payloads."""
from pathlib import Path
import hashlib,json,sys
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT.parent))
from policies.ours.tool_pool.storage import identity

def read(path):return json.loads(Path(path).read_text())
def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    data=(json.dumps(value,indent=2,ensure_ascii=False)+'\n').encode()
    if len(data)>100_000_000:raise ValueError('archive file needs splitting: '+str(path))
    path.write_bytes(data)

m=read(ROOT/'manifest.json');output=Path(m['output_root']);index=[]
for arm in m['arms']:
    for result in sorted((output/arm).glob('*/repeat_*/chain/result_chain.json')):
        base=result.parent;relative=base.relative_to(output);dest=ROOT/'chains'/('_'.join(relative.parts[:3]))
        outcome=read(result);entry=dict(run=str(relative),status=outcome['status'],files=[])
        save(dest/'result_chain.json',outcome)
        for problem in (base/'ours/tasks').glob('*/outer_*/problems/*'):
            for pattern in ('search_exit.json','inner_*/receipt.json','inner_*/feedback.json',
                'inner_*/candidate_bindings.json','inner_*/proposal_failure.json',
                'evaluations/*/search_exit.json','evaluations/*/inner_*/receipt.json',
                'evaluations/*/inner_*/feedback.json','invalid_evaluations/*.json'):
                for source in sorted(problem.glob(pattern)):
                    target=dest/'formal'/source.relative_to(problem)
                    save(target,read(source));entry['files'].append(str(target.relative_to(ROOT)))
            if (problem/'search_exit.json').exists():entry['search_exit']=read(problem/'search_exit.json')
            store=base/'ours/library/objects'
            count=0
            for source in sorted((problem/'measurements').glob('*/*.json')):
                row=read(source);resolved={}
                for key in ('inputs_ref','output_ref','measurements_ref','error_ref','traceback_ref'):
                    ref=row.get(key)
                    if not ref:continue
                    payload=store/ref['sha256'];data=payload.read_bytes()
                    if hashlib.sha256(data).hexdigest()!=ref['sha256']:raise ValueError('formal payload identity changed')
                    resolved[key.removesuffix('_ref')]=json.loads(data)
                save(dest/'case_results'/source.parent.name/source.name,dict(record=row,resolved=resolved))
                count+=1
            entry['formal_case_results']=count
            versions={v for source in problem.glob('inner_*/candidate_bindings.json') for v in read(source)['versions']}
            pending=list(versions);seen=set()
            while pending:
                v=pending.pop()
                if v in seen:continue
                seen.add(v);source=base/'ours/library/artifacts'/(v+'.json')
                if not source.exists():continue # locked API is defined by the manifest
                artifact=read(source)
                if identity(artifact['implementation'])!=v:raise ValueError('candidate artifact identity changed')
                save(dest/'artifacts'/source.name,artifact)
                pending.extend(artifact['implementation']['public_dependencies'])
            entry['new_candidates']=sorted(versions)
            for value in outcome.get('details',{}).get('handoff',{}).values():
                source=base/'ours/library/evaluations'/(value['evaluation']+'.json')
                save(dest/'accepted_evaluations'/source.name,read(source))
        index.append(entry)
save(ROOT/'chain_index.json',index)
print(json.dumps([dict(run=r['run'],status=r['status'],formal_rows=r.get('formal_case_results'),candidates=len(r.get('new_candidates',[]))) for r in index]))
