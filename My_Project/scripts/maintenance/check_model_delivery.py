#!/usr/bin/env python3
"""Bounded real-model delivery diagnostic, without robot trials or method scores.

Exercises the shared ASPIRE/Ours AgentSession with multi-file numerical robot
planning work, then an evidence-driven review in the same persistent session.
This is infrastructure acceptance, not a replay of a full method stage.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from robolab.benchmark.agent_session import AgentSession
from robolab.benchmark.model_policy import _json
from robolab.benchmark.unified import environment, resolve
from robolab.benchmark.workspace_tools import execute_workspace_tool


CHECKER = '''import ast, importlib.util, json, math
from pathlib import Path
import numpy as np
results = []
for path in sorted(Path('outputs').glob('c*/code.py')):
    errors = []
    try:
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name.split('.')[0] for a in node.names] if isinstance(node, ast.Import) else [node.module.split('.')[0]]
                assert all(n in ('math', 'numpy') for n in names), 'non-public import'
        module = importlib.util.module_from_spec(importlib.util.spec_from_file_location('candidate', path))
        exec(compile(tree, str(path), 'exec'), module.__dict__)
        fn = getattr(module, 'plan', getattr(module, 'run', None))
        rng = np.random.default_rng(14072)
        for case in range(24):
            axis = rng.normal(size=3); axis /= np.linalg.norm(axis)
            hinge = rng.normal(size=3)
            start = hinge + rng.normal(size=3)
            angle = [0., .8, -.9, 1.5][case % 4]
            obs = dict(hinge=hinge.tolist(), handle=start.tolist(), axis=(axis * 2.7).tolist(), angle=angle, steps=7)
            actual = np.asarray(fn(obs), dtype=float)
            assert actual.shape == (8, 3), ('shape', actual.shape)
            assert np.isfinite(actual).all(), 'nonfinite'
            vec = start - hinge
            theta = np.linspace(0., angle, 8)
            expected = np.array([hinge + vec*math.cos(t) + np.cross(axis, vec)*math.sin(t) + axis*np.dot(axis, vec)*(1-math.cos(t)) for t in theta])
            assert np.allclose(actual, expected, atol=1e-7), 'arc mismatch'
        for key, value in [('axis', [0,0,0]), ('steps', 0), ('steps', 257), ('angle', float('nan'))]:
            bad = dict(obs); bad[key] = value
            try:
                fn(bad)
            except ValueError:
                continue
            raise AssertionError('expected ValueError: ' + key)
    except Exception as e:
        errors.append(type(e).__name__ + ': ' + str(e))
    results.append(dict(path=str(path), passed=not errors, errors=errors))
print(json.dumps(results))
'''


def recorded_ours(args, cfg, output):
    """Replay only a first offline proposal, from its immutable baseline inputs.

    Excludes future selection feedback, generated tools and native session
    history. No simulator/socket or prior agent reasoning is copied.
    """
    source = args.recorded_stage.resolve(strict=True)
    assert args.architecture == 'ours' and source.name == 'turn_001'
    actor = source.parent
    original = actor/'workspace'
    prompt = (source/'prompt.md').read_text()
    facts = json.loads(prompt.split('\n\nStage bindings:\n')[1])
    assert facts['mode'] == 'inner_batch'
    stage = Path(facts['output']).name
    feedback = json.loads((original/facts['feedback']).read_text())
    assert not feedback.get('previous_rounds') and not feedback.get('history')
    parent = list(feedback['parents'])
    assert len(parent) == 1
    task = actor.parent.parent
    package = task/'bundles'/parent[0]/'workspace/outputs/package'
    assert package.is_dir()
    ws = output/'workspace'
    (ws/'inputs').mkdir(parents=True)
    allowed_outer = {Path(facts['feedback']).name, Path(facts['tool_context']).name,
                     Path(feedback['case_data']).name,
                     Path(feedback['parents'][parent[0]]['source']).name}
    for path in (original/'inputs').iterdir():
        if path.name.startswith('outer_') and path.name not in allowed_outer:
            continue
        target = ws/'inputs'/path.name
        if path.is_dir():
            shutil.copytree(path, target, symlinks=False)
        else:
            shutil.copyfile(path, target)
    for i in range(1, feedback['max_candidates']+1):
        slot = ws/facts['output']/f'c{i:03d}'
        shutil.copytree(package, slot, symlinks=False)
        # Archived bundles are sealed read-only; thaw only the isolated copy.
        slot.chmod(0o755)
        for item in slot.rglob('*'):
            item.chmod(0o755 if item.is_dir() else 0o644)
        shutil.copyfile(original/feedback['parents'][parent[0]]['source'],
                        slot/'tools'/f"{facts['tool_id']}.py")
    _json(output/'frozen_inputs.json', dict(source=str(source),
        excluded_future_outputs=True, original_budget_seconds=3000,
        files={str(p.relative_to(ws)): hashlib.sha256(p.read_bytes()).hexdigest()
               for p in ws.rglob('*') if p.is_file()}))
    (output/'original_prompt.md').write_text(prompt)
    policy = json.loads((source/'response.json').read_text())['request_policy']
    for key in ('deadline_at', 'used', 'required_file_baselines'):
        policy.pop(key, None)
    session = AgentSession(cfg['model'], output/'actor', ws, role='ours_tool')
    policy = session.request_policy(policy)
    result = dict(diagnostic_only=True, recorded_offline_stage=True, passed=False)
    began = time.monotonic()
    try:
        payload = session.run(stage, prompt,
            workspace_instructions=(ws/'inputs/agent-rules.md').read_text(), request_policy=policy)
        result.update(terminal_reason=payload['terminal_reason'], delivery=payload.get('delivery'),
            usage=payload['usage'], api_calls=len(payload.get('api_calls', [])))
        manifest = ws/facts['output']/'batch.json'
        if manifest.exists():
            from policies.ours.offline import OfflineRunner
            runner = OfflineRunner(cfg['ours'])
            data = json.loads((ws/feedback['case_data']).read_text())
            rows = []
            for candidate in json.loads(manifest.read_text())['candidates']:
                tool = ws/facts['output']/f"c{candidate['slot']:03d}"/'tools'/f"{facts['tool_id']}.py"
                for case in data['cases']:
                    if not case.get('input_replayable'):
                        continue
                    execution = runner.tool(tool, case)
                    rows.append(dict(slot=candidate['slot'], case_id=case['id'],
                                     status=execution['status'], error=execution.get('error')))
            _json(output/'offline_execution.json', rows)
            result.update(candidates=len(json.loads(manifest.read_text())['candidates']),
                offline_cases=len(rows), offline_errors=sum(r['status'] != 'ok' for r in rows))
            assert rows and not result['offline_errors'], rows
        else:
            result['boundary_repair'] = True
        result['passed'] = True
    except Exception as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
    result['seconds'] = time.monotonic() - began
    _json(output/'result.json', result)
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result['passed'] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--architecture', choices=('aspire', 'ours', 'capx'), required=True)
    parser.add_argument('--config', type=Path, default=ROOT/'configs/benchmark/default.yaml')
    parser.add_argument('--endpoint')
    parser.add_argument('--thinking-budget', type=int)
    parser.add_argument('--seconds', type=int, default=600)
    parser.add_argument('--recorded-stage', type=Path)
    parser.add_argument('--direct', action='store_true', help='Bypass the normal pool only for isolated transport comparisons')
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(Path('/data-training/lyt/outputs')):
        parser.error('output must be on the experiment data filesystem')
    output.mkdir(parents=True, exist_ok=False)
    cfg = resolve(args.config, args.architecture, tasks=['task_06'])
    cfg['model']['time_budget'] = {'analysis_seconds': args.seconds*.6, 'closeout_seconds': args.seconds*.4}
    if args.endpoint:
        cfg['model']['endpoints'] = [args.endpoint]
    if args.thinking_budget is not None:
        if cfg['model']['provider'] != 'deepseek_harness':
            parser.error('--thinking-budget applies only to the Harness/Qwen profile')
        cfg['model']['thinking_budget'] = args.thinking_budget
    env = environment(cfg, output)
    # Drop stale campaign routing before starting an owned diagnostic pool.
    for name in tuple(env):
        if name.startswith('DSH_MODEL_POOL'):
            env.pop(name)
            os.environ.pop(name, None)
    os.environ.update(env)
    _json(output/'configuration.json', dict(model=cfg['model'], architecture=args.architecture,
        diagnostic_only=True, endpoint=args.endpoint, routing='direct' if args.direct else 'shared_pool',
        source_sha256={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [Path(__file__), ROOT/'robolab/benchmark/harness_runtime.mjs',
                      ROOT/'robolab/benchmark/deepseek_harness_agent.py']}))
    from contextlib import ExitStack
    from robolab.benchmark.harness_model_pool import ModelPools, make_server
    from robolab.benchmark.model_runtime import check_model_runtime
    from robolab.benchmark.storage import prepare_storage
    import threading
    prepare_storage(env)
    check_model_runtime(cfg['model'], env)
    with ExitStack() as cleanup:
        if not args.direct:
            server = make_server(ModelPools({'benchmark': [{'base_url': u, 'model': cfg['model']['name']}
                for u in cfg['model']['endpoints']]}, cfg['model']['max_inflight_per_backend']), 0, output/'model-pool-events.jsonl')
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            cleanup.callback(server.server_close); cleanup.callback(thread.join, timeout=5); cleanup.callback(server.shutdown)
            os.environ.update(DSH_MODEL_POOL_URL=f'http://127.0.0.1:{server.server_address[1]}', DSH_MODEL_POOL_NAME='benchmark')
        else:
            os.environ['DSH_POOL_AFFINITY'] = '0'
        return run_diagnostic(args, cfg, output)


def check_completion(cfg, output):
    from robolab.benchmark.model_runtime import run_model_agent
    from robolab.benchmark.model_policy import model_request_policy
    workspace = output/'workspace'
    (workspace/'outputs').mkdir(parents=True)
    model = cfg['model']
    rc, result = run_model_agent(model_config=model, prompt='', model=model['name'],
        reasoning_effort=model['reasoning_effort'], workspace=workspace, role_root=output,
        turn=1, session_id='model-connection-check', response_path=output/'response.json',
        log_path=output/'runtime.log', environment=os.environ, request_policy=model_request_policy(model),
        timeout_seconds=sum(model['time_budget'].values()),
        completion_contract={'system_prompt': 'Return exactly the requested text.',
            'content': [{'type': 'text', 'text': 'Return MODEL_CONNECTION_OK.'}], 'temperature': 1})
    passed = rc == 0 and result['result'].strip() == 'MODEL_CONNECTION_OK'
    _json(output/'result.json', {'passed': passed, 'diagnostic_only': True,
        'provider': model['provider'], 'model': model['name'], 'response': str(output/'response.json')})
    print(json.dumps({'passed': passed, 'output': str(output)}))
    return 0 if passed else 1


def run_diagnostic(args, cfg, output):
    if args.architecture == 'capx':
        return check_completion(cfg, output)
    if args.recorded_stage:
        return recorded_ours(args, cfg, output)
    ws = output/'workspace'
    (ws/'inputs').mkdir(parents=True)
    (ws/'outputs').mkdir()
    (ws/'inputs/check.py').write_text(CHECKER)
    count = 8 if args.architecture == 'aspire' else 5
    entry = 'plan' if args.architecture == 'aspire' else 'run'
    files = [f'outputs/c{i:03d}/code.py' for i in range(1, count+1)]
    model = cfg['model']
    _json(output/'configuration.json', dict(model=model, architecture=args.architecture,
        diagnostic_only=True, count=count, endpoint=args.endpoint, routing='direct' if args.direct else 'shared_pool',
        source_sha256={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [Path(__file__), ROOT/'robolab/benchmark/harness_runtime.mjs',
                      ROOT/'robolab/benchmark/deepseek_harness_agent.py']}))
    session = AgentSession(model, output/'actor', ws)
    prompt = f'''Implement {count} complete standalone numerical door-handle arc planners.
Save {json.dumps(files)} and outputs/manifest.json.
Each module exports {entry}(inputs). Inputs are hinge[3], handle[3], axis[3]
(not necessarily normalized), angle in radians, steps integer in 1..256.
Return steps+1 three-dimensional waypoints on the right-handed rotation arc,
including the initial handle and the final rotated handle. Evenly space rotation
angles, handle negative and zero angles. Reject nonfinite/malformed geometry,
zero axis, invalid step count with ValueError. Use only math and/or NumPy.
No simulator calls, file IO, private coordinates or seed branching in modules.
Each implementation must be self-contained and bounded. You may choose different
numerical implementations, but all must meet the same mathematical contract.
manifest.json must list candidates as objects with path and concise rationale.
Use the supplied read-only inputs/check.py for numerical verification via Bash.
Publish complete files early, verify them, and repair failures before finishing.
This is a model delivery diagnostic; no robot execution is available or requested.'''
    rules = 'Inputs are read-only. Write only outputs/ and use private /tmp for scratch. Use the supplied workspace tools.'
    scope = dict(required_files=[*files, 'outputs/manifest.json'],
                 read_trees=['inputs', 'outputs'], write_trees=['outputs'])
    started = time.monotonic()
    result = dict(diagnostic_only=True, stages=[], passed=False)
    try:
        payload = session.run('generate', prompt, workspace_instructions=rules,
                              request_policy=session.request_policy(scope))
        result['stages'].append(dict(stage='generate', terminal_reason=payload['terminal_reason'],
            usage=payload['usage'], runtime_policy=payload.get('runtime_policy'),
            completion_basis=payload.get('completion_basis'), api_calls=len(payload.get('api_calls', []))))
        check = json.loads(execute_workspace_tool(ws, 'bash', json.dumps(
            dict(command='python inputs/check.py', timeout_seconds=60))))
        _json(output/'independent_check.json', check)
        if not check.get('ok'):
            raise RuntimeError('independent checker execution failed')
        checks = json.loads(check['stdout'])
        result['numerical_checks'] = checks
        manifest = json.loads((ws/'outputs/manifest.json').read_text())
        entries = manifest if isinstance(manifest, list) else manifest.get('candidates', [])
        assert len(entries) == count and {e['path'] for e in entries} == set(files)
        assert all(e.get('rationale') for e in entries)
        assert len(checks) == count and all(c['passed'] for c in checks), checks
        # Check persistent history and evidence-based metadata delivery separately.
        review_prompt = ('The controller independently executed the published numerical check. '
            'Read inputs/results.json. Do not rewrite passing code. Save outputs/review.json '
            'with passed_paths (all passing paths), rejected_paths (all failing paths), '
            'and limitations (nonempty, explaining these are numerical checks, not robot task success).')
        _json(ws/'inputs/results.json', checks)
        review = session.run('review', review_prompt, workspace_instructions=rules,
            request_policy=session.request_policy(dict(required_files=['outputs/review.json'],
                read_trees=['inputs', 'outputs'], write_paths=['outputs/review.json'])))
        result['stages'].append(dict(stage='review', terminal_reason=review['terminal_reason'],
            usage=review['usage'], api_calls=len(review.get('api_calls', []))))
        report = json.loads((ws/'outputs/review.json').read_text())
        assert set(report['passed_paths']) == set(files) and not report['rejected_paths']
        assert report['limitations']
        result['passed'] = True
    except Exception as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        result['seconds'] = time.monotonic() - started
        _json(output/'result.json', result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
